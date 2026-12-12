"""Pure NumPy geometry checks for the prank game's bright yellow rings.

The caller supplies an RGB frame and confirmed game-column bounds. This module
does not capture the desktop, perform input, or keep click history.
"""
import numpy as np


def _bright_components(mask):
    """Summarize four-connected bright regions using horizontal runs."""
    if mask.size == 0 or not mask.any():
        return ()
    active_rows = np.flatnonzero(mask.any(axis=1))
    parents, runs, previous = [], [], []

    def root(label):
        while parents[label] != label:
            parents[label] = parents[parents[label]]
            label = parents[label]
        return label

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
        edges = np.flatnonzero(row_edges[row_idx])
        current, prior = [], 0
        for start, stop in zip(edges[::2], edges[1::2]):
            left, right = int(start), int(stop)-1
            label = len(parents)
            parents.append(label)
            while prior < len(previous) and previous[prior][1] < left:
                prior += 1
            index = prior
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
        label = root(label)
        if label not in regions:
            regions[label] = [right-left+1, left, y, right, y]
        else:
            item = regions[label]
            item[0] += right-left+1
            item[1] = min(item[1], left)
            item[3] = max(item[3], right)
            item[4] = y
    return regions.values()


def _fragmented_rings(region, game_width, x0, y0, prank_footer=False, yellow_outline=False):
    """Verify almost-complete circular outlines despite antialiasing gaps.

    Search a half-resolution center grid; validate against the original pixels.
    Interior frosting is allowed, but solid discs and bright surrounding panels
    are not. This fallback does not require the outline to be one component.
    """
    r, g, b = region[:, :, 0], region[:, :, 1], region[:, :, 2]
    bright = (r > 240) & (g > 210)
    if yellow_outline:
        # Snow joins the white outline to its background. On a confirmed
        # prank board, use the saturated yellow arc instead of snow pixels.
        bright = bright & (b < 220)
    if np.count_nonzero(bright) < 48 or float(bright.mean()) > .50:
        return []
    strict = (r > 245) & (g > 225)
    if yellow_outline:
        strict = strict & (b < 220)
    yellow = bright & (b < 220)
    h, w = bright.shape
    padded = np.pad(bright, 1)
    nearby = np.logical_or.reduce([padded[y:y+h, x:x+w] for y in range(3) for x in range(3)])
    search = nearby[::2, ::2]
    sh, sw = search.shape
    margin = round(game_width * .15 / 2) + 2
    padded = np.pad(search, margin)
    angles = np.arange(48) * (2 * np.pi / 48)
    candidates = []
    for radius in range(round(game_width * .06), round(game_width * .105) + 1, 2):
        offsets = set(zip(np.rint(np.cos(angles)*radius/2).astype(int),
                          np.rint(np.sin(angles)*radius/2).astype(int)))
        score = np.zeros(search.shape, np.uint8)
        for dx, dy in offsets:
            score += padded[margin+dy:margin+dy+sh, margin+dx:margin+dx+sw]
        ys, xs = np.where(score >= len(offsets) * (.85 if yellow_outline else .94))
        if len(ys) == 0:
            continue
        # Pale roofs produce many full-score centres. Rank by the contrast
        # outside the outline so those patches cannot exhaust the 128 checks.
        outside_vals = np.zeros(len(ys), np.uint16)
        my = margin + ys
        mx = margin + xs
        for dx, dy in set(zip(np.rint(np.cos(angles)*radius*.625).astype(int),
                              np.rint(np.sin(angles)*radius*.625).astype(int))):
            outside_vals += padded[my + dy, mx + dx]
        # Bound work on unsupported highlight-heavy scenes.
        ranking = score[ys, xs].astype(float) - outside_vals * .5
        for index in np.argsort(ranking)[::-1][:128]:
            cy, cx = int(ys[index])*2, int(xs[index])*2
            if any(np.hypot(cx+x0-c["x"], cy+y0-c["y"]) < radius for c in candidates):
                continue
            extent = int(np.ceil(radius * 1.35))
            if cx-extent < 0 or cy-extent < 0 or cx+extent >= w or cy+extent >= h:
                continue
            yy, xx = np.ogrid[-extent:extent+1, -extent:extent+1]
            distance = np.hypot(xx, yy)
            rect = (slice(cy-extent, cy+extent+1), slice(cx-extent, cx+extent+1))
            inner = distance < radius * .60
            inner_density = float(strict[rect][inner].mean())
            soft_inner = float(bright[rect][inner].mean())
            outside = (distance > radius * 1.15) & (distance < radius * 1.35)
            outer_density = float(bright[rect][outside].mean())
            annulus = (distance > radius * .92) & (distance < radius * 1.08)
            yellow_fraction = float(yellow[rect][annulus].mean())
            if (inner_density > (.75 if prank_footer else .55) or soft_inner > .85
                    or outer_density > (.30 if prank_footer else .20) or yellow_fraction < .18):
                continue
            coverage = float(score[ys[index],xs[index]] / len(offsets))
            candidates.append({
                "x": cx+x0, "y": cy+y0,
                "bbox": (cx+x0-radius, cy+y0-radius, cx+x0+radius, cy+y0+radius),
                "radius": float(radius), "angular_coverage": coverage,
                "inner_density": inner_density, "outer_density": outer_density,
                "yellow_fraction": yellow_fraction, "method": "fragmented_outline",
                "confidence": min(.98, .85+.10*coverage),
            })
    return candidates


def glow_ring_candidates(img, bounds):
    """Return ``(candidates, search_rect)`` for circular yellow/white glows.

    Candidate positions and inclusive bboxes use input-frame coordinates. The
    radius, angular coverage, radial spread, and yellow fraction are evidence
    for the shape classification, not proof that a subsequent click succeeded.
    All current rings are returned, including previously clicked positions.
    """
    h, w = img.shape[:2]
    left, right = int(bounds.left), int(bounds.right)
    if h < 100 or right <= left or left < 0 or right > w:
        return [], (0, 0, 0, 0)
    game_width = right-left
    margin = max(4, int(game_width*0.025))
    rect = (left+margin, int(h*0.24), right-margin, int(h*0.88))
    x0, y0, x_end, y_end = rect
    region = img[y0:y_end, x0:x_end, :3]
    if region.size == 0:
        return [], rect

    # The white core connects the yellow arc through the four white sparkles.
    # Orange building faces never enter this high-green mask.
    r, g, b = region[:, :, 0], region[:, :, 1], region[:, :, 2]
    bright = (r > 245) & (g > 225)
    yellow = bright & (b < 220)
    candidates = []
    for area, x1, y1, x2, y2 in _bright_components(bright):
        width, height = x2-x1+1, y2-y1+1
        if not (game_width*0.10 <= width <= game_width*0.26
                and game_width*0.10 <= height <= game_width*0.26):
            continue
        aspect = width/height
        if not 0.82 <= aspect <= 1.22:
            continue
        cx, cy = (x1+x2)/2, (y1+y2)/2
        yy, xx = np.nonzero(bright[y1:y2+1, x1:x2+1])
        dx, dy = xx+x1-cx, yy+y1-cy
        distances = np.hypot(dx, dy)
        radius = float(np.median(distances))
        if radius < 1:
            continue
        inner_density = float(np.count_nonzero(distances < radius*0.60)
                              / (np.pi*(radius*0.60)**2))
        if inner_density > 0.20:
            continue
        spread = float(np.percentile(distances, 90)-np.percentile(distances, 10)) / radius
        annulus = np.abs(distances-radius) <= radius*0.12
        angles = ((np.arctan2(dy[annulus], dx[annulus])+np.pi)*72/(2*np.pi)).astype(int) % 72
        coverage = float(np.unique(angles).size/72)
        if coverage < 0.90:
            continue
        yellow_fraction = float(yellow[y1:y2+1, x1:x2+1][yy[annulus], xx[annulus]].mean())
        if yellow_fraction < 0.16:
            continue
        max_spread = 0.30 if (coverage >= 0.95 and yellow_fraction >= 0.50 and inner_density <= 0.12) else 0.25
        if spread > max_spread:
            continue
        candidates.append({
            "x": int(round(x0+cx)), "y": int(round(y0+cy)),
            "bbox": (x0+x1, y0+y1, x0+x2, y0+y2),
            "area": area, "width": width, "height": height,
            "aspect": float(aspect), "fill_ratio": float(area/(width*height)),
            "radius": radius, "angular_coverage": coverage,
            "radial_spread": spread, "inner_density": inner_density,
            "yellow_fraction": yellow_fraction,
            "confidence": min(0.99, 0.85+0.10*coverage+0.04*yellow_fraction),
        })
    # Other targets may have fragmented outlines even when one intact ring
    # exists. Merge both paths so an intact target cannot hide its neighbours.
    footer = img[int(h*.90):int(h*.95), left+int(game_width*.04):right-int(game_width*.04), :3].astype(np.int16)
    fr, fg, fb = footer.transpose(2,0,1)
    pale_footer = float(((fr > 220) & (fg > 210) & (fb > 170) & (fr-fb > 10)).mean()) > .65
    bottom = img[int(h*.965):int(h*.985), left+int(game_width*.04):right-int(game_width*.04), :3].astype(np.int16)
    br, bg, bb = bottom.transpose(2,0,1)
    red_footer = float(((br > 150) & (br-bg > 60) & (br-bb > 30)).mean()) > .80
    confirmed_footer = pale_footer and red_footer
    fallback = (_fragmented_rings(region, game_width, x0, y0, confirmed_footer)
                if confirmed_footer or not candidates else [])
    cold_scene = float(((region[:, :, 2] > 170)
                        & (region[:, :, 1] > 160)
                        & (region[:, :, 0] < 235)).mean()) > .30
    if not candidates and not fallback and cold_scene:
        # The snow-themed right-glove board can show an amber ring without
        # the prank footer or a connected white core. Limit the relaxed color
        # path to cold, snow-heavy scenes so warm game boards cannot trigger it.
        fallback = _fragmented_rings(
            region, game_width, x0, y0, confirmed_footer, yellow_outline=True
        )
    for candidate in fallback:
        if not any(np.hypot(candidate['x']-item['x'], candidate['y']-item['y'])
                   < max(candidate['radius'], item['radius']) for item in candidates):
            candidates.append(candidate)
    return sorted(candidates, key=lambda item: (item["y"], item["x"])), rect
