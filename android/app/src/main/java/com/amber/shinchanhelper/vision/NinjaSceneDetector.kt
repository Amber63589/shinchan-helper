package com.amber.shinchanhelper.vision

import android.content.Context
import android.graphics.Bitmap
import kotlin.math.abs
import kotlin.math.roundToInt

enum class NinjaScene { WHEEL_START, RUNNING, REWARD_CLAIM, UNKNOWN }

data class NinjaAction(val label: String, val x: Int, val y: Int, val roi: IntArray)

data class NinjaDetection(
    val scene: NinjaScene,
    val confidence: Double,
    val action: NinjaAction? = null,
    val reason: String,
)

/** Native port of the original NinjaDetector's narrow artwork whitelist. */
class NinjaSceneDetector(context: Context, private val columns: GameColumnDetector = GameColumnDetector()) {
    private val wheel = loadReferences(context, "ninja-wheel-start.bin")
    private val running = loadReferences(context, "ninja-ninja-running.bin")

    fun detect(bitmap: Bitmap): NinjaDetection {
        val width = bitmap.width
        val height = bitmap.height
        if (height < 100 || width < 360) {
            return NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = "畫面尺寸不足，無法分析")
        }
        val pixels = IntArray(width * height)
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
        val bounds = columns.findCandidate(pixels, width, height)
        if (!bounds.found) return NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = bounds.reason)
        match(pixels, width, height, bounds, "wheel_start", wheel)?.let { return it }
        match(pixels, width, height, bounds, "ninja_running", running.take(1))?.let { return it }
        rewardClaim(pixels, width, height, bounds)?.let { return it }
        return NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = "畫面不符合 Ninja 白名單，安全停止")
    }

    fun detectRewardClaim(bitmap: Bitmap): NinjaDetection {
        val width = bitmap.width
        val height = bitmap.height
        if (height < 100 || width < 360) {
            return NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = "畫面尺寸不足，無法分析")
        }
        val pixels = IntArray(width * height)
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
        val bounds = columns.findCandidate(pixels, width, height)
        if (!bounds.found) return NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = bounds.reason)
        return rewardClaim(pixels, width, height, bounds)
            ?: NinjaDetection(NinjaScene.UNKNOWN, 0.0, reason = "沒有找到符合原版藍色領取字形及獎勵版面的目標")
    }

    private fun match(
        pixels: IntArray, width: Int, height: Int, bounds: GameColumnResult,
        screen: String, references: List<ByteArray>,
    ): NinjaDetection? {
        val original = if (screen == "wheel_start") {
            ScreenSpec(590, 0, 1230, 1031, 68, 572,
                listOf(Rect(.435, .135, .565, .215), Rect(.44, .351, .56, .411), Rect(.43, .755, .57, .825)))
        } else {
            ScreenSpec(0, 0, 572, 1039, 24, 549,
                listOf(Rect(.32, .107, .69, .19)))
        }
        var ratio = (original.bottom - original.top).toDouble() /
            (original.columnBottom - original.columnTop) * bounds.width / height
        if (abs(ratio - 1.0) < .01) ratio = 1.0
        val shifts = if (screen == "wheel_start") {
            (0..70).flatMap { d -> if (d == 0) listOf(0.0) else listOf(-d / 2000.0, d / 2000.0) }
        } else listOf(0.0, -.005, .005, -.01, .01, -.02, .02, -.035, .035)
        for (shift in shifts) {
            if (original.rects.size != references.size) continue
            var matched = true
            for (i in original.rects.indices) {
                val rect = original.rects[i]
                val x1 = bounds.left + (rect.left * bounds.width).roundToInt()
                val x2 = bounds.left + (rect.right * bounds.width).roundToInt()
                val top = 1 + (rect.top - 1) * ratio + shift
                val bottom = 1 + (rect.bottom - 1) * ratio + shift
                val crop = cropNormalized(pixels, width, height, x1, top, x2, bottom)
                if (crop == null || meanDistance(crop, references[i]) > 16.0) {
                    matched = false
                    break
                }
            }
            if (matched) {
                if (screen == "ninja_running") {
                    return NinjaDetection(NinjaScene.RUNNING, 0.98, reason = "原版忍者進行中畫面參考圖符合（僅作狀態辨識）")
                }
                val button = original.rects.last()
                val left = bounds.left + (button.left * bounds.width).roundToInt()
                val right = bounds.left + (button.right * bounds.width).roundToInt()
                val top = ((1 + (button.top - 1) * ratio + shift) * height).roundToInt().coerceIn(0, height)
                val bottom = ((1 + (button.bottom - 1) * ratio + shift) * height).roundToInt().coerceIn(0, height)
                return NinjaDetection(
                    NinjaScene.WHEEL_START, 0.98,
                    NinjaAction("wheel_start", (left + right) / 2, (top + bottom) / 2, intArrayOf(left, top, right, bottom)),
                    "原版忍者畫面兩處插圖及開始控制同時符合",
                )
            }
        }
        return null
    }

    private fun rewardClaim(pixels: IntArray, width: Int, height: Int, bounds: GameColumnResult): NinjaDetection? {
        val x0 = bounds.left + (bounds.width * .05).roundToInt()
        val xEnd = bounds.right - (bounds.width * .05).roundToInt()
        val y0 = (height * .86).roundToInt().coerceAtLeast(0)
        val yEnd = (height * .98).roundToInt().coerceAtMost(height)
        if (xEnd <= x0 || yEnd <= y0) return null
        val rw = xEnd - x0
        val rh = yEnd - y0
        val visited = BooleanArray(rw * rh)
        val queue = IntArray(rw * rh)
        for (start in visited.indices) {
            if (visited[start] || !isBlue(pixels[(y0 + start / rw) * width + x0 + start % rw])) continue
            var head = 0
            var tail = 0
            queue[tail++] = start
            visited[start] = true
            var minX = rw; var minY = rh; var maxX = -1; var maxY = -1
            var count = 0
            while (head < tail) {
                val p = queue[head++]
                val x = p % rw; val y = p / rw
                count++; minX = minOf(minX, x); minY = minOf(minY, y); maxX = maxOf(maxX, x); maxY = maxOf(maxY, y)
                if (x > 0) {
                    val q = p - 1
                    if (!visited[q] && isBlue(pixels[(y0 + q / rw) * width + x0 + q % rw])) { visited[q] = true; queue[tail++] = q }
                }
                if (x + 1 < rw) {
                    val q = p + 1
                    if (!visited[q] && isBlue(pixels[(y0 + q / rw) * width + x0 + q % rw])) { visited[q] = true; queue[tail++] = q }
                }
                if (y > 0) {
                    val q = p - rw
                    if (!visited[q] && isBlue(pixels[(y0 + q / rw) * width + x0 + q % rw])) { visited[q] = true; queue[tail++] = q }
                }
                if (y + 1 < rh) {
                    val q = p + rw
                    if (!visited[q] && isBlue(pixels[(y0 + q / rw) * width + x0 + q % rw])) { visited[q] = true; queue[tail++] = q }
                }
            }
            val bw = maxX - minX + 1; val bh = maxY - minY + 1
            if (bw <= bounds.width * .30 || bw >= bounds.width * .43 ||
                bh <= bounds.width * .06 || bh >= bounds.width * .12 ||
                count.toDouble() / (bw * bh) <= .65) continue
            val left = x0 + minX; val top = y0 + minY; val right = x0 + maxX + 1; val bottom = y0 + maxY + 1
            val glyph = cropBoolean(pixels, width, height,
                left + (bw * .30).roundToInt(), top + (bh * .12).roundToInt(),
                left + (bw * .70).roundToInt(), top + (bh * .88).roundToInt(), 190) ?: continue
            val glyphBright = cropBoolean(pixels, width, height,
                left + (bw * .30).roundToInt(), top + (bh * .12).roundToInt(),
                left + (bw * .70).roundToInt(), top + (bh * .88).roundToInt(), 220) ?: continue
            if (!matchesClaimGlyph(glyph) && !matchesClaimGlyph(glyphBright)) continue
            val centerX = (left + right) / 2.0
            val relativeX = (centerX - bounds.left) / bounds.width
            val dim = sideIsDim(pixels, width, height, bounds)
            val pairLayout = relativeX > .60 && relativeX < .85 &&
                colorRatio(pixels, width, height, bounds, .04, .89, .50, .965) { r, g, b -> r > 210 && g > 80 && g < 190 && b < 130 } > .20 &&
                colorRatio(pixels, width, height, bounds, .04, .70, .96, .89) { r, g, b -> r > 235 && g > 235 && b > 235 } > .35
            val centeredLayout = relativeX > .45 && relativeX < .55 && dim
            if (!pairLayout && !centeredLayout) continue
            if (centeredLayout && centerX <= bounds.left + bounds.width * .50) continue
            return NinjaDetection(NinjaScene.REWARD_CLAIM, .97,
                NinjaAction("blue_claim", (left + right) / 2, (top + bottom) / 2, intArrayOf(left, top, right, bottom)),
                "藍色按鈕幾何、原版領取字形與獎勵版面同時符合")
        }
        return null
    }

    private fun isBlue(color: Int): Boolean = ((color shr 16) and 0xff) < 90 &&
        ((color shr 8) and 0xff) > 160 && (color and 0xff) > 210

    private fun sideIsDim(pixels: IntArray, width: Int, height: Int, bounds: GameColumnResult): Boolean {
        var total = 0; var dark = 0
        val leftStart = bounds.left + (bounds.width * .03).roundToInt()
        val leftEnd = bounds.left + (bounds.width * .14).roundToInt()
        val rightStart = bounds.left + (bounds.width * .86).roundToInt()
        val rightEnd = bounds.left + (bounds.width * .97).roundToInt()
        for (y in (height * .25).roundToInt() until (height * .78).roundToInt()) {
            for (x in leftStart..leftEnd) {
                if (x !in 0 until width || y !in 0 until height) continue
                val c = pixels[y * width + x]
                total++; if (maxOf((c shr 16) and 0xff, (c shr 8) and 0xff, c and 0xff) < 155) dark++
            }
            for (x in rightStart..rightEnd) {
                if (x !in 0 until width || y !in 0 until height) continue
                val c = pixels[y * width + x]
                total++; if (maxOf((c shr 16) and 0xff, (c shr 8) and 0xff, c and 0xff) < 155) dark++
            }
        }
        return total > 0 && dark.toDouble() / total > .65
    }

    private fun colorRatio(pixels: IntArray, width: Int, height: Int, bounds: GameColumnResult,
                           x1: Double, y1: Double, x2: Double, y2: Double,
                           predicate: (Int, Int, Int) -> Boolean): Double {
        val left = (bounds.left + bounds.width * x1).roundToInt().coerceAtLeast(0)
        val right = (bounds.left + bounds.width * x2).roundToInt().coerceAtMost(width)
        val top = (height * y1).roundToInt().coerceAtLeast(0)
        val bottom = (height * y2).roundToInt().coerceAtMost(height)
        var count = 0; val total = (right - left) * (bottom - top)
        if (total <= 0) return 0.0
        for (y in top until bottom) for (x in left until right) {
            val c = pixels[y * width + x]
            if (predicate((c shr 16) and 0xff, (c shr 8) and 0xff, c and 0xff)) count++
        }
        return count.toDouble() / total
    }

    private fun cropBoolean(pixels: IntArray, width: Int, height: Int, x1: Int, y1: Int, x2: Int, y2: Int, level: Int): BooleanArray? {
        if (x1 < 0 || y1 < 0 || x2 > width || y2 > height || x2 <= x1 || y2 <= y1) return null
        val sourceWidth = x2 - x1; val sourceHeight = y2 - y1
        val source = BooleanArray(sourceWidth * sourceHeight)
        var minX = sourceWidth; var maxX = -1; var minY = sourceHeight; var maxY = -1; var count = 0
        for (y in 0 until sourceHeight) for (x in 0 until sourceWidth) {
            val c = pixels[(y1 + y) * width + x1 + x]
            val white = ((c shr 16) and 0xff) > level && ((c shr 8) and 0xff) > level && (c and 0xff) > level
            source[y * sourceWidth + x] = white
            if (white) { count++; minX = minOf(minX, x); maxX = maxOf(maxX, x); minY = minOf(minY, y); maxY = maxOf(maxY, y) }
        }
        if (count < 30 || maxX - minX < 10 || maxY - minY < 6) return null
        val croppedWidth = maxX - minX + 1; val croppedHeight = maxY - minY + 1
        val values = BooleanArray(64 * 20)
        for (y in 0 until 20) for (x in 0 until 64) {
            val sx = minX + ((x + .5) * croppedWidth / 64).toInt().coerceAtMost(croppedWidth - 1)
            val sy = minY + ((y + .5) * croppedHeight / 20).toInt().coerceAtMost(croppedHeight - 1)
            values[y * 64 + x] = source[sy * sourceWidth + sx]
        }
        return values
    }

    private fun matchesClaimGlyph(mask: BooleanArray): Boolean =
        claimWords.any { reference -> compareGlyph(mask, reference) }

    private fun compareGlyph(mask: BooleanArray, reference: BooleanArray): Boolean {
        val expandedMask = dilate(mask); val expandedRef = dilate(reference)
        var maskCount = 0; var refCount = 0; var precisionHit = 0; var recallHit = 0
        for (i in mask.indices) {
            if (mask[i]) { maskCount++; if (expandedRef[i]) precisionHit++ }
            if (reference[i]) { refCount++; if (expandedMask[i]) recallHit++ }
        }
        return maskCount >= 30 && refCount > 0 && precisionHit.toDouble() / maskCount >= .92 && recallHit.toDouble() / refCount >= .85
    }

    private fun dilate(source: BooleanArray): BooleanArray {
        val result = BooleanArray(source.size)
        for (y in 0 until 20) for (x in 0 until 64) {
            if (!source[y * 64 + x]) continue
            for (dy in -1..1) for (dx in -1..1) {
                val nx = x + dx; val ny = y + dy
                if (nx in 0 until 64 && ny in 0 until 20) result[ny * 64 + nx] = true
            }
        }
        return result
    }

    private fun cropNormalized(pixels: IntArray, width: Int, height: Int, x1: Int, y1f: Double, x2: Int, y2f: Double): ByteArray? {
        val y1 = y1f.roundToInt()
        val y2 = y2f.roundToInt()
        if (x1 < 0 || y1 < 0 || x2 > width || y2 > height || x2 <= x1 || y2 <= y1) return null
        val out = ByteArray(32 * 64 * 3)
        var index = 0
        for (y in 0 until 32) for (x in 0 until 64) {
            val fx = (x + .5) * (x2 - x1) / 64.0 - .5
            val fy = (y + .5) * (y2 - y1) / 32.0 - .5
            val sx = fx.toInt().coerceIn(0, x2 - x1 - 1)
            val sy = fy.toInt().coerceIn(0, y2 - y1 - 1)
            val sx2 = (sx + 1).coerceAtMost(x2 - x1 - 1)
            val sy2 = (sy + 1).coerceAtMost(y2 - y1 - 1)
            val wx = (fx - sx).coerceIn(0.0, 1.0); val wy = (fy - sy).coerceIn(0.0, 1.0)
            val a = pixels[(y1 + sy) * width + x1 + sx]
            val b = pixels[(y1 + sy) * width + x1 + sx2]
            val c = pixels[(y1 + sy2) * width + x1 + sx]
            val d = pixels[(y1 + sy2) * width + x1 + sx2]
            for (shift in intArrayOf(16, 8, 0)) {
                val av = (a shr shift) and 0xff; val bv = (b shr shift) and 0xff
                val cv = (c shr shift) and 0xff; val dv = (d shr shift) and 0xff
                val value = (av * (1 - wx) * (1 - wy) + bv * wx * (1 - wy) + cv * (1 - wx) * wy + dv * wx * wy).roundToInt()
                out[index++] = value.toByte()
            }
        }
        return out
    }

    private fun meanDistance(pixels: ByteArray, reference: ByteArray): Double {
        var total = 0L
        for (i in pixels.indices) total += abs((pixels[i].toInt() and 0xff) - (reference[i].toInt() and 0xff))
        return total.toDouble() / pixels.size
    }

    private fun loadReferences(context: Context, file: String): List<ByteArray> {
        val bytes = context.assets.open(file).use { it.readBytes() }
        val count = littleInt(bytes, 0)
        require(littleInt(bytes, 4) == 32 && littleInt(bytes, 8) == 64 && littleInt(bytes, 12) == 3)
        require(bytes.size == 16 + count * 32 * 64 * 3 * 2)
        return (0 until count).map { sample ->
            val out = ByteArray(32 * 64 * 3)
            var offset = 16 + sample * out.size * 2
            for (i in out.indices) {
                val value = (bytes[offset].toInt() and 0xff) or ((bytes[offset + 1].toInt() and 0xff) shl 8)
                require(value in 0..255) { "參考圖像素範圍錯誤" }
                out[i] = value.toByte()
                offset += 2
            }
            out
        }
    }

    private fun littleInt(bytes: ByteArray, offset: Int): Int =
        (bytes[offset].toInt() and 0xff) or ((bytes[offset + 1].toInt() and 0xff) shl 8) or
            ((bytes[offset + 2].toInt() and 0xff) shl 16) or ((bytes[offset + 3].toInt() and 0xff) shl 24)

    private data class Rect(val left: Double, val top: Double, val right: Double, val bottom: Double)
    private data class ScreenSpec(val left: Int, val top: Int, val right: Int, val bottom: Int,
                                  val columnTop: Int, val columnBottom: Int, val rects: List<Rect>)

    private val claimWords by lazy {
        listOf("01800000000000000383fffc0fffc00003c3fff03fffe0000fe00f000f0ffffe1e780f0007033ffe7c38fff00703000efc18c03007ff1c0effe0c03007ff1c0e6fc0fff007031c0e0000fff007031c387ff8c03007ff06387ff8fff007ff07f80038c030070303f00060c030070303f00060fff0070f03f01fc0fff00fff03f00fc030003fff07f803c070e000033e3e01c3c03c0003fc0f0043801c00030006",
            "0381fff8000000000f87fff81fffe0000f801f801ffff0061fc00e000f879fff7c70fff00e071ffff039fff80f870c07f03980380fff1c07ffc180380fff1e0e0001fff80e070e0e000180380e070e0efff9fff80fff03b80079fff80f8f03f8007180380e0703f801f180380e0701f011c1fff80fbf01f01f8000007fff03f80f8060401fc70ffe0381f1f000079e0f01c7803800071c070007000800070000").map { hex ->
            val packed = ByteArray(hex.length / 2) { i -> hex.substring(i * 2, i * 2 + 2).toInt(16).toByte() }
            BooleanArray(20 * 64) { i -> ((packed[i / 8].toInt() and 0xff) and (1 shl (7 - i % 8))) != 0 }
        }
    }
}
