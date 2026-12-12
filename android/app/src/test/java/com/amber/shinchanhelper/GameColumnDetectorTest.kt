package com.amber.shinchanhelper

import com.amber.shinchanhelper.vision.GameColumnDetector
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GameColumnDetectorTest {
    private val detector = GameColumnDetector()

    @Test
    fun rejectsUndersizedFrame() {
        val pixels = IntArray(200 * 80)
        val result = detector.findCandidate(pixels, 200, 80)
        assertFalse(result.found)
    }

    @Test
    fun rejectsTruncatedPixelBuffer() {
        val pixels = IntArray(100)
        val result = detector.findCandidate(pixels, 500, 800)
        assertFalse(result.found)
    }

    @Test
    fun rejectsUniformBlankFrame() {
        val pixels = IntArray(500 * 800) { 0xFF101010.toInt() }
        val result = detector.findCandidate(pixels, 500, 800)
        assertFalse(result.found)
    }

    @Test
    fun findsSyntheticColumnWithSharpContrastEdges() {
        val width = 800
        val height = 1000
        val pixels = IntArray(width * height) { 0xFF101010.toInt() }
        val left = 180
        val right = 620
        for (y in 0 until height) {
            val rowOffset = y * width
            for (x in left until right) {
                pixels[rowOffset + x] = 0xFFF5F5F5.toInt()
            }
        }
        val result = detector.findCandidate(pixels, width, height)
        assertTrue(result.found)
        assertTrue(result.width in 400..480)
    }
}
