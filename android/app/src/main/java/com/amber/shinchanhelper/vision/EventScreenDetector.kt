package com.amber.shinchanhelper.vision

import android.content.Context
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

data class EventMatchResult(
    val screenName: String,
    val actionName: String,
    val scene: AutoScene,
    val action: NinjaAction,
    val reason: String,
    val artworkMatchedOnly: Boolean = false,
)

/**
 * Native Android port of Windows EventDetector (app/event_screens.py + assets/event-references.bin).
 * Matches 23 approved Windows event/reward/popup/promo-decline/flight/album screens using
 * normalized 32x64 RGB patches, multi-anchor verification, and Android nav-bar shift tolerance.
 */
class EventScreenDetector(context: Context) {
    private data class RectF4(val x1: Float, val y1: Float, val x2: Float, val y2: Float)
    private data class ScreenEntry(
        val name: String,
        val actionName: String,
        val cropW: Int,
        val cropH: Int,
        val colW: Int,
        val anchorCount: Int,
        val rects: List<RectF4>,
        val patches: List<ByteArray>,
        val coarseFirst: IntArray,
        val shifts: DoubleArray,
    )

    private val entries: List<ScreenEntry> by lazy { loadEntries(context.applicationContext) }

    fun detect(
        pixels: IntArray,
        w: Int,
        h: Int,
        detectedBounds: GameColumnResult?,
    ): EventMatchResult? {
        if (w < 360 || h < 100 || entries.isEmpty()) return null

        val candidates = ArrayList<GameColumnResult>(2)
        if (detectedBounds != null && detectedBounds.found && detectedBounds.width > 0) {
            candidates += detectedBounds
        }
        // Album overlays hide outer vertical edges; test centered 527:1032 proposal ONLY for multi-anchor matching
        val proposedW = (h * 527.0 / 1032.0).roundToInt()
        if (proposedW in 200 until w) {
            val left = ((w - proposedW) / 2.0).roundToInt()
            val right = ((w + proposedW) / 2.0).roundToInt()
            val centered = GameColumnResult(true, left, right, "centered_event_proposal")
            if (candidates.none { abs(it.left - centered.left) <= 4 && abs(it.right - centered.right) <= 4 }) {
                candidates += centered
            }
        }

        var artworkSeen = false
        for (cand in candidates) {
            for (entry in entries) {
                var ratio = entry.cropH.toDouble() / entry.colW * cand.width / h
                if (abs(ratio - 1.0) < 0.01) ratio = 1.0

                val scaledRects = entry.rects.map { r ->
                    RectF4(r.x1, (1.0 + (r.y1 - 1.0) * ratio).toFloat(), r.x2, (1.0 + (r.y2 - 1.0) * ratio).toFloat())
                }
                val firstRect = scaledRects[0]
                val candidateShifts = matchingShifts(pixels, w, h, cand, firstRect, entry.shifts, entry.coarseFirst)
                for (shift in candidateShifts) {
                    var matched = true
                    var controlShift = shift
                    for (idx in scaledRects.indices) {
                        val rect = scaledRects[idx]
                        val target = entry.patches[idx]
                        if (idx == entry.anchorCount) artworkSeen = true
                        var fresh = cropNormalized(pixels, w, h, cand, rect, shift)
                        if ((entry.name == "flight_intro") && idx == entry.anchorCount) {
                            for (offset in doubleArrayOf(0.0, -0.002, 0.002)) {
                                val probe = cropNormalized(pixels, w, h, cand, rect, shift + offset)
                                if (probe != null && meanDistance(probe, target) <= 18.0) {
                                    fresh = probe
                                    controlShift = shift + offset
                                    break
                                }
                            }
                        }
                        val threshold = if (entry.name in REWARD_CARDS && idx < entry.anchorCount) 22.0 else 18.0
                        if (fresh == null || meanDistance(fresh, target) > threshold) {
                            matched = false
                            break
                        }
                    }
                    if (!matched) continue

                    // Reward cards ('GET!!' + '獎勵！') must dismiss via dim right-lower blank area
                    if (entry.name in REWARD_CARDS) {
                        val sideRect = RectF4(
                            0.84f,
                            (1.0 + (0.73 - 1.0) * ratio).toFloat(),
                            0.88f,
                            (1.0 + (0.75 - 1.0) * ratio).toFloat(),
                        )
                        if (!isRegionDark(pixels, w, h, cand, sideRect, controlShift)) continue
                        val roi = toPixelRoi(cand, h, w, sideRect, controlShift)
                        val cx = (roi[0] + roi[2]) / 2
                        val cy = (roi[1] + roi[3]) / 2
                        return EventMatchResult(
                            entry.name, "reward_card", AutoScene.REWARD_CARD,
                            NinjaAction("reward_card", cx, cy, roi),
                            "已辨識「GET!! 獎勵」卡片，點擊右下方空白處關閉",
                        )
                    }

                    val ctrl = scaledRects.last()
                    val roi = toPixelRoi(cand, h, w, ctrl, controlShift)
                    val cx = (roi[0] + roi[2]) / 2
                    val cy = (roi[1] + roi[3]) / 2
                    val (scene, label, reason) = mapScreenToAuto(entry.name, entry.actionName)
                    return EventMatchResult(
                        entry.name, label, scene,
                        NinjaAction(label, cx, cy, roi),
                        reason,
                    )
                }
            }
        }
        if (artworkSeen && detectedBounds?.found == true) {
            return EventMatchResult(
                "artwork_wait", "wait", AutoScene.WAIT,
                NinjaAction("wait", 0, 0, intArrayOf(0, 0, 0, 0)),
                "已知活動畫面出現，等待控制鈕確認",
                artworkMatchedOnly = true,
            )
        }
        return null
    }

    private fun mapScreenToAuto(screenName: String, actionName: String): Triple<AutoScene, String, String> = when (actionName) {
        "promo_decline", "promo_abandon_confirm" -> Triple(AutoScene.PROMO_DECLINE, actionName, "禮包彈窗，安全點擊拒絕／放棄")
        "flight_intro", "flight_start", "flight_claim" -> Triple(AutoScene.FLIGHT_EVENT, actionName, "紙飛機活動（$actionName）")
        "album_confirm", "album_help_close", "album_close" -> Triple(AutoScene.ALBUM_DIALOG, actionName, "相簿視窗（$actionName）")
        "card_claim" -> Triple(AutoScene.REWARD_CLAIM, actionName, "卡片獎勵領取")
        "share_close", "facebook_dismiss" -> Triple(AutoScene.EVENT_POPUP, actionName, "關閉分享視窗")
        "collection_close", "train_close", "character_close" -> Triple(AutoScene.EVENT_POPUP, actionName, "關閉活動視窗（$actionName）")
        else -> Triple(AutoScene.EVENT_POPUP, actionName, "已知活動操作（$screenName）")
    }

    private fun isRegionDark(pixels: IntArray, w: Int, h: Int, b: GameColumnResult, rect: RectF4, shift: Double): Boolean {
        val roi = toPixelRoi(b, h, w, rect, shift)
        val x1 = roi[0]; val y1 = roi[1]; val x2 = roi[2]; val y2 = roi[3]
        if (x2 <= x1 || y2 <= y1) return false
        var dark = 0; var total = 0
        for (y in y1 until y2) {
            val off = y * w
            for (x in x1 until x2) {
                val p = pixels[off + x]
                val maxCh = maxOf((p shr 16) and 0xff, (p shr 8) and 0xff, p and 0xff)
                if (maxCh < 155) dark++
                total++
            }
        }
        return total > 0 && dark.toDouble() / total >= 0.88
    }

    private fun toPixelRoi(b: GameColumnResult, h: Int, w: Int, r: RectF4, shift: Double): IntArray {
        val x1 = (b.left + r.x1 * b.width).roundToInt().coerceIn(0, w - 1)
        val y1 = ((r.y1 + shift) * h).roundToInt().coerceIn(0, h - 1)
        val x2 = (b.left + r.x2 * b.width).roundToInt().coerceIn(x1 + 1, w)
        val y2 = ((r.y2 + shift) * h).roundToInt().coerceIn(y1 + 1, h)
        return intArrayOf(x1, y1, x2, y2)
    }

    private fun matchingShifts(
        pixels: IntArray, w: Int, h: Int, b: GameColumnResult,
        rect: RectF4, shifts: DoubleArray, targetCoarse: IntArray,
    ): List<Double> {
        val bx1 = (b.left + rect.x1 * b.width).roundToInt()
        val bx2 = (b.left + rect.x2 * b.width).roundToInt()
        if (bx1 < 0 || bx2 > w || bx2 <= bx1) return emptyList()
        val xs = IntArray(16) { i -> (bx1 + ((bx2 - bx1) * COARSE_XF[i]).toInt()).coerceAtMost(bx2 - 1) }
        val out = ArrayList<Double>()
        for (shift in shifts) {
            val by1 = ((rect.y1 + shift) * h).roundToInt()
            val by2 = ((rect.y2 + shift) * h).roundToInt()
            if (by1 < 0 || by2 > h || by2 <= by1) continue
            var sum = 0L
            var tIdx = 0
            for (yi in 0 until 8) {
                val py = (by1 + ((by2 - by1) * COARSE_YF[yi]).toInt()).coerceAtMost(by2 - 1)
                val rowOff = py * w
                for (xi in 0 until 16) {
                    val c = pixels[rowOff + xs[xi]]
                    sum += abs(((c shr 16) and 0xff) - targetCoarse[tIdx++])
                    sum += abs(((c shr 8) and 0xff) - targetCoarse[tIdx++])
                    sum += abs((c and 0xff) - targetCoarse[tIdx++])
                }
            }
            if (sum / 384.0 <= 32.0) out += shift
        }
        return out
    }

    private fun cropNormalized(
        pixels: IntArray, w: Int, h: Int, b: GameColumnResult, rect: RectF4, shift: Double,
    ): ByteArray? {
        val x1 = (b.left + rect.x1 * b.width).roundToInt()
        val y1 = ((rect.y1 + shift) * h).roundToInt()
        val x2 = (b.left + rect.x2 * b.width).roundToInt()
        val y2 = ((rect.y2 + shift) * h).roundToInt()
        if (x1 < 0 || y1 < 0 || x2 > w || y2 > h || x2 <= x1 || y2 <= y1) return null
        val cw = x2 - x1; val ch = y2 - y1
        val out = ByteArray(32 * 64 * 3)
        var idx = 0
        for (y in 0 until 32) {
            val fy = (y + 0.5) * ch / 32.0 - 0.5
            val sy = fy.toInt().coerceIn(0, ch - 1)
            val sy2 = (sy + 1).coerceAtMost(ch - 1)
            val wy = (fy - sy).coerceIn(0.0, 1.0)
            val row1 = (y1 + sy) * w + x1
            val row2 = (y1 + sy2) * w + x1
            for (x in 0 until 64) {
                val fx = (x + 0.5) * cw / 64.0 - 0.5
                val sx = fx.toInt().coerceIn(0, cw - 1)
                val sx2 = (sx + 1).coerceAtMost(cw - 1)
                val wx = (fx - sx).coerceIn(0.0, 1.0)
                val c11 = pixels[row1 + sx]; val c12 = pixels[row1 + sx2]
                val c21 = pixels[row2 + sx]; val c22 = pixels[row2 + sx2]
                val w11 = (1 - wx) * (1 - wy); val w12 = wx * (1 - wy)
                val w21 = (1 - wx) * wy; val w22 = wx * wy
                val r = (((c11 shr 16) and 0xff) * w11 + ((c12 shr 16) and 0xff) * w12 + ((c21 shr 16) and 0xff) * w21 + ((c22 shr 16) and 0xff) * w22).roundToInt()
                val g = (((c11 shr 8) and 0xff) * w11 + ((c12 shr 8) and 0xff) * w12 + ((c21 shr 8) and 0xff) * w21 + ((c22 shr 8) and 0xff) * w22).roundToInt()
                val bl = ((c11 and 0xff) * w11 + (c12 and 0xff) * w12 + (c21 and 0xff) * w21 + (c22 and 0xff) * w22).roundToInt()
                out[idx++] = r.toByte()
                out[idx++] = g.toByte()
                out[idx++] = bl.toByte()
            }
        }
        return out
    }

    private fun meanDistance(pixels: ByteArray, reference: ByteArray): Double {
        var total = 0L
        for (i in pixels.indices) {
            total += abs((pixels[i].toInt() and 0xff) - (reference[i].toInt() and 0xff))
        }
        return total.toDouble() / pixels.size
    }

    private fun loadEntries(context: Context): List<ScreenEntry> {
        val raw = runCatching { context.assets.open("event-references.bin").use { it.readBytes() } }.getOrNull()
            ?: return emptyList()
        val buf = ByteBuffer.wrap(raw).order(ByteOrder.BIG_ENDIAN)
        val count = buf.int
        val out = ArrayList<ScreenEntry>(count)
        repeat(count) {
            val nLen = buf.short.toInt() and 0xffff
            val nBytes = ByteArray(nLen); buf.get(nBytes)
            val name = String(nBytes, Charsets.UTF_8)

            val aLen = buf.short.toInt() and 0xffff
            val aBytes = ByteArray(aLen); buf.get(aBytes)
            val actionName = String(aBytes, Charsets.UTF_8)

            val cx1 = buf.int; val cy1 = buf.int; val cx2 = buf.int; val cy2 = buf.int
            val col0 = buf.int; val col1 = buf.int
            val anchorCount = buf.short.toInt() and 0xffff
            val rectCount = buf.short.toInt() and 0xffff
            val rects = ArrayList<RectF4>(rectCount)
            repeat(rectCount) {
                rects += RectF4(buf.float, buf.float, buf.float, buf.float)
            }
            val patchSize = 32 * 64 * 3
            val patches = ArrayList<ByteArray>(rectCount)
            repeat(rectCount) {
                val p = ByteArray(patchSize); buf.get(p)
                patches += p
            }

            val first = patches[0]
            val coarse = IntArray(8 * 16 * 3)
            var cIdx = 0
            for (y in COARSE_Y) {
                for (x in COARSE_X) {
                    val pOff = (y * 64 + x) * 3
                    coarse[cIdx++] = first[pOff].toInt() and 0xff
                    coarse[cIdx++] = first[pOff + 1].toInt() and 0xff
                    coarse[cIdx++] = first[pOff + 2].toInt() and 0xff
                }
            }
            out += ScreenEntry(
                name, actionName,
                max(1, cx2 - cx1), max(1, cy2 - cy1), max(1, col1 - col0),
                anchorCount, rects, patches, coarse, buildShifts(name),
            )
        }
        return out
    }

    private fun buildShifts(name: String): DoubleArray {
        val list = LinkedHashSet<Double>()
        list += 0.0
        for (d in 1..4) {
            list += -d * 0.002; list += d * 0.002
        }
        for (d in 1..40) {
            list += -d * 0.002
        }
        for (s in doubleArrayOf(-0.005, 0.005, -0.01, 0.01, -0.02, 0.02, -0.035, 0.035)) {
            list += s
        }
        if (name in REWARD_CARDS || name == "flight_claim_large" || name == "card_claim_horizontal" || name == "collection_close_current") {
            for (d in 1..75) {
                list += -d / 2000.0; list += d / 2000.0
            }
            // Extra negative shifts for Android bottom gesture bar / browser chrome
            for (d in 36..80 step 2) {
                list += -d / 1000.0
            }
        }
        return list.toDoubleArray()
    }

    companion object {
        private val REWARD_CARDS = setOf("hiroshi_reward", "misae_reward", "bus_advance")
        private val COARSE_Y = intArrayOf(1, 5, 9, 13, 18, 22, 26, 30)
        private val COARSE_X = intArrayOf(1, 5, 9, 13, 17, 21, 25, 29, 34, 38, 42, 46, 50, 54, 58, 62)
        private val COARSE_YF = DoubleArray(8) { (COARSE_Y[it] + 0.5) / 32.0 }
        private val COARSE_XF = DoubleArray(16) { (COARSE_X[it] + 0.5) / 64.0 }
    }
}
