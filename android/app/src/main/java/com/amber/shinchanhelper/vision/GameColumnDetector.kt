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
 * Android observation-only port of FastDetector.commander_game_bounds.
 * A boundary candidate is not proof that a game scene was recognized and
 * never authorizes input.
 */
class GameColumnDetector {
    fun findCandidate(bitmap: Bitmap): GameColumnResult {
        val height = bitmap.height
        val width = bitmap.width
        if (height < 100 || width < 360) {
            return GameColumnResult(false, reason = "畫面尺寸不足，無法分析")
        }

        val pixels = IntArray(width * height)
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height)
        val sampleRows = (height * 0.22).toInt() until (height * 0.95).toInt() step 4

        for (span in intArrayOf(1, 2)) {
            for (minimumCoverage in doubleArrayOf(0.65, 0.55)) {
                val edges = ArrayList<Edge>()
                for (x in 1 until width - span) {
                    var strengthSum = 0L
                    var coveredRows = 0
                    var rowCount = 0
                    for (y in sampleRows) {
                        val a = pixels[y * width + x - 1]
                        val b = pixels[y * width + x - 1 + span]
                        val strength = (abs(red(a) - red(b)) + abs(green(a) - green(b)) + abs(blue(a) - blue(b))) / 3
                        strengthSum += strength
                        if (strength > 18) coveredRows++
                        rowCount++
                    }
                    if (rowCount == 0) continue
                    val average = strengthSum.toDouble() / rowCount
                    val coverage = coveredRows.toDouble() / rowCount
                    if (average > 30 && coverage > minimumCoverage) edges += Edge(x, average)
                }

                val choices = ArrayList<PairCandidate>()
                val minWidth = max(200.0, height * 0.40)
                val maxWidth = min(700.0, height * 0.76)
                for (i in edges.indices) {
                    val left = edges[i]
                    if (left.x <= 20) continue
                    for (j in i + 1 until edges.size) {
                        val right = edges[j]
                        val distance = right.x - left.x
                        if (right.x >= width - 20) break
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
        }
        return GameColumnResult(false, reason = "尚未找到可信的畫面邊界；未辨識或未確認時不操作")
    }

    private data class Edge(val x: Int, val strength: Double)
    private data class PairCandidate(val left: Int, val right: Int, val score: Double)

    private fun red(color: Int) = (color shr 16) and 0xff
    private fun green(color: Int) = (color shr 8) and 0xff
    private fun blue(color: Int) = color and 0xff
}
