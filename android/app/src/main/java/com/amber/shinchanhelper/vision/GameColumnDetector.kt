package com.amber.shinchanhelper.vision

import android.graphics.Bitmap
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

data class GameColumnResult(
    val found: Boolean,
    val left: Int = 0,
    val right: Int = 0,
    val reason: String,
) {
    val width: Int get() = right - left
}

/**
 * Android port of FastDetector.commander_game_bounds.
 * Uses row-sampled reads on Bitmap to avoid allocating a full-screen IntArray every frame.
 */
class GameColumnDetector {
    fun findCandidate(bitmap: Bitmap): GameColumnResult {
        val height = bitmap.height
        val width = bitmap.width
        if (height < 100 || width < 360) {
            return GameColumnResult(false, reason = "畫面尺寸不足，無法分析")
        }
        val rowStep = max(4, height / 240)
        val startY = (height * 0.22).toInt()
        val endY = (height * 0.95).toInt()
        val sampledRows = ArrayList<IntArray>()
        var y = startY
        while (y < endY) {
            val row = IntArray(width)
            bitmap.getPixels(row, 0, width, 0, y, width, 1)
            sampledRows += row
            y += rowStep
        }
        return findFromSampledRows(sampledRows, width, height)
    }

    fun findCandidate(pixels: IntArray, width: Int, height: Int): GameColumnResult {
        if (height < 100 || width < 360 || pixels.size < width * height) {
            return GameColumnResult(false, reason = "畫面尺寸不足，無法分析")
        }
        val rowStep = max(4, height / 240)
        val startY = (height * 0.22).toInt()
        val endY = (height * 0.95).toInt()
        val sampledRows = ArrayList<IntArray>()
        var y = startY
        while (y < endY) {
            sampledRows += pixels.copyOfRange(y * width, (y + 1) * width)
            y += rowStep
        }
        return findFromSampledRows(sampledRows, width, height)
    }

    private data class ScanPass(val span: Int, val minCoverage: Double, val minAverage: Double, val stepMin: Int)

    private fun findFromSampledRows(rows: List<IntArray>, width: Int, height: Int): GameColumnResult {
        val rowCount = rows.size
        if (rowCount == 0) return GameColumnResult(false, reason = "畫面尺寸不足，無法分析")

        val passes = listOf(
            ScanPass(1, 0.65, 30.0, 18),
            ScanPass(2, 0.65, 30.0, 18),
            // Dimmed modal backdrops (e.g. GET!! reward card) have lower contrast on outer pillarbox edges
            // but retain very high vertical coverage (80%+), preventing inner popup cards from stealing bounds.
            ScanPass(2, 0.80, 15.0, 12),
            ScanPass(4, 0.82, 15.0, 12),
            ScanPass(1, 0.55, 30.0, 18),
            ScanPass(2, 0.55, 30.0, 18),
        )

        for (pass in passes) {
            val edges = ArrayList<Edge>()
            for (x in 1 until width - pass.span) {
                var strengthSum = 0L
                var coveredRows = 0
                for (rIdx in 0 until rowCount) {
                    val row = rows[rIdx]
                    val a = row[x - 1]
                    val b = row[x - 1 + pass.span]
                    val strength = (abs(red(a) - red(b)) + abs(green(a) - green(b)) + abs(blue(a) - blue(b))) / 3
                    strengthSum += strength
                    if (strength > pass.stepMin) coveredRows++
                }
                val average = strengthSum.toDouble() / rowCount
                val coverage = coveredRows.toDouble() / rowCount
                if (average > pass.minAverage && coverage > pass.minCoverage) edges += Edge(x, average)
            }

            val choices = ArrayList<PairCandidate>()
            val minWidth = max(160.0, height * 0.36)
            val maxWidth = min((width - 8).toDouble(), height * 0.80)
            if (minWidth > maxWidth) continue
            for (i in edges.indices) {
                val left = edges[i]
                if (left.x <= 4) continue
                for (j in i + 1 until edges.size) {
                    val right = edges[j]
                    val distance = right.x - left.x
                    if (right.x >= width - 4) break
                    if (distance in minWidth.toInt()..maxWidth.toInt()) {
                        choices += PairCandidate(left.x, right.x, left.strength + right.strength)
                    }
                }
            }
            if (choices.isEmpty()) continue
            choices.sortByDescending { it.score }
            val best = choices.first()
            if (choices.drop(1).any { abs(it.left - best.left) > 20 && it.score >= best.score * 0.85 }) {
                return GameColumnResult(false, reason = "畫面中有多個相似欄位，依安全規則不猜測")
            }
            return GameColumnResult(
                found = true,
                left = best.left,
                right = best.right,
                reason = "找到一組候選畫面邊界；尚未辨識遊戲狀態",
            )
        }
        return GameColumnResult(false, reason = "尚未找到可信的畫面邊界；未辨識或未確認時不操作")
    }

    private data class Edge(val x: Int, val strength: Double)
    private data class PairCandidate(val left: Int, val right: Int, val score: Double)

    private fun red(color: Int) = (color shr 16) and 0xff
    private fun green(color: Int) = (color shr 8) and 0xff
    private fun blue(color: Int) = color and 0xff
}
