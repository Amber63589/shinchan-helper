package com.amber.shinchanhelper.accessibility

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.view.accessibility.AccessibilityEvent
import android.graphics.Rect
import android.os.Handler
import android.os.Looper
import com.amber.shinchanhelper.vision.NinjaAction

class GestureService : AccessibilityService() {
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        currentPackage = event?.packageName?.toString()
    }
    override fun onInterrupt() { authorizeAutomation(false) }

    fun performSingleTestGesture(onResult: (Boolean) -> Unit) {
        if (rootInActiveWindow?.packageName?.toString() != packageName) { onResult(false); return }
        val region = rootInActiveWindow?.findAccessibilityNodeInfosByText(TEST_REGION_LABEL)
            ?.firstOrNull { it.text?.toString() == TEST_REGION_LABEL }
        if (region == null) { onResult(false); return }
        val bounds = Rect().also(region::getBoundsInScreen)
        if (bounds.width() < 100 || bounds.height() < 50) { onResult(false); return }
        val startX = bounds.centerX().toFloat()
        val startY = bounds.centerY().toFloat()
        val path = Path().apply { moveTo(startX, startY); lineTo((startX + 80).coerceAtMost(bounds.right - 1f), startY) }
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, 0, 350))
            .build()
        if (!dispatchGesture(gesture, object : GestureResultCallback() {
                override fun onCompleted(gestureDescription: GestureDescription?) { onResult(true) }
                override fun onCancelled(gestureDescription: GestureDescription?) { onResult(false) }
            }, null)) onResult(false)
    }

    fun performWhitelistedTap(action: NinjaAction, expectedPackage: String?, onResult: (Boolean) -> Unit) {
        Handler(Looper.getMainLooper()).post {
            val activePackage = currentPackage
            val root = rootInActiveWindow
            val allowedPackage = activePackage == "com.android.chrome" || activePackage == "com.microsoft.emmx"
            val roi = action.roi
            if (!automationAuthorized || !allowedPackage || expectedPackage == null || activePackage != expectedPackage || root?.packageName?.toString() != expectedPackage ||
                action.label !in setOf("wheel_start", "blue_claim") || roi.size != 4 ||
                action.x !in roi[0]..roi[2] || action.y !in roi[1]..roi[3]) {
                onResult(false); return@post
            }
            val tapEndX = if (action.x < roi[2]) action.x + 1 else action.x - 1
            val path = Path().apply {
                moveTo(action.x.toFloat(), action.y.toFloat())
                lineTo(tapEndX.toFloat(), action.y.toFloat())
            }
            val gesture = GestureDescription.Builder()
                .addStroke(GestureDescription.StrokeDescription(path, 0, 80))
                .build()
            if (!dispatchGesture(gesture, object : GestureResultCallback() {
                    override fun onCompleted(gestureDescription: GestureDescription?) { onResult(true) }
                    override fun onCancelled(gestureDescription: GestureDescription?) { onResult(false) }
                }, null)) onResult(false)
        }
    }

    companion object {
        const val TEST_REGION_LABEL = "手勢測試區域"
        @Volatile var instance: GestureService? = null
            private set
        @Volatile var currentPackage: String? = null
            private set
        @Volatile private var automationAuthorized = false
        fun authorizeAutomation(enabled: Boolean) { automationAuthorized = enabled }
        val isAutomationAuthorized: Boolean get() = automationAuthorized
    }

    override fun onServiceConnected() { instance = this }
    override fun onDestroy() { authorizeAutomation(false); if (instance === this) instance = null; super.onDestroy() }
}
