"""Offline image detection for the portable controller.

No capture, input, networking, or AI calls are made by this module. The legacy
controller remains the source of unchanged scene and exclusion rules.
"""
from dataclasses import replace
import random

import numpy as np
from PIL import Image

from shinchan_auto import Bounds, Detection, ShinchanBot
from prank_vision import glow_ring_candidates

# Packed 64x20 binary glyph masks from the supplied September 16 screenshots.
# These are a small, explicit word whitelist, not general OCR or blue-button guessing.
_EVENT_WORDS = {
    'main_go': '003fff80001ffe0000fffff0007fff8003fffffc03fffff00ffc3ffc0ff80ff81fc003f01ff003fe3fc001e03fe003fe7f8000003fe001fe7f0000003fc000ffff0001f87f8000ffff01fffc7f8000ffff01fffc7f8000ffff8007f87f8000ffff8007f83f8000ff7fc007f83fc001fe7fe007f83fe003fe3fe007f81fe003fe1ff007f807f80ff807fe1ff003fffff001ffff00007fff80007ff800001ffc00',
    'reward': '0406003ffc600000047c3030006000066c022032106000077c03003f9c600007043c000000fc0006043c000000fc00060c60c00000fc0006fc7ff0004c6400066420c0044c6400060418c0004c0400068401c0044c04000600010001e00400060020c00040040000fffff83ffc840000fffff00400840006fffff0040084000603c60040608400070f83e041ff040006fc00304003180000600000000c180000',
    'forward': '0801c030008000000c010008108000060c03000410600007fffff8003ffc00070000000470e000060000000470e000060000007fe08000067f801005fff800067f80100831e0000660801030208000067080107c3df000067f80103c3ff8000660801000208000006080100430e000007f8010043ffc00067f8010043ffc00060080100c000000078080100e000000068080f031ffff00000381e0003ffc0000',
    'claim_pair': '01800000000000000383fffc0fffc00003c3fff03fffe0000fe00f000f0ffffe1e780f0007033ffe7c38fff00703000efc18c03007ff1c0effe0c03007ff1c0e6fc0fff007031c0e0000fff007031c387ff8c03007ff06387ff8fff007ff07f80038c030070303f00060c030070303f00060fff0070f03f01fc0fff00fff03f00fc030003fff07f803c070e000033e3e01c3c03c0003fc0f0043801c00030006',
    'claim_single': '0381fff8000000000f87fff81fffe0000f801f801ffff0061fc00e000f879fff7c70fff00e071ffff039fff80f870c07f03980380fff1c07ffc180380fff1e0e0001fff80e070e0e000180380e070e0efff9fff80fff03b80079fff80f8f03f8007180380e0703f801f180380e0701f011c1fff80fbf01f01f8000007fff03f80f8060401fc70ffe0381f1f000079e0f01c7803800071c070007000800070000',
    'confirm': '000008000001e00000000e000001e000ffe7fffc0001f800fffffffc0fffffff1e1f783c0fffffff1c00f7c00c00000f1c03f7c00c7fffcf7c07fffc00ffffc07ffffff0007fffc07fff87c00001e000fdffc7c000e1e000f1c3fff000e1e000f1c3c7c000e1fff0f1c387c003e1fff071c3fff003f1e0001fc3c7c007fde0001fc3c7c0071fe0001c03fffc0f0fffff1003fffc3c01ffff0003c000080007fe',
    'expression': '000000000000083047bc33fe0180083065ac32763ffc09fe27bc32523ffc0c3007bc7bfe01800dfe24207bfe1ffc2ffeffbc33fc01802a302c1033fc01806bff613030607ffe480047fc30707ffe4800f1b07bfe06c00986f1b0718c0e4c09823ffc718c1c4c09fe3ffc33fc3c7c09fe333830606c3009fe761c33fe0cb809fe700833fe0f9c09825c0030600f8e090207fc60600c00080e0000000000000000',
}

# The title is the only allowed identifier for the board shown in the
# supplied screenshot.  A compact binary glyph signature avoids triggering
# the same bottom control on unrelated boards.
_SELF_CLOUD_TITLE = np.unpackbits(np.frombuffer(bytes.fromhex(
    '02000080000000000004100104201800060000c0000000fff80e18010620183c0600004000000007000c18010e207c0cfff80000007f00fffc0c18011ff84044fff87fff81ff81fffe1f3fc7fff852c7c0387fff8399c103061f3fc7ee2042c3c01800000718e1333611e0c1862042c0c0180000061860036611e0c187e1fe7efff8040c0618700b4011e0c18660c244fff8040c0418703b701100c3c620506cc018060804307040001f1883e7e0c27cc01806080470707ff8110c87062184c3fff806180470707ff8110f850e600002fff80618046060000011058d1ff83ffcc018061807e0e1fffe11018106203ffcc018043807c1c1fffe1101810620244cc018003807878038701f01810e60244cfff87fff80070070701f01811c10264cfff87fff800400fff8100f011818ffffc0180000000000ffdc000e010000ffff'
), dtype=np.uint8)).reshape(20, 128).astype(bool)


def _expanded(mask):
    padded = np.pad(mask, 1)
    return np.logical_or.reduce([
        padded[y:y + mask.shape[0], x:x + mask.shape[1]]
        for y in range(3) for x in range(3)
    ])


_SELF_CLOUD_TITLE_EXPANDED = _expanded(_SELF_CLOUD_TITLE)
_SELF_CLOUD_TITLE_SUM = int(_SELF_CLOUD_TITLE.sum())
_EVENT_WORD_MASKS = {
    name: np.unpackbits(np.frombuffer(bytes.fromhex(raw), dtype=np.uint8)).reshape(20, 64).astype(bool)
    for name, raw in _EVENT_WORDS.items()
}
_EVENT_WORD_EXPANDED = {name: _expanded(mask) for name, mask in _EVENT_WORD_MASKS.items()}
_EVENT_WORD_SUMS = {name: int(mask.sum()) for name, mask in _EVENT_WORD_MASKS.items()}


def _known_word(region, names, wine=False):
    if not region.size:
        return False
    r,g,b=region.astype(np.int16).transpose(2,0,1)
    masks=([(r>55)&(r<140)&(g<90)&(b<110)&(r-g>10)] if wine else
           [(r>level)&(g>level)&(b>level) for level in (190, 220, 170)])
    for mask in masks:
        yy,xx=np.where(mask)
        if len(xx)<30 or xx.max()-xx.min()<10 or yy.max()-yy.min()<6:
            continue
        mask=mask[yy.min():yy.max()+1,xx.min():xx.max()+1]
        normalized=np.asarray(Image.fromarray(mask).resize((64,20),Image.Resampling.NEAREST))
        norm_sum = max(1, int(normalized.sum()))
        norm_expanded = _expanded(normalized)
        for name in names:
            reference = _EVENT_WORD_MASKS[name]
            ref_expanded = _EVENT_WORD_EXPANDED[name]
            ref_sum = _EVENT_WORD_SUMS[name]
            # One normalized pixel of tolerance accounts for Windows DPI filtering.
            # Require matching strokes in BOTH directions, not mere white density.
            precision = np.count_nonzero(normalized & ref_expanded) / norm_sum
            recall = np.count_nonzero(reference & norm_expanded) / max(1, ref_sum)
            if precision >= .92 and recall >= .85:
                return True
    return False


def _components(mask):
    """Four-connected regions summarized by row runs, without per-pixel DFS."""
    if mask.size == 0 or not mask.any():
        return ()
    active_rows = np.flatnonzero(mask.any(axis=1))
    parents = []
    runs = []
    previous = []

    def root(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    w = mask.shape[1]
    padded = np.zeros((len(active_rows), w + 2), dtype=bool)
    padded[:, 1:-1] = mask[active_rows]
    row_edges = padded[:, 1:] != padded[:, :-1]
    last_y = -2
    for row_idx, y in enumerate(active_rows):
        y = int(y)
        if y != last_y + 1:
            previous = []
        last_y = y
        transitions = np.flatnonzero(row_edges[row_idx])
        current = []
        prior_index = 0
        for start, end in zip(transitions[::2], transitions[1::2]):
            left, right = int(start), int(end) - 1
            label = len(parents)
            parents.append(label)
            while prior_index < len(previous) and previous[prior_index][1] < left:
                prior_index += 1
            index = prior_index
            while index < len(previous) and previous[index][0] <= right:
                a, b = root(label), root(previous[index][2])
                if a != b:
                    parents[max(a, b)] = min(a, b)
                index += 1
            current.append((left, right, label))
            runs.append((label, left, right, y))
        previous = current

    regions = {}
    for label, left, right, y in runs:
        key = root(label)
        count = right - left + 1
        sum_x = (left + right) * count // 2
        if key not in regions:
            regions[key] = [count, sum_x, y * count, left, y, right, y]
        else:
            item = regions[key]
            item[0] += count
            item[1] += sum_x
            item[2] += y * count
            item[3] = min(item[3], left)
            item[5] = max(item[5], right)
            item[6] = y
    return [regions[key] for key in sorted(regions)]


class FastDetector(ShinchanBot):
    def commander_game_bounds(self, img):
        """Require two persistent vertical edges; never guess a centered column."""
        if getattr(self, "_active_frame", None) is img:
            return self.last_bounds
        h, w = img.shape[:2]
        if h < 100 or w < 360:
            return Bounds(0, 0)
        sample = img[int(h * 0.22):int(h * 0.95):4, :, :3].astype(np.int16)
        choices = []
        for span, minimum_coverage in ((1, .65), (2, .65), (1, .55), (2, .55)):
            if minimum_coverage < .65 and getattr(self, 'ninja_title_observation', False):
                break
            # DPI resampling can spread one edge across two adjacent pixels.
            # Preserve the contrast/coverage tests, measuring across that span
            # only when the original single-pixel test found no valid pair.
            gradient = np.abs(sample[:, span:] - sample[:, :-span]).mean(axis=2)
            strength = gradient.mean(axis=0)
            coverage = (gradient > 18).mean(axis=0)
            edges = np.flatnonzero((strength > 30) & (coverage > minimum_coverage)) + 1
            choices = [
                (float(strength[left - 1] + strength[right - 1]), int(left), int(right))
                for left in edges for right in edges
                if 20 < left < right < w - 20
                and max(200, h * 0.40) <= right - left <= min(700, h * 0.76)
            ]
            if choices and minimum_coverage < .65:
                # Snow against pale page borders loses edge coverage. Only
                # accept a single plausible column with an actual glow ring;
                # never relax the boundary check for arbitrary game scenes.
                choices.sort(reverse=True)
                best = choices[0]
                if any(abs(left-best[1]) > 20 and score >= best[0]*.85
                       for score, left, _ in choices[1:]):
                    return Bounds(0, 0)
                if not glow_ring_candidates(img, Bounds(best[1], best[2]))[0]:
                    choices = []
            if choices:
                break
        if not choices:
            return Bounds(0, 0)
        choices.sort(reverse=True)
        best = choices[0]
        # Two distinct plausible columns are ambiguous, e.g. multiple games.
        if any(abs(left - best[1]) > 20 and score >= best[0] * 0.85 for score, left, _ in choices[1:]):
            return Bounds(0, 0)
        return Bounds(best[1], best[2])

    @staticmethod
    def color_mask(region, kind):
        if region.size == 0:
            return np.zeros((0, 0), dtype=bool)
        r, g, b = region[:, :, 0], region[:, :, 1], region[:, :, 2]
        if kind == "beige":
            return (r > 185) & (g > 160) & (b > 115) & (r.astype(np.int16) > b.astype(np.int16) + 25)
        if kind == "shelf":
            return (b > 55) & (g > 45) & (r < 120)
        if kind == "mainblue":
            return (b > 130) & (g > 115) & (r < 95)
        if kind == "bluebutton":
            return (b > 145) & (g > 115) & (r < 135)
        if kind == "orange":
            return (r > 210) & (g > 80) & (g < 190) & (b < 130)
        if kind == "red":
            return (r > 190) & (g < 100) & (b < 100)
        if kind == "pink":
            return (r > 185) & (g > 65) & (g < 185) & (b > 120) & (b < 230)
        if kind == "glow":
            return ((r > 235) & (g > 165) & (b < 115)) | ((r > 245) & (g > 225) & (b < 175))
        if kind == "white":
            return (r > 235) & (g > 235) & (b > 235)
        if kind == "dark":
            return (r < 90) & (g < 90) & (b < 90)
        return np.zeros(region.shape[:2], dtype=bool)

    def yellow_ring_candidates(self, img, bounds):
        h = img.shape[0]
        rect = (bounds.left + 70, int(h * 0.22), bounds.right - 90, int(h * 0.78))
        region = self.crop(img, *rect)
        if region.size == 0:
            return [], rect
        rgb = region[:, :, :3].astype(np.float32) / 255.0
        r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
        maxc = np.maximum(np.maximum(r, g), b)
        minc = np.minimum(np.minimum(r, g), b)
        delta = maxc - minc
        hue = np.zeros_like(maxc)
        nonzero = delta > 1e-6
        rmax = (maxc == r) & nonzero
        gmax = (maxc == g) & nonzero
        bmax = (maxc == b) & nonzero
        hue[rmax] = ((g[rmax] - b[rmax]) / delta[rmax]) % 6.0
        hue[gmax] = ((b[gmax] - r[gmax]) / delta[gmax]) + 2.0
        hue[bmax] = ((r[bmax] - g[bmax]) / delta[bmax]) + 4.0
        hue *= 60.0
        sat = np.zeros_like(delta)
        np.divide(delta, maxc, out=sat, where=maxc > 1e-6)
        sat *= 255.0
        val = maxc * 255.0
        mask = (hue >= 5.0) & (hue <= 40.0) & (sat > 80.0) & (val > 130.0)
        candidates = []
        for area, sum_x, sum_y, min_x, min_y, max_x, max_y in _components(mask):
            if area < 90:
                continue
            width, height = max_x - min_x + 1, max_y - min_y + 1
            if not (40 <= width <= 130 and 40 <= height <= 130):
                continue
            aspect = width / height
            fill_ratio = area / float(width * height)
            if not (0.55 <= aspect <= 1.80) or fill_ratio < 0.025:
                continue
            cx, cy = int(rect[0] + sum_x / area), int(rect[1] + sum_y / area)
            size_score = min(1.0, area / 900.0)
            shape_score = max(0.0, 1.0 - abs(1.0 - aspect) / 0.80)
            candidates.append({
                "x": cx, "y": cy,
                "bbox": (rect[0] + min_x, rect[1] + min_y, rect[0] + max_x, rect[1] + max_y),
                "area": area, "width": width, "height": height,
                "aspect": float(aspect), "fill_ratio": float(fill_ratio),
                "confidence": min(1.0, 0.45 + size_score * 0.35 + shape_score * 0.20),
                "blocked_roi": self.prank_candidate_blocked_roi(cx, cy, img, bounds),
                "blocked_clicked_area": self.previously_clicked_prank_area(cx, cy),
            })
        return sorted(candidates, key=lambda c: (c["blocked_roi"] is not None, c["blocked_clicked_area"] is not None, -c["confidence"], -c["area"])), rect

    def _blind_scene(self, img, bounds):
        h = img.shape[0]
        left, right = bounds.left, bounds.right
        panel = self.crop(img, left + bounds.width * 0.04, h * 0.28, right - bounds.width * 0.04, h * 0.62).astype(np.int16)
        r, g, b = panel[:, :, 0], panel[:, :, 1], panel[:, :, 2]
        pale = float(((r > 175) & (g > 155) & (b > 110) & (r - b > 5) & (r - g < 65) & (g - b < 85)).mean())
        lower = self.crop(img, left + bounds.width * 0.03, h * 0.52, right - bounds.width * 0.03, h * 0.99).astype(np.int16)
        r, g, b = lower[:, :, 0], lower[:, :, 1], lower[:, :, 2]
        gold = (r > 190) & (g > 130) & (b < 190) & (r - b > 40) & (g - b > 25) & (r - g < 75)
        shelf_rows = gold.mean(axis=1) > 0.75
        # A shelf is a thick band; the prank board's footer has only a thin line.
        # Brown shelves need no blue background (nor a blue desktop taskbar).
        has_shelf = bool(np.any(np.convolve(shelf_rows.astype(np.int8), np.ones(8, np.int8), mode="valid") == 8))
        return pale > 0.25 and (has_shelf or self._red_shelves(img, bounds))

    def _red_shelves(self, img, bounds):
        region = self.crop(img, bounds.left + 8, img.shape[0] * .52,
                           bounds.right - 8, img.shape[0] * .99).astype(np.int16)
        r, g, b = region.transpose(2, 0, 1)
        rows = ((r > 170) & (r - g > 60) & (g > 45) & (g < 155) & (b < 130)).mean(axis=1) > .75
        edges = np.flatnonzero(np.diff(np.pad(rows.astype(np.int8), (1, 1))))
        return sum(end - start >= 8 for start, end in zip(edges[::2], edges[1::2])) >= 3

    def _unopened_boxes(self, img, bounds):
        h = img.shape[0]
        top = int(h * 0.52)
        region = self.crop(img, bounds.left + 8, top, bounds.right - 8, h * 0.99)
        mask = self.color_mask(region, "pink")
        if self._red_shelves(img, bounds):
            r, g, b = region.astype(np.int16).transpose(2, 0, 1)
            mask = mask | ((r > 185) & (g > 135) & (b < 140) & (r - b > 65))
        if mask.size == 0:
            return []
        mask_height, mask_width = mask.shape
        # Keep every pink pixel while grouping 2x2 pixels for the component
        # search. Fine box artwork otherwise creates thousands of tiny runs.
        pooled = np.pad(mask, ((0, mask_height % 2), (0, mask_width % 2))).reshape(
            (mask_height + 1) // 2, 2, (mask_width + 1) // 2, 2,
        ).any(axis=(1, 3))
        boxes = []
        for _, _, _, x1, y1, x2, y2 in _components(pooled):
            x1, y1 = x1 * 2, y1 * 2
            x2, y2 = min(mask_width - 1, x2 * 2 + 1), min(mask_height - 1, y2 * 2 + 1)
            width, height = x2 - x1 + 1, y2 - y1 + 1
            # At 125% DPI an opened figure can leave a small pink silhouette
            # (about 64x76 after normalization).  Real unopened boxes occupy
            # the full box footprint (about 106x130), so reject the smaller
            # fragment before it can become a retry target.
            if not (bounds.width * 0.16 <= width <= bounds.width * 0.28 and 95 <= height <= 190):
                continue
            # Check the original pixels, so pooling cannot inflate pink fill.
            area = np.count_nonzero(mask[y1:y2 + 1, x1:x2 + 1])
            if not (0.48 <= width / height <= 1.25) or area / (width * height) < 0.18:
                continue
            x, y = int(bounds.left + 8 + (x1 + x2) / 2), int(top + (y1 + y2) / 2)
            if h * 0.54 <= y <= h * 0.965:
                boxes.append(("click", x, y, "blind_box"))
        return sorted(boxes, key=lambda action: (action[2] // 60, action[1]))

    def _blind_box_progress(self, img, bounds):
        """Count highlighted collection cells; three in one row ends this round.

        The collection board is part of the blind-box scene.  Its gray cells
        turn yellow as a matching figure is collected.  Use small, fixed
        relative cell windows instead of OCR so this remains offline and does
        not mistake the reward text or decorative stars for a completion.
        """
        h = img.shape[0]
        # The three rows are deliberately staggered in the game's artwork.
        cells = (
            ((0.135, 0.300, 0.265, 0.375), (0.275, 0.300, 0.405, 0.375), (0.415, 0.300, 0.545, 0.375)),
            ((0.165, 0.375, 0.285, 0.445), (0.300, 0.375, 0.420, 0.445), (0.425, 0.375, 0.550, 0.445)),
            ((0.210, 0.440, 0.315, 0.505), (0.320, 0.440, 0.425, 0.505), (0.430, 0.440, 0.550, 0.505)),
        )
        if self._red_shelves(img, bounds):
            cells = tuple(tuple((x1, y1, x2, y2) for x1, x2 in xs)
                          for xs, y1, y2 in (
                              (((.135,.255),(.280,.400),(.425,.545)), .338, .394),
                              (((.170,.280),(.300,.410),(.430,.540)), .407, .459),
                              (((.215,.310),(.330,.425),(.445,.540)), .475, .519)))
        highlighted = []
        for row in cells:
            row_hits = []
            for x1, y1, x2, y2 in row:
                region = self.crop(
                    img,
                    bounds.left + bounds.width * x1,
                    h * y1,
                    bounds.left + bounds.width * x2,
                    h * y2,
                )
                if region.size == 0:
                    row_hits.append(False)
                    continue
                rgb = region.astype(np.int16)
                r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
                yellow = (r > 220) & (g > 140) & (b < 160) & (r - g < 150)
                row_hits.append(float(yellow.mean()) >= 0.20)
            highlighted.append(tuple(row_hits))
        return tuple(highlighted)

    def commander_detect(self, img, skip_target_switch=False, bounds=None):
        bounds = self.commander_game_bounds(img) if bounds is None else bounds
        self.last_bounds = bounds
        if bounds.width == 0:
            return Detection("wait", reason="game column edges not confirmed")
        if 440 <= bounds.width <= 620:
            return self._detect_at_bounds(img, bounds, skip_target_switch=skip_target_switch)
        # Windows capture uses logical pixels. On a high-DPI laptop the same
        # visible game can be only 240-400 pixels wide. Normalize the confirmed
        # column for the existing image rules, then return ORIGINAL coordinates.
        h, w = img.shape[:2]
        factor = 504 / bounds.width
        size = (round(w * factor), round(h * factor))
        sx, sy = size[0] / w, size[1] / h
        scaled = np.asarray(Image.fromarray(img).resize(size, Image.Resampling.BILINEAR))
        scaled_bounds = Bounds(round(bounds.left * sx), round(bounds.right * sx))
        history = self.prank_clicked_areas
        self.prank_clicked_areas = [(round(x*sx), round(y*sy)) for x, y in history]
        self.last_bounds = scaled_bounds
        try:
            result = self._detect_at_bounds(scaled, scaled_bounds, skip_target_switch=skip_target_switch)
        finally:
            self.prank_clicked_areas = history
            self.last_bounds = bounds
        point = lambda x, y: (round(x/sx), round(y/sy))
        meta = dict(result.meta) if result.meta is not None else None
        if meta is not None:
            for name in ("rings", "boxes"):
                if name in meta:
                    meta[name] = tuple(point(x,y) for x,y in meta[name])
            if meta.get("center") is not None:
                meta["center"] = point(*meta["center"])
        return replace(result,
                       actions=tuple((kind, *point(x,y), label) for kind,x,y,label in result.actions),
                       rois=tuple((label, *point(x1,y1), *point(x2,y2))
                                  for label,x1,y1,x2,y2 in result.rois), meta=meta)

    def _is_self_cloud_board(self, img, bounds):
        """Match the known self-cloud board title, not generic board geometry."""
        h = img.shape[0]
        x1 = round(bounds.left + bounds.width * .33)
        x2 = round(bounds.left + bounds.width * .72)
        strip_height = max(1, round(h * .03))
        # Browser chrome and DPI scaling shift the game title vertically in
        # the captured top-level window. Keep the original position first,
        # then try a few bounded offsets for shorter/high-DPI captures.
        title_tops = dict.fromkeys(round(h * fraction) for fraction in (.14, .155, .17, .185))
        for top in title_tops:
            region = img[top:min(h, top + strip_height), x1:x2, :3].astype(np.int16)
            if region.size == 0:
                continue
            r, g, b = region.transpose(2, 0, 1)
            mask = (r < 115) & (g < 90) & (b < 135) & (r - g > 8)
            yy, xx = np.where(mask)
            if len(xx) < 100:
                continue
            glyphs = mask[yy.min():yy.max() + 1, xx.min():xx.max() + 1]
            rows = np.minimum(((np.arange(20) + .5) * glyphs.shape[0] / 20).astype(int),
                              glyphs.shape[0] - 1)
            cols = np.minimum(((np.arange(128) + .5) * glyphs.shape[1] / 128).astype(int),
                              glyphs.shape[1] - 1)
            normalized = glyphs[rows[:, None], cols[None, :]]
            precision = np.count_nonzero(normalized & _SELF_CLOUD_TITLE_EXPANDED) / max(1, normalized.sum())
            recall = np.count_nonzero(_SELF_CLOUD_TITLE & _expanded(normalized)) / _SELF_CLOUD_TITLE_SUM
            if precision >= .94 and recall >= .94:
                return True
        return False

    @staticmethod
    def event_popup(img, bounds, bottom_center=False):
        """Require a red diagonal cross surrounded by gold in an approved close area."""
        if bounds.width <= 0:
            return None
        h, w = img.shape[:2]
        left, right = int(bounds.left + bounds.width*.70), int(bounds.right - bounds.width*.025)
        top, bottom = int(h*.22), int(h*.48)
        if bottom_center:
            left, right = int(bounds.left+bounds.width*.40), int(bounds.left+bounds.width*.60)
            # Some offer cards place the close control slightly above the
            # usual announcement footer; include it while retaining the
            # narrow centered red-cross/gold-ring match.
            top, bottom = int(h*.78), int(h*.98)
        rgb = img[top:bottom, left:right, :3].astype(np.int16)
        r,g,b = rgb.transpose(2,0,1)
        red = (r>165) & (r-g>65) & (r-b>45) & (g<150)
        candidates = []
        for count, _, _, x1,y1,x2,y2 in _components(red):
            cw,ch = x2-x1+1,y2-y1+1
            if not (bounds.width*.033 <= cw <= bounds.width*.065 and .8 <= cw/ch <= 1.25):
                continue
            shape = np.asarray(Image.fromarray(red[y1:y2+1,x1:x2+1]).resize((20,20), Image.Resampling.NEAREST))
            if min(shape[2:7,2:7].mean(),shape[2:7,13:18].mean(),shape[13:18,2:7].mean(),shape[13:18,13:18].mean()) < .45:
                continue
            if max(shape[:3,8:12].mean(),shape[-3:,8:12].mean(),shape[8:12,:3].mean(),shape[8:12,-3:].mean()) > .30:
                continue
            x,y = left+(x1+x2)//2,top+(y1+y2)//2
            radius = round(max(cw,ch)*1.25)
            if x-radius<0 or y-radius<0 or x+radius>=w or y+radius>=h:
                continue
            pr,pg,pb = img[y-radius:y+radius+1,x-radius:x+radius+1].astype(np.int16).transpose(2,0,1)
            yy,xx = np.ogrid[-radius:radius+1,-radius:radius+1]
            distance = np.sqrt(xx*xx+yy*yy)
            annulus = (distance>=max(cw,ch)*.78) & (distance<=max(cw,ch)*1.08)
            gold = (pr>220)&(pg>150)&(pb<180)&(pr-pb>60)
            if gold[annulus].mean() < .80:
                continue
            candidates.append((x,y,radius))
        if len(candidates) != 1:
            return None
        x,y,radius = candidates[0]
        return Detection('event_popup', confidence=.95,
                         actions=(('click',x,y,'event_close'),),
                         reason='red diagonal cross in gold circular event button',
                         rois=(('event_close',x-radius,y-radius,x+radius,y+radius),))

    def _main_go_control(self, img, bounds):
        """Confirm GO glyphs and the stamina footer, independent of board colors."""
        h = img.shape[0]
        x0, y0 = int(bounds.left + bounds.width*.32), int(h*.72)
        region = self.crop(img, x0, y0, bounds.left + bounds.width*.68, h*.94)
        if not region.size:
            return None
        r,g,b = region.astype(np.int16).transpose(2,0,1)
        for area,_,_,x1,y1,x2,y2 in _components((r>190)&(g<135)&(b<110)):
            width,height=x2-x1+1,y2-y1+1
            if not (.20*bounds.width<width<.33*bounds.width
                    and .19*bounds.width<height<.33*bounds.width
                    and .8<width/height<1.25 and area/(width*height)>.35):
                continue
            left,top=x0+x1,y0+y1
            letters=self.crop(img,left+width*.12,top+height*.18,
                              left+width*.88,top+height*.64)
            if not _known_word(letters,('main_go',)):
                continue
            footer=self.crop(img,bounds.left+bounds.width*.36,top+height+bounds.width*.025,
                             bounds.left+bounds.width*.64,top+height+bounds.width*.105)
            if not footer.size:
                continue
            fr,fg,fb=footer.astype(np.int16).transpose(2,0,1)
            if ((fr<100)&(fg>145)&(fb>140)&(abs(fg-fb)<55)).mean()<.18:
                continue
            center=(left+width//2,top+height//2)
            return Detection('main_go',confidence=.98,reason='GO glyphs with main stamina footer',
                             rois=(('go_button',left,top,left+width,top+height),),
                             meta={'auto_state':'GO','center':center})
        return None

    def _special_center_control(self, img, bounds):
        """Detect the large lower-center controls used by special mini-games.

        Uses only game-column-relative geometry plus color/shape evidence.  This
        intentionally runs before the legacy blind-box color rules because the
        purple card challenge contains enough pink to resemble a blind-box scene.
        """
        h = img.shape[0]
        game_width = bounds.width
        x0 = int(bounds.left + game_width * 0.28)
        x1 = int(bounds.left + game_width * 0.72)
        y0 = int(h * 0.74)
        y1 = int(h * 0.93)
        region = self.crop(img, x0, y0, x1, y1)
        if region.size == 0:
            return None
        r, g, b = region[:, :, :3].astype(np.int16).transpose(2, 0, 1)

        masks = {
            "purple_collection": (
                (r > 100) & (b > 120) & (r - g > 25) & (b - g > 35)
                & (b > g * 1.35)
            ),
            "brown_dice": (
                (r > 80) & (r < 190) & (g > 50) & (g < 140) & (b < 120)
                & (r - g > 20) & (g - b > 5)
            ),
        }
        specs = {
            "purple_collection": dict(min_area=1500, min_fill=.20, label="purple_collect"),
            "brown_dice": dict(min_area=700, min_fill=.07, label="brown_die"),
        }
        candidates = []
        for state, mask in masks.items():
            spec = specs[state]
            for area, sum_x, sum_y, min_x, min_y, max_x, max_y in _components(mask):
                width, height = max_x - min_x + 1, max_y - min_y + 1
                if area < spec["min_area"]:
                    continue
                if not (game_width * .12 <= width <= game_width * .34
                        and game_width * .11 <= height <= game_width * .34):
                    continue
                aspect = width / float(height)
                fill = area / float(width * height)
                if not (.65 <= aspect <= 1.45) or fill < spec["min_fill"]:
                    continue
                cx = x0 + sum_x / area
                cy = y0 + sum_y / area
                rel_x = (cx - bounds.left) / game_width
                rel_y = cy / h
                if not (.38 <= rel_x <= .62 and .79 <= rel_y <= .93):
                    continue
                center_bonus = max(0.0, .08 - abs(rel_x - .50) * .60)
                score = min(1.0, .72 + min(.18, fill * .20)
                            + max(0.0, .10 - abs(1.0 - aspect) * .10)
                            + center_bonus)
                candidates.append((score, state, int(round(cx)), int(round(cy)),
                                   x0 + min_x, y0 + min_y, x0 + max_x, y0 + max_y, spec["label"]))

        if not candidates:
            return None
        candidates.sort(reverse=True)
        score, state, x, y, bx1, by1, bx2, by2, label = candidates[0]
        pad = max(12, int(game_width * .035))
        roi = (max(bounds.left, bx1 - pad), max(0, by1 - pad),
               min(bounds.right, bx2 + pad), min(h - 1, by2 + pad))
        return Detection(
            state, confidence=score, actions=(("click", x, y, label),),
            reason=("large lower-center purple collection control"
                    if state == "purple_collection" else
                    "large lower-center brown dice control"),
            rois=((label, *roi),),
            meta={"center": (x, y), "control_geometry": True},
        )

    def _known_event_panel(self, img, bounds):
        """Known cards/claim sheets/expression panel, before background games."""
        h=img.shape[0];w=bounds.width
        def region(x1,y1,x2,y2):
            return self.crop(img,bounds.left+w*x1,h*y1,bounds.left+w*x2,h*y2)
        def signature():
            return tuple(int(v) for v in np.asarray(Image.fromarray(region(.18,.28,.82,.80)).resize((12,16),Image.Resampling.BOX)).ravel())
        # A darkened main-board backdrop must remain outside the central card.
        sides=np.concatenate((region(.025,.25,.14,.78).reshape(-1,3),region(.86,.25,.975,.78).reshape(-1,3)))
        side_dim_ratio=float((sides.max(axis=1)<155).mean())
        dim=side_dim_ratio>.65
        x0=int(bounds.left+w*.12);y0=int(h*.20)
        area=self.crop(img,x0,y0,bounds.left+w*.88,h*.82)
        r,g,b=area.astype(np.int16).transpose(2,0,1)
        magenta=(r>230)&(b>210)&(g>100)&(g<210)
        if dim and magenta.mean()>.03:
            for count,_,_,ax,ay,bx,by in _components(magenta):
                cw,ch=bx-ax+1,by-ay+1
                if not (.52*w<cw<.72*w and 1.05<ch/cw<1.40 and .08<count/(cw*ch)<.28):
                    continue
                left,top=x0+ax,y0+ay
                if abs(left+cw/2-(bounds.left+w/2))>w*.05:
                    continue
                heading=self.crop(img,left+cw*.38,top+cw*.025,left+cw*.64,top+cw*.14)
                if not _known_word(heading,('reward','forward')):
                    continue
                footer=self.crop(img,left,top+ch,left+cw,top+ch+cw*.23)
                if self.color_mask(footer,'white').mean()<.30:
                    continue
                x,y=round(left+cw*.5),round(top+ch*.60)
                return Detection('reward_card_popup',confidence=.97,
                    actions=(('click',x,y,'reward_card'),),
                    rois=(('reward_card',left+cw*.18,top+ch*.20,left+cw*.82,top+ch*.90),),
                    reason='known reward/forward title, pink portrait card, white footer and dim backdrop',
                    meta={'popup_signature':signature()})

        # Winter/snowy GET!! reward cards (e.g. winter Misae) share the same
        # white portrait frame, GET!! top-left badge, brown reward pill and
        # dimmed backdrop; dismiss safely on the dim lower-right backdrop.
        snow_blue = (b > 205) & (g > 175) & (r > 130) & (b - r > 35)
        if dim and snow_blue.mean() > .12:
            for count, _, _, ax, ay, bx, by in _components(snow_blue):
                cw, ch = bx - ax + 1, by - ay + 1
                if not (.52 * w < cw < .72 * w and 1.05 < ch / cw < 1.40 and .15 < count / (cw * ch) < .55):
                    continue
                left, top = x0 + ax, y0 + ay
                if abs(left + cw / 2 - (bounds.left + w / 2)) > w * .05:
                    continue
                badge = region(.13, .20, .36, .31).astype(np.int16)
                pill = region(.30, .61, .70, .71).astype(np.int16)
                footer_w = self.color_mask(self.crop(img, left, top + ch - cw * .08, left + cw, top + ch + cw * .18), "white").mean()
                has_get_red = badge.size and float(((badge[:, :, 0] > 170) & (badge[:, :, 1] < 110) & (badge[:, :, 2] < 120)).mean()) > .01
                has_brown_pill = pill.size and float(((pill[:, :, 0] > 100) & (pill[:, :, 0] < 175) & (pill[:, :, 1] > 85) & (pill[:, :, 1] < 155) & (pill[:, :, 2] > 65) & (pill[:, :, 2] < 135)).mean()) > .20
                side_reg = region(.84, .73, .88, .75)
                if has_get_red and has_brown_pill and footer_w > .15 and side_reg.size and float((side_reg.max(axis=2) < 155).mean()) >= .90:
                    rx1, ry1 = round(bounds.left + w * .84), round(h * .73)
                    rx2, ry2 = round(bounds.left + w * .88), round(h * .75)
                    return Detection(
                        "reward_card_popup", confidence=.97,
                        actions=(("click", (rx1 + rx2) // 2, (ry1 + ry2) // 2, "reward_card"),),
                        rois=(("get_dismiss_side", rx1, ry1, rx2, ry2),),
                        reason="winter portrait GET card, brown reward pill and dim side backdrop",
                        meta={"popup_signature": signature()},
                    )

        # The expression sheet is lower than the book/profile sheet. Verify its
        # title and paper, then the existing red-X-in-gold-circle geometry.
        sheet=region(.08,.62,.92,.90)
        pale=float((sheet.min(axis=2)>175).mean())>.55
        if pale and _known_word(region(.23,.54,.77,.62),('expression',),wine=True):
            close=self.event_popup(img,bounds,bottom_center=True)
            if close is not None:
                return replace(close,state='safe_close_popup',
                    actions=tuple((kind,x,y,'safe_close') for kind,x,y,_ in close.actions),
                    rois=tuple(('safe_close',x1,y1,x2,y2) for _,x1,y1,x2,y2 in close.rois),
                    reason='expression title, lower paper sheet and red X in gold circle',
                    meta={'popup_signature':signature()})

        # A centered blue 確定 button appears on dimmed reward sheets such as
        # the limited-card reveal. Verify both button geometry and its glyph;
        # color alone must never authorize a click.
        confirm_left=int(bounds.left+w*.25); confirm_top=int(h*.70)
        confirm_area=self.crop(img,confirm_left,confirm_top,
                               bounds.left+w*.75,int(h*.86))
        cr,cg,cb=confirm_area.astype(np.int16).transpose(2,0,1)
        confirm_blue=(cr<90)&(cg>160)&(cb>210)
        if dim:
            for count,_,_,ax,ay,bx,by in _components(confirm_blue):
                cw,ch=bx-ax+1,by-ay+1
                center_x=confirm_left+(ax+bx+1)/2
                center_y=confirm_top+(ay+by+1)/2
                if not (.30*w<cw<.43*w and .06*w<ch<.12*w
                        and count/(cw*ch)>.65
                        and bounds.left+w*.46<center_x<bounds.left+w*.54
                        and h*.72<center_y<h*.84):
                    continue
                x1,y1=confirm_left+ax,confirm_top+ay
                glyph=self.crop(img,x1+cw*.15,y1+ch*.18,
                                x1+cw*.85,y1+ch*.82)
                if not _known_word(glyph,('confirm',)):
                    continue
                x,y=round(center_x),round(center_y)
                return Detection('confirm_popup',confidence=.97,
                    actions=(('click',x,y,'confirm'),),
                    rois=(('confirm',x1,y1,x1+cw,y1+ch),),
                    reason='dimmed reward sheet with centered blue button and verified 確定 glyph',
                    meta={'popup_signature':signature()})

        # Both supported reward layouts require the actual white 領取 glyphs,
        # not just blue fill. Never propose the orange 分享 control.
        left,top=int(bounds.left+w*.05),int(h*.86)
        buttons=self.crop(img,left,top,bounds.right-w*.05,h*.98)
        r,g,b=buttons.astype(np.int16).transpose(2,0,1)
        blue=(r<90)&(g>160)&(b>210)
        if blue.mean()<.025:
            return None
        for count,_,_,ax,ay,bx,by in _components(blue):
            cw,ch=bx-ax+1,by-ay+1
            if not (.30*w<cw<.43*w and .06*w<ch<.12*w and count/(cw*ch)>.65):
                continue
            x1,y1=left+ax,top+ay
            if not _known_word(self.crop(img,x1+cw*.30,y1+ch*.12,x1+cw*.70,y1+ch*.88),('claim_pair','claim_single')):
                continue
            x,y=round(x1+cw/2),round(y1+ch/2)
            relx=(x-bounds.left)/w
            orange=self.color_mask(region(.04,.89,.50,.965),'orange').mean()
            paper=self.color_mask(region(.04,.70,.96,.89),'white').mean()
            layout=None
            if .60<relx<.85 and orange>.20 and paper>.35:
                layout='pair'
            elif .45<relx<.55 and side_dim_ratio>.45:
                top_is_dark = float((region(.04,.15,.96,.24).max(axis=2)<155).mean())>.70
                if top_is_dark:
                    flower=region(.08,.34,.92,.79).astype(np.int16)
                    fr,fg,fb=flower.transpose(2,0,1)
                    yellow=(fr>230)&(fg>210)&(fb<200)
                    if yellow.mean()>.40:
                        layout='single'
                if layout is None and dim:
                    layout='dimmed_reward'
                # Otherwise this is the centered prize over a dimmed game
                # board, with only the blue 領取 button at the bottom.
            if layout:
                return Detection('reward_claim',confidence=.97,
                    actions=(('click',x,y,'blue_claim'),),
                    rois=(('blue_claim',x1,y1,x1+cw,y1+ch),),
                    reason='confirmed claim glyphs and '+layout+' reward layout',
                    meta={'reward_layout':layout,'popup_signature':signature()})
        return None

    def _firework_challenge(self, img, bounds):
        """Detect the Fireworks Challenge popup: click blue Continue first, then top-right X."""
        if bounds.width <= 0:
            return None
        h, w = img.shape[:2]
        # Verify the unique Fireworks Challenge frame: dark night-sky middle,
        # blue outer panel border, and bottom white mission card.
        nx1, nx2 = int(bounds.left + bounds.width * .15), int(bounds.left + bounds.width * .85)
        ny1, ny2 = int(h * .35), int(h * .68)
        night = img[ny1:ny2, nx1:nx2]
        if night.size == 0:
            return None
        n16 = night.astype(np.int16)
        dark_night = float(((n16[:, :, 0] < 95) & (n16[:, :, 1] < 105) & (n16[:, :, 2] < 130)).mean())
        if dark_night < 0.45:
            return None
        fx1, fx2 = int(bounds.left + bounds.width * .05), int(bounds.left + bounds.width * .11)
        fy1, fy2 = int(h * .25), int(h * .85)
        frame_strip = img[fy1:fy2, fx1:fx2]
        if frame_strip.size == 0:
            return None
        f16 = frame_strip.astype(np.int16)
        blue_frame = float(((f16[:, :, 2] > 140) & (f16[:, :, 2] - f16[:, :, 0] > 40)).mean())
        if blue_frame < 0.30:
            return None
        wx1, wx2 = int(bounds.left + bounds.width * .15), int(bounds.left + bounds.width * .85)
        wy1, wy2 = int(h * .72), int(h * .84)
        white_card = float(self.color_mask(img[wy1:wy2, wx1:wx2], 'white').mean())
        if white_card < 0.15:
            return None
        # Verify top-right circular yellow/red close X (rel_x ~ 0.887, rel_y ~ 0.211).
        xx1, xx2 = int(bounds.left + bounds.width * .80), int(bounds.left + bounds.width * .96)
        xy1, xy2 = int(h * .16), int(h * .26)
        x_region = img[xy1:xy2, xx1:xx2]
        if x_region.size == 0:
            return None
        x_red = self.color_mask(x_region, 'red')
        ry, rx = np.where(x_red)
        if len(rx) < 35:
            return None
        x16 = x_region.astype(np.int16)
        warm_ring = float(((x16[:, :, 0] > 200) & (x16[:, :, 1] > 155) & (x16[:, :, 2] < 145)).mean())
        if warm_ring < 0.12:
            return None
        close_x = xx1 + int((rx.min() + rx.max()) / 2)
        close_y = xy1 + int((ry.min() + ry.max()) / 2)
        # Check for completed-task bottom pair: left red Abandon + right blue Continue.
        ly1, ly2 = int(h * .75), int(h * .84)
        lx1, lx2 = int(bounds.left + bounds.width * .25), int(bounds.left + bounds.width * .49)
        rx1, rx2 = int(bounds.left + bounds.width * .51), int(bounds.left + bounds.width * .75)
        left_btn = img[ly1:ly2, lx1:lx2].astype(np.int16)
        right_btn = img[ly1:ly2, rx1:rx2].astype(np.int16)
        if left_btn.size and right_btn.size:
            left_red = float(((left_btn[:, :, 0] > 190) & (left_btn[:, :, 1] < 120) & (left_btn[:, :, 2] < 120)).mean())
            right_blue_mask = (right_btn[:, :, 0] < 90) & (right_btn[:, :, 1] > 150) & (right_btn[:, :, 2] > 200)
            right_blue = float(right_blue_mask.mean())
            if left_red > 0.025 and right_blue > 0.08:
                by, bx = np.where(right_blue_mask)
                cx = rx1 + int((bx.min() + bx.max()) / 2)
                cy = ly1 + int((by.min() + by.max()) / 2)
                return Detection(
                    'firework_continue', 0.96,
                    actions=(('click', cx, cy, 'firework_continue'),),
                    rois=(('firework_continue', rx1, ly1, rx2, ly2),),
                    reason='firework challenge task complete: clicking blue continue button',
                )
        return Detection(
            'firework_close', 0.96,
            actions=(('click', close_x, close_y, 'firework_close'),),
            rois=(('firework_close', xx1, xy1, xx2, xy2),),
            reason='firework challenge panel confirmed: clicking top-right close X',
        )

    def _fruit_event(self, img, bounds):
        """Detect the Fruit Advance card (dim side dismiss) and Fruit 3-Box picker."""
        if bounds.width <= 0:
            return None
        h = img.shape[0]
        w = bounds.width

        def region(x1, y1, x2, y2):
            return self.crop(img, bounds.left + w * x1, h * y1, bounds.left + w * x2, h * y2)

        # 1. Fruit Advance card ("前進！" + apple basket + green >> arrows on dimmed board)
        sides = np.concatenate((region(.025, .25, .14, .78).reshape(-1, 3),
                                region(.86, .25, .975, .78).reshape(-1, 3)))
        if sides.size and float((sides.max(axis=1) < 155).mean()) > .65:
            hdr = region(.24, .22, .76, .27).astype(np.int16)
            arr = region(.28, .61, .72, .70).astype(np.int16)
            mid = region(.32, .34, .68, .58).astype(np.int16)
            white_zone = region(.25, .58, .75, .71)
            if hdr.size and arr.size and mid.size and white_zone.size:
                sky_blue = float(((hdr[:, :, 2] > 205) & (hdr[:, :, 1] > 165) & (hdr[:, :, 0] < 160)).mean())
                green_arr = float(((arr[:, :, 1] > 175) & (arr[:, :, 1] - arr[:, :, 0] > 25)
                                   & (arr[:, :, 1] - arr[:, :, 2] > 60)).mean())
                red_apple = float(((mid[:, :, 0] > 180) & (mid[:, :, 1] < 130) & (mid[:, :, 2] < 130)).mean())
                card_white = float(self.color_mask(white_zone, "white").mean())
                if sky_blue > .15 and green_arr > .15 and red_apple > .06 and card_white > .25:
                    side_reg = region(.84, .73, .88, .75)
                    if side_reg.size and float((side_reg.max(axis=2) < 155).mean()) >= .90:
                        rx1 = round(bounds.left + w * .84)
                        ry1 = round(h * .73)
                        rx2 = round(bounds.left + w * .88)
                        ry2 = round(h * .75)
                        cx, cy = (rx1 + rx2) // 2, (ry1 + ry2) // 2
                        return Detection(
                            "reward_card_popup", 0.97,
                            actions=(("click", cx, cy, "reward_card"),),
                            rois=(("get_dismiss_side", rx1, ry1, rx2, ry2),),
                            reason="fruit advance card matched; dim side dismiss area verified",
                        )

        # 2. Fruit 3-Box picker ("來培育水果囉！" + "選擇1個箱子" + 3 apple boxes)
        banner = region(.22, .05, .78, .14).astype(np.int16)
        grass = region(.10, .85, .90, .95).astype(np.int16)
        x1_bar = region(.65, .87, .92, .95).astype(np.int16)
        if banner.size and grass.size and x1_bar.size:
            banner_green = float(((banner[:, :, 1] > 165) & (banner[:, :, 1] - banner[:, :, 0] > 20)).mean())
            green_grass = float(((grass[:, :, 1] > 140) & (grass[:, :, 1] - grass[:, :, 0] > 15)
                                 & (grass[:, :, 1] - grass[:, :, 2] > 45)).mean())
            orange_x1 = float(((x1_bar[:, :, 0] > 210) & (x1_bar[:, :, 1] > 120)
                               & (x1_bar[:, :, 1] < 195) & (x1_bar[:, :, 2] < 80)).mean())
            if banner_green > .10 and green_grass > .12 and orange_x1 > .04:
                pill = region(.33, .62, .67, .68).astype(np.int16)
                brown_pill = (float(((pill[:, :, 0] > 90) & (pill[:, :, 0] < 165)
                                     & (pill[:, :, 1] > 55) & (pill[:, :, 1] < 120)
                                     & (pill[:, :, 2] < 90)).mean())
                              if pill.size else 0.0)
                if brown_pill > .05:
                    box_slots = ((.08, .34), (.37, .63), (.66, .92))
                    boxes = []
                    for bx1, bx2 in box_slots:
                        sub = region(bx1, .71, bx2, .85).astype(np.int16)
                        if not sub.size:
                            break
                        tan_box = float(((sub[:, :, 0] > 185) & (sub[:, :, 1] > 155)
                                         & (sub[:, :, 2] > 105) & (sub[:, :, 0] - sub[:, :, 2] > 25)).mean())
                        apple_red = float(((sub[:, :, 0] > 185) & (sub[:, :, 1] < 110)
                                           & (sub[:, :, 2] < 100)).mean())
                        if tan_box > .35 and apple_red > .015:
                            px1 = round(bounds.left + w * bx1)
                            py1 = round(h * .71)
                            px2 = round(bounds.left + w * bx2)
                            py2 = round(h * .85)
                            boxes.append(((px1 + px2) // 2, (py1 + py2) // 2, px1, py1, px2, py2))
                    if len(boxes) == 3:
                        choice = getattr(self, "_fruit_box_choice", None)
                        if choice is None or not (0 <= choice < 3):
                            choice = random.randrange(3)
                            self._fruit_box_choice = choice
                        cx, cy, px1, py1, px2, py2 = boxes[choice]
                        return Detection(
                            "fruit_box", 0.96,
                            actions=(("click", cx, cy, "fruit_box"),),
                            rois=(("fruit_box", px1, py1, px2, py2),),
                            reason="fruit 3-box picker confirmed; selecting random apple box",
                            meta={"boxes": tuple((b[0], b[1]) for b in boxes)},
                        )
        return None

    def _is_fruit_board_transition(self, img, bounds):
        """Detect the fruit mini-board while walking before the 3 boxes appear."""
        if bounds.width <= 0:
            return False
        h = img.shape[0]
        w = bounds.width
        banner = self.crop(img, bounds.left + w * .22, h * .05, bounds.left + w * .78, h * .14).astype(np.int16)
        grass = self.crop(img, bounds.left + w * .10, h * .85, bounds.left + w * .90, h * .95).astype(np.int16)
        x1_bar = self.crop(img, bounds.left + w * .65, h * .87, bounds.left + w * .92, h * .95).astype(np.int16)
        if not (banner.size and grass.size and x1_bar.size):
            return False
        banner_green = float(((banner[:, :, 1] > 165) & (banner[:, :, 1] - banner[:, :, 0] > 20)).mean())
        green_grass = float(((grass[:, :, 1] > 140) & (grass[:, :, 1] - grass[:, :, 0] > 15)
                             & (grass[:, :, 1] - grass[:, :, 2] > 45)).mean())
        orange_x1 = float(((x1_bar[:, :, 0] > 210) & (x1_bar[:, :, 1] > 120)
                           & (x1_bar[:, :, 1] < 195) & (x1_bar[:, :, 2] < 80)).mean())
        return banner_green > .10 and green_grass > .12 and orange_x1 > .04

    def _detect_at_bounds(self, img, bounds, skip_target_switch=False):
        self._last_self_cloud_board = None
        if not skip_target_switch:
            self._last_self_cloud_board = self._is_self_cloud_board(img, bounds)
        if not skip_target_switch and self._last_self_cloud_board:
            h = img.shape[0]
            middle_white = self.commander_ratio(img, bounds, (.04, .20, .96, .55), 'white')
            right_list_blue = self.commander_ratio(img, bounds, (.75, .42, .95, .86), 'bluebutton')
            # The known target list is a white notebook over the self-cloud
            # board, with blue refresh icons aligned at the right of its rows.
            # A narrow logical-pixel capture is normalized with a bilinear
            # resize in commander_detect(). This can lower the measured white
            # ratio of the dimmed notebook panel from .458 to .450, so keep a
            # small margin while retaining the independent blue-control check.
            if middle_white > .43 and right_list_blue > .04:
                # Click the random-selection label area itself; the blue
                # refresh icon is a separate control on the same row.
                select_x = round(bounds.left + bounds.width * .35)
                select_y = round(h * .41)
                refresh_x = round(bounds.left + bounds.width * .87)
                refresh_y = round(h * .415)
                close = self.event_popup(img, bounds, bottom_center=True)
                close_meta = {}
                close_rois = ()
                if close is not None and close.actions:
                    close_action = close.actions[0]
                    close_meta['target_close'] = (close_action[1], close_action[2])
                    close_rois = tuple(
                        ('target_switch_close', x1, y1, x2, y2)
                        for _label, x1, y1, x2, y2 in close.rois
                    )
                return Detection(
                    'target_switch_popup', confidence=min(1.0, middle_white + right_list_blue),
                    actions=(('click', select_x, select_y, 'target_random_select'),),
                    reason='self-cloud target list with random row and right-side refresh controls',
                    rois=(('target_random_select', bounds.left + int(bounds.width * .20), int(h * .365),
                           bounds.left + int(bounds.width * .78), int(h * .465)),
                          ('target_random_refresh', bounds.left + int(bounds.width * .81), int(h * .375),
                           bounds.left + int(bounds.width * .94), int(h * .46)),
                          *close_rois),
                    meta={'random_refresh': (refresh_x, refresh_y), **close_meta},
                )
            bottom_beige = self.commander_ratio(img, bounds, (.04, .89, .96, .98), 'beige')
            bottom_red = self.commander_ratio(img, bounds, (.20, .90, .80, .98), 'red')
            if bottom_beige > .45 and bottom_red > .10:
                x = round(bounds.left + bounds.width * .50)
                y = round(h * .935)
                return Detection(
                    'target_switch_open', confidence=min(1.0, bottom_beige + bottom_red),
                    actions=(('click', x, y, 'target_switch_open'),),
                    reason='self-cloud board title and bottom switch-target control',
                    rois=(('target_switch_open', bounds.left + int(bounds.width * .20), int(h * .90),
                           bounds.left + int(bounds.width * .80), int(h * .98)),),
                )
        event=self._known_event_panel(img,bounds)
        if event is not None:
            return event
        popup = self.event_popup(img, bounds)
        if popup is None:
            # Announcement sheets place the same verified red-X/gold control
            # at the bottom center instead of the usual upper-right corner.
            popup = self.event_popup(img, bounds, bottom_center=True)
        if popup is not None:
            return popup
        firework = self._firework_challenge(img, bounds)
        if firework is not None:
            self._fruit_box_choice = None
            return firework
        fruit = self._fruit_event(img, bounds)
        if fruit is not None:
            if fruit.state != "fruit_box":
                self._fruit_box_choice = None
            return fruit
        self._fruit_box_choice = None
        profile_hint = (
            self.commander_ratio(img, bounds, (0.06, 0.20, 0.94, 0.54), "beige") > 0.45
            and self.commander_ratio(img, bounds, (0.35, 0.88, 0.65, 0.995), "dark") > 0.45
        )
        if profile_hint:
            overlay = ShinchanBot.commander_detect(self, img)
            if overlay.state in {"profile_popup", "target_switch_popup"}:
                return overlay
        # The login book has a pale full-height sheet and a dimmed footer.
        # Inspect its controls before rings: circular player portraits inside
        # the book can otherwise resemble a prank target.
        book = (self.commander_ratio(img, bounds, (.06,.20,.94,.80), 'beige') > .20
                and self.commander_ratio(img, bounds, (.10,.87,.90,.98), 'dark') > .60)
        if book:
            close = self.event_popup(img, bounds, bottom_center=True)
            if close is not None:
                return replace(close, state='profile_popup',
                    actions=tuple((kind,x,y,'profile_close') for kind,x,y,_ in close.actions),
                    rois=tuple(('profile_close',x1,y1,x2,y2) for _,x1,y1,x2,y2 in close.rois))
            h = img.shape[0]
            x0, y0 = int(bounds.left+bounds.width*.25), int(h*.87)
            region = self.crop(img, x0, y0, bounds.left+bounds.width*.75, h*.98)
            mask = self.color_mask(region, 'bluebutton')
            for area, _, _, x1,y1,x2,y2 in _components(mask):
                width,height = x2-x1+1,y2-y1+1
                if (.30*bounds.width < width < .48*bounds.width
                        and .06*bounds.width < height < .14*bounds.width
                        and area/(width*height) > .65):
                    x,y = x0+(x1+x2)//2,y0+(y1+y2)//2
                    return Detection('activity_next_page', confidence=.95,
                        actions=(('click',x,y,'activity_next_page'),),
                        reason='pale book with centered blue next-page control',
                        rois=(('activity_next_page',x0+x1,y0+y1,x0+x2,y0+y2),))
        # Profile and target-list dialogs must take priority over prank rings.
        # Otherwise a click near the avatar can open a dialog and the detector
        # keeps treating the dimmed background as the next prank scene.
        # Circular glow geometry is stronger evidence than beige/gold colors:
        # wooden prank rooms can also satisfy the blind-box shelf color test.
        rings, rect = glow_ring_candidates(img, bounds)
        if rings:
            return Detection(
                "prank_building", confidence=min(ring["confidence"] for ring in rings),
                actions=tuple(("click", ring["x"], ring["y"], "yellow_ring") for ring in rings
                              if self.previously_clicked_prank_area(ring["x"], ring["y"]) is None),
                reason="bright circular prank targets confirmed",
                rois=(("prank_rings", *rect),),
                # Keep ALL visible rings here: filtered actions are not disappearance evidence.
                meta={"ring_geometry": True, "rings": tuple((r["x"], r["y"]) for r in rings)},
            )
        main_go = self._main_go_control(img, bounds)
        if main_go is not None:
            return main_go
        special = self._special_center_control(img, bounds)
        if special is not None:
            return special
        if self._blind_scene(img, bounds):
            progress = self._blind_box_progress(img, bounds)
            completed_rows = tuple(index for index, row in enumerate(progress) if all(row))
            if completed_rows:
                return Detection(
                    "blind_box_complete",
                    confidence=1.0,
                    reason="collection board has three matching highlighted cells",
                    meta={"highlighted_rows": completed_rows, "highlighted_cells": progress},
                    rois=(("collection_board", bounds.left + 55, int(img.shape[0] * 0.28), bounds.left + int(bounds.width * 0.58), int(img.shape[0] * 0.53)),),
                )
            boxes = self._unopened_boxes(img, bounds)
            return Detection(
                "blind_box", confidence=0.90, actions=tuple(boxes[:1]),
                reason="reward panel and gold shelves confirmed" + ("; unopened box found" if boxes else "; waiting without unopened boxes"),
                rois=(("box_area", bounds.left + 8, int(img.shape[0] * 0.52), bounds.right - 8, int(img.shape[0] * 0.99)),),
                # Evidence always contains every box in this frame, independently
                # of the single action offered to the controller.
                meta={"boxes": tuple((box[1], box[2]) for box in boxes), "highlighted_cells": progress},
            )
        if self._is_fruit_board_transition(img, bounds):
            return Detection("wait", reason="fruit board transition; waiting for 3 boxes")
        self._active_frame = img
        try:
            detection = super().commander_detect(img)
        finally:
            self._active_frame = None
        if detection.state in {"blind_box", "prank_building"}:
            return Detection("wait", reason="scene lacks confirmed shelves or circular prank targets")
        return detection
