package com.amber.shinchanhelper.accessibility

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.graphics.Rect
import android.os.Handler
import android.os.Looper
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityWindowInfo
import com.amber.shinchanhelper.vision.NinjaAction

data class BrowserWindowRect(
    val packageName: String,
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
    val isFocused: Boolean,
) {
    val width: Int get() = right - left
    val height: Int get() = bottom - top
    fun contains(x: Int, y: Int): Boolean = x in left until right && y in top until bottom
}

class GestureService : AccessibilityService() {
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        val eventPkg = event?.packageName?.toString()
        val activeRootPkg = runCatching { rootInActiveWindow?.packageName?.toString() }.getOrNull()
        val resolved = when {
            activeRootPkg != null && activeRootPkg != packageName && activeRootPkg !in TRANSIENT_SYSTEM_PKGS -> activeRootPkg
            eventPkg != null && eventPkg != packageName && eventPkg !in TRANSIENT_SYSTEM_PKGS -> eventPkg
            else -> visibleBrowserWindows().firstOrNull()?.packageName ?: activeRootPkg ?: currentPackage
        }
        if (resolved != null) {
            currentPackage = resolved
        }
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

    fun performWhitelistedTap(
        action: NinjaAction,
        expectedPackage: String?,
        durationMs: Long = 80L,
        onResult: (Boolean) -> Unit,
    ) {
        Handler(Looper.getMainLooper()).post {
            val roi = action.roi
            val safeDuration = durationMs.coerceIn(50L, 2500L)
            if (!automationAuthorized || expectedPackage == null || expectedPackage !in SUPPORTED_BROWSER_PACKAGES ||
                action.label !in ALLOWED_LABELS || roi.size != 4 ||
                action.x !in roi[0]..roi[2] || action.y !in roi[1]..roi[3]) {
                onResult(false); return@post
            }

            // Verify target point actually sits inside a visible window belonging to expectedPackage
            // (works in both full-screen and landscape split-screen where the other half may hold focus).
            val targetWin = visibleBrowserWindows().firstOrNull { it.packageName == expectedPackage }
            val activePackage = resolveForegroundPackage()
            val windowOk = if (targetWin != null) {
                targetWin.contains(action.x, action.y)
            } else {
                activePackage == expectedPackage
            }
            if (!windowOk) {
                onResult(false); return@post
            }

            val path = Path().apply {
                moveTo(action.x.toFloat(), action.y.toFloat())
                // Stationary hold for long-press (e.g. go_hold) so H5 Canvas never treats it as drag
                if (safeDuration > 300L) {
                    lineTo(action.x.toFloat(), action.y.toFloat())
                } else {
                    val tapEndX = if (action.x < roi[2]) action.x + 1 else action.x - 1
                    lineTo(tapEndX.toFloat(), action.y.toFloat())
                }
            }
            val gesture = GestureDescription.Builder()
                .addStroke(GestureDescription.StrokeDescription(path, 0, safeDuration))
                .build()
            if (!dispatchGesture(gesture, object : GestureResultCallback() {
                    override fun onCompleted(gestureDescription: GestureDescription?) { onResult(true) }
                    override fun onCancelled(gestureDescription: GestureDescription?) { onResult(false) }
                }, null)) onResult(false)
        }
    }

    /**
     * Returns all visible supported browser application windows with their exact screen bounds.
     * In landscape split-screen, both Chrome and Edge appear here with separate left/right rects.
     */
    fun visibleBrowserWindows(): List<BrowserWindowRect> {
        val winList = runCatching { windows }.getOrNull()
        val found = LinkedHashMap<String, BrowserWindowRect>()
        if (winList != null) {
            for (win in winList) {
                if (win.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
                val pkg = runCatching { win.root?.packageName?.toString() }.getOrNull() ?: continue
                if (pkg !in SUPPORTED_BROWSER_PACKAGES) continue
                val rect = Rect()
                win.getBoundsInScreen(rect)
                if (rect.width() < 200 || rect.height() < 200) continue
                val existing = found[pkg]
                if (existing == null || rect.width() * rect.height() > existing.width * existing.height) {
                    found[pkg] = BrowserWindowRect(
                        pkg, rect.left, rect.top, rect.right, rect.bottom, win.isFocused || win.isActive,
                    )
                }
            }
        }
        if (found.isEmpty()) {
            val rootPkg = runCatching { rootInActiveWindow?.packageName?.toString() }.getOrNull()
            if (rootPkg in SUPPORTED_BROWSER_PACKAGES) {
                val rect = Rect()
                runCatching { rootInActiveWindow?.getBoundsInScreen(rect) }
                if (rect.width() >= 200 && rect.height() >= 200) {
                    found[rootPkg!!] = BrowserWindowRect(rootPkg, rect.left, rect.top, rect.right, rect.bottom, true)
                }
            }
        }
        return found.values.sortedBy { it.left }
    }

    fun isBrowserWindowVisible(expectedPackage: String?): Boolean {
        if (expectedPackage == null) return false
        val rootPkg = runCatching { rootInActiveWindow?.packageName?.toString() }.getOrNull()
        if (rootPkg == expectedPackage) return true
        return visibleBrowserWindows().any { it.packageName == expectedPackage }
    }

    fun resolveForegroundPackage(): String? {
        val rootPkg = runCatching { rootInActiveWindow?.packageName?.toString() }.getOrNull()
        if (rootPkg != null && rootPkg != packageName && rootPkg !in TRANSIENT_SYSTEM_PKGS) {
            currentPackage = rootPkg
            return rootPkg
        }
        val visibleBrowsers = visibleBrowserWindows()
        val focused = visibleBrowsers.firstOrNull { it.isFocused } ?: visibleBrowsers.firstOrNull()
        if (focused != null) {
            currentPackage = focused.packageName
            return focused.packageName
        }
        val current = currentPackage
        if (current != null && current != packageName && current !in TRANSIENT_SYSTEM_PKGS) return current
        return rootPkg ?: current
    }

    override fun onServiceConnected() {
        instance = this
        resolveForegroundPackage()
    }

    override fun onDestroy() {
        authorizeAutomation(false)
        if (instance === this) instance = null
        super.onDestroy()
    }

    companion object {
        const val TEST_REGION_LABEL = "手勢測試區域"
        private val TRANSIENT_SYSTEM_PKGS = setOf("com.android.systemui", "miui.systemui.plugin")
        val SUPPORTED_BROWSER_PACKAGES = setOf("com.android.chrome", "com.microsoft.emmx")
        val ALLOWED_LABELS = setOf(
            "wheel_start", "blue_claim", "confirm", "event_close",
            "firework_continue", "firework_close", "yellow_ring",
            "go_hold", "blind_box", "purple_collect", "brown_die", "jail_die",
            "profile_close", "target_switch_close", "activity_next_page",
            "reward_card", "safe_close",
            "collection_close", "card_claim", "share_close",
            "promo_decline", "promo_abandon_confirm", "train_close",
            "facebook_dismiss", "character_close",
            "flight_intro", "flight_start", "flight_claim",
            "album_confirm", "album_help_close", "album_close", "fruit_box",
        )
        @Volatile var instance: GestureService? = null
            private set
        @Volatile var currentPackage: String? = null
            private set
        @Volatile private var automationAuthorized = false
        fun authorizeAutomation(enabled: Boolean) { automationAuthorized = enabled }
        val isAutomationAuthorized: Boolean get() = automationAuthorized
    }
}
