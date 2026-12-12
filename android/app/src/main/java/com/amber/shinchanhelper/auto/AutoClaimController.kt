package com.amber.shinchanhelper.auto

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import com.amber.shinchanhelper.accessibility.BrowserWindowRect
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.browser.BrowserManager
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.vision.AutoScene
import com.amber.shinchanhelper.vision.AutoSceneDetector
import com.amber.shinchanhelper.vision.NinjaAction
import kotlin.math.abs

/**
 * Full Android Auto controller supporting both single-browser (portrait/landscape) and
 * landscape split-screen dual-browser (e.g. Edge on left + Chrome on right).
 * Each visible browser window gets its own isolated detector crop, two-frame stability,
 * cooldowns, prank click history, and flight lock so the two sides never interfere.
 */
class AutoClaimController(context: Context, private val record: (String) -> Unit) {
    private val appContext = context.applicationContext
    private val browsers = BrowserManager(appContext)

    var running = false; private set
    var paused = false; private set
    var lastDetection = "尚未辨識"

    private inner class BrowserSession(val packageName: String, val label: String) {
        val detector = AutoSceneDetector(appContext)
        var pendingScene: AutoScene? = null
        var pendingAction: NinjaAction? = null
        var pendingAtMs: Long = 0L
        var stableStreak: Int = 0
        var cooldownUntilMs: Long = 0L
        var goHoldCooldownUntilMs: Long = 0L
        var flightWaitUntilMs: Long = 0L
        var lastPopupKey: String? = null
        var lastPopupAttempts: Int = 0
        var nextPopupRetryAtMs: Long = 0L
        val prankClickedHistory = ArrayList<Triple<Int, Int, Long>>()
        var lastStatus: String = "監看中"

        fun resetPending() {
            pendingScene = null
            pendingAction = null
            pendingAtMs = 0L
            stableStreak = 0
        }

        fun resetAll() {
            resetPending()
            cooldownUntilMs = 0L
            goHoldCooldownUntilMs = 0L
            flightWaitUntilMs = 0L
            lastPopupKey = null
            lastPopupAttempts = 0
            nextPopupRetryAtMs = 0L
            prankClickedHistory.clear()
            detector.resetFruitBoxChoice()
            lastStatus = "監看中"
        }
    }

    private val sessions = linkedMapOf(
        "com.microsoft.emmx" to BrowserSession("com.microsoft.emmx", "Edge"),
        "com.android.chrome" to BrowserSession("com.android.chrome", "Chrome"),
    )

    private var inFlight = false
    private var nonBrowserTicks = 0
    private var disconnectedTicks = 0
    private var turnOffset = 0

    fun start(): String {
        if (!CapturePreview.isActive) return "未啟動：請先授權並開始畫面擷取"
        val service = GestureService.instance ?: return "未啟動：無障礙服務尚未連線"
        val visible = service.visibleBrowserWindows().filter { isSupportedBrowser(it.packageName) }
        val fallbackPkg = service.resolveForegroundPackage() ?: GestureService.currentPackage
        if (visible.isEmpty() && !isSupportedBrowser(fallbackPkg)) {
            return "未啟動：請先切到 Chrome 或 Edge 遊戲畫面再按開始"
        }
        sessions.values.forEach { it.resetAll() }
        nonBrowserTicks = 0
        disconnectedTicks = 0
        inFlight = false
        turnOffset = 0
        GestureService.authorizeAutomation(true)
        running = true
        paused = false
        val activeLabels = if (visible.isNotEmpty()) {
            visible.mapNotNull { sessions[it.packageName]?.label }.joinToString(" + ")
        } else {
            sessions[fallbackPkg]?.label ?: fallbackPkg.orEmpty()
        }
        val modeNote = if (visible.size >= 2) "雙開分割：$activeLabels" else activeLabels
        record("啟動 Auto 自動玩（$modeNote）")
        return "Auto 自動玩運作中（$modeNote）"
    }

    fun pause(): String {
        if (!running) return "Auto 尚未啟動"
        paused = true
        sessions.values.forEach { it.resetPending() }
        GestureService.authorizeAutomation(false)
        record("使用者暫停 Auto 自動玩")
        return "Auto 已暫停"
    }

    fun resume(): String {
        if (!running) return "Auto 尚未啟動"
        val service = GestureService.instance
        if (!CapturePreview.isActive || service == null) {
            return "無法繼續：畫面擷取或無障礙服務未就緒"
        }
        val visible = service.visibleBrowserWindows().filter { isSupportedBrowser(it.packageName) }
        val fg = service.resolveForegroundPackage() ?: GestureService.currentPackage
        if (visible.isEmpty() && !isSupportedBrowser(fg)) {
            return "無法繼續：請先切回 Chrome 或 Edge 遊戲畫面"
        }
        paused = false
        nonBrowserTicks = 0
        disconnectedTicks = 0
        sessions.values.forEach { it.resetPending() }
        GestureService.authorizeAutomation(true)
        record("使用者恢復 Auto 自動玩")
        return "Auto 自動玩運作中"
    }

    fun stop(reason: String = "使用者停止 Auto 自動玩") {
        running = false
        paused = false
        inFlight = false
        nonBrowserTicks = 0
        disconnectedTicks = 0
        sessions.values.forEach { it.resetAll() }
        GestureService.authorizeAutomation(false)
        record(reason)
    }

    fun observe(bitmap: Bitmap) {
        if (!running || paused || inFlight) return
        if (!CapturePreview.isActive) {
            stop("畫面擷取已停止（${CapturePreview.status}）")
            return
        }
        val service = GestureService.instance
        if (service == null) {
            disconnectedTicks++
            sessions.values.forEach { it.resetPending() }
            lastDetection = "無障礙服務暫時未回應（$disconnectedTicks/3）"
            if (disconnectedTicks >= 3) {
                stop("無障礙服務已斷線，請至系統設定重新開啟")
            }
            return
        }
        disconnectedTicks = 0

        var visibleWins = service.visibleBrowserWindows().filter { isSupportedBrowser(it.packageName) }
        if (visibleWins.isEmpty()) {
            val fg = service.resolveForegroundPackage() ?: GestureService.currentPackage
            if (isSupportedBrowser(fg)) {
                // Fallback full-screen rect if AccessibilityWindowInfo momentarily omits bounds
                visibleWins = listOf(BrowserWindowRect(fg!!, 0, 0, bitmap.width, bitmap.height, true))
            }
        }

        if (visibleWins.isEmpty()) {
            nonBrowserTicks++
            sessions.values.forEach { it.resetPending() }
            GestureService.authorizeAutomation(false)
            val fg = service.resolveForegroundPackage() ?: GestureService.currentPackage
            lastDetection = "等待切回瀏覽器（目前：${fg ?: "其他畫面"}）"
            if (nonBrowserTicks >= 5) {
                stop("已離開瀏覽器畫面（目前：${fg ?: "未知"}），Auto 已安全停止")
            }
            return
        }
        if (nonBrowserTicks > 0) {
            nonBrowserTicks = 0
            GestureService.authorizeAutomation(true)
        }

        // Guard against screen rotation transition where bitmap and window rects briefly mismatch
        if (visibleWins.any { it.left < 0 || it.top < 0 || it.right > bitmap.width + 24 || it.bottom > bitmap.height + 24 }) {
            sessions.values.forEach { it.resetPending() }
            lastDetection = "螢幕方向切換中，等待畫面穩定…"
            return
        }

        val now = SystemClock.elapsedRealtime()
        val orderedWins = if (visibleWins.size > 1) {
            val startIdx = turnOffset % visibleWins.size
            turnOffset = (turnOffset + 1) % visibleWins.size
            visibleWins.indices.map { i -> visibleWins[(startIdx + i) % visibleWins.size] }
        } else {
            visibleWins
        }

        var dispatched = false
        for (win in orderedWins) {
            val session = sessions[win.packageName] ?: continue
            val clLeft = win.left.coerceIn(0, bitmap.width - 1)
            val clTop = win.top.coerceIn(0, bitmap.height - 1)
            val clRight = win.right.coerceIn(clLeft + 1, bitmap.width)
            val clBottom = win.bottom.coerceIn(clTop + 1, bitmap.height)
            val cropW = clRight - clLeft
            val cropH = clBottom - clTop
            if (cropW < 180 || cropH < 180) continue

            val useFullBitmap = visibleWins.size == 1 && clLeft <= 4 && clTop <= 4 &&
                cropW >= bitmap.width - 8 && cropH >= bitmap.height - 8
            val subBitmap = if (useFullBitmap) bitmap else Bitmap.createBitmap(bitmap, clLeft, clTop, cropW, cropH)
            try {
                if (!dispatched) {
                    dispatched = observeSingleWindow(
                        service = service,
                        session = session,
                        frame = subBitmap,
                        offsetX = if (useFullBitmap) 0 else clLeft,
                        offsetY = if (useFullBitmap) 0 else clTop,
                        now = now,
                    )
                }
            } finally {
                if (!useFullBitmap) subBitmap.recycle()
            }
        }

        lastDetection = if (visibleWins.size == 1) {
            sessions[visibleWins[0].packageName]?.lastStatus ?: "監看中"
        } else {
            visibleWins.mapNotNull { sessions[it.packageName] }
                .joinToString("\n") { s -> "${s.label}：${s.lastStatus}" }
        }
    }

    /** Returns true if a tap/hold gesture was dispatched for this window. */
    private fun observeSingleWindow(
        service: GestureService,
        session: BrowserSession,
        frame: Bitmap,
        offsetX: Int,
        offsetY: Int,
        now: Long,
    ): Boolean {
        if (now < session.cooldownUntilMs) {
            val remain = ((session.cooldownUntilMs - now) / 1000.0)
            session.lastStatus = "等待動畫（%.1f 秒）".format(remain)
            return false
        }

        val detection = runCatching { session.detector.detect(frame) }.getOrElse {
            session.resetPending()
            session.lastStatus = "辨識錯誤：${it.message ?: it.javaClass.simpleName}"
            return false
        }

        if (detection.scene in setOf(
                AutoScene.MAIN_GO, AutoScene.MAIN_AUTO, AutoScene.BLIND_BOX,
                AutoScene.REWARD_CLAIM, AutoScene.REWARD_CARD, AutoScene.BROWN_DICE,
                AutoScene.PURPLE_COLLECTION, AutoScene.JAIL_DICE,
            )
        ) {
            session.prankClickedHistory.clear()
            session.detector.resetFruitBoxChoice()
            if (detection.scene != AutoScene.FLIGHT_EVENT) session.flightWaitUntilMs = 0L
        }

        if (now < session.flightWaitUntilMs) {
            val allowedDuringFlight = detection.action?.label in setOf(
                "flight_claim", "event_close", "promo_decline", "promo_abandon_confirm",
            )
            if (!allowedDuringFlight) {
                session.resetPending()
                session.lastStatus = "紙飛機飛行中，等待領取…"
                return false
            }
        }

        if (detection.scene == AutoScene.MAIN_AUTO || detection.scene == AutoScene.PAYMENT_GUARD) {
            session.resetPending()
            if (detection.scene == AutoScene.MAIN_AUTO) session.lastPopupKey = null
            session.lastStatus = detection.reason
            return false
        }

        session.prankClickedHistory.removeAll { now - it.third > 12_000L }

        val localAction: NinjaAction? = if (detection.scene == AutoScene.PRANK_BUILDING && detection.candidates.isNotEmpty()) {
            val radius = (detection.gameWidthPx * 0.14).toInt().coerceAtLeast(50)
            detection.candidates.firstOrNull { cand ->
                session.prankClickedHistory.none { (hx, hy, _) -> abs(cand.x - hx) <= radius && abs(cand.y - hy) <= radius }
            } ?: detection.candidates.first()
        } else {
            detection.action
        }

        if (localAction == null || detection.scene == AutoScene.WAIT || detection.scene == AutoScene.BLIND_BOX_COMPLETE) {
            session.resetPending()
            if (detection.scene == AutoScene.WAIT) session.lastPopupKey = null
            session.lastStatus = detection.reason
            return false
        }

        // Map cropped window coordinates back to full-screen coordinates
        val action = if (offsetX == 0 && offsetY == 0) {
            localAction
        } else {
            NinjaAction(
                localAction.label,
                localAction.x + offsetX,
                localAction.y + offsetY,
                intArrayOf(
                    localAction.roi[0] + offsetX,
                    localAction.roi[1] + offsetY,
                    localAction.roi[2] + offsetX,
                    localAction.roi[3] + offsetY,
                ),
            )
        }

        if (action.label !in GestureService.ALLOWED_LABELS || action.roi.size != 4 ||
            action.x !in action.roi[0]..action.roi[2] || action.y !in action.roi[1]..action.roi[3]
        ) {
            session.resetPending()
            session.lastStatus = "安全略過：目標超出白名單範圍"
            return false
        }

        val popupKey = if (detection.scene in POPUP_BACKOFF_SCENES) {
            "${detection.scene.name}:${detection.screenKey}:${action.label}"
        } else null
        if (popupKey != null && popupKey == session.lastPopupKey && now < session.nextPopupRetryAtMs) {
            session.resetPending()
            val remainSec = ((session.nextPopupRetryAtMs - now) / 1000.0)
            session.lastStatus = "等待「${detection.scene.displayName}」關閉（%.0f 秒後重試）".format(remainSec)
            return false
        }

        if (detection.scene == AutoScene.MAIN_GO && now < session.goHoldCooldownUntilMs) {
            session.resetPending()
            val remain = ((session.goHoldCooldownUntilMs - now) / 1000.0)
            session.lastStatus = "GO 冷卻保護中（%.0f 秒）".format(remain)
            return false
        }

        val requiredStreak = if (detection.scene == AutoScene.MAIN_GO) 3 else 2
        val tol = (detection.gameWidthPx * 0.04).toInt().coerceIn(24, 64)
        val prev = session.pendingAction
        val matchesPrev = session.pendingScene == detection.scene && prev != null &&
            prev.label == action.label &&
            abs(prev.x - action.x) <= tol && abs(prev.y - action.y) <= tol &&
            (now - session.pendingAtMs) in 100L..6000L

        if (!matchesPrev) {
            session.pendingScene = detection.scene
            session.pendingAction = action
            session.pendingAtMs = now
            session.stableStreak = 1
            session.lastStatus = "發現「${detection.scene.displayName}」，確認中 (1/$requiredStreak)…"
            return false
        }
        session.stableStreak += 1
        session.pendingAtMs = now
        if (session.stableStreak < requiredStreak) {
            session.lastStatus = "發現「${detection.scene.displayName}」，確認中 (${session.stableStreak}/$requiredStreak)…"
            return false
        }

        session.resetPending()
        inFlight = true
        val holdMs = detection.holdMs
        val sceneName = detection.scene.displayName
        session.lastStatus = if (holdMs > 300L) "長按「$sceneName」啟動自動…" else "點擊「$sceneName」"

        service.performWhitelistedTap(action, session.packageName, durationMs = holdMs) { success ->
            inFlight = false
            if (!running || paused) return@performWhitelistedTap
            val doneAt = SystemClock.elapsedRealtime()
            if (success) {
                if (detection.scene == AutoScene.PRANK_BUILDING) {
                    session.prankClickedHistory += Triple(action.x, action.y, doneAt)
                }
                if (action.label == "flight_start") {
                    session.flightWaitUntilMs = doneAt + 45_000L
                } else if (action.label == "flight_claim") {
                    session.flightWaitUntilMs = 0L
                }
                if (action.label == "go_hold") {
                    session.goHoldCooldownUntilMs = doneAt + 12_000L
                }
                if (popupKey != null) {
                    val attempts = if (session.lastPopupKey == popupKey) session.lastPopupAttempts + 1 else 1
                    session.lastPopupKey = popupKey
                    session.lastPopupAttempts = attempts
                    val backoff = when (attempts) {
                        1 -> 8_000L
                        2 -> 18_000L
                        else -> 35_000L
                    }
                    session.nextPopupRetryAtMs = doneAt + backoff
                } else {
                    session.lastPopupKey = null
                    session.lastPopupAttempts = 0
                }
                val cooldown = when (detection.scene) {
                    AutoScene.MAIN_GO -> 4000L
                    AutoScene.PRANK_BUILDING -> 3200L
                    AutoScene.BLIND_BOX -> 2800L
                    AutoScene.FRUIT_BOX -> 2500L
                    AutoScene.BROWN_DICE, AutoScene.JAIL_DICE -> 2400L
                    else -> 2000L
                }
                session.cooldownUntilMs = doneAt + cooldown
                session.lastStatus = "已操作「$sceneName」，等待更新"
                record("[${session.label}] 已操作「$sceneName」(${action.x}, ${action.y})")
            } else {
                session.lastStatus = "「$sceneName」未獲接受，重試中"
                session.cooldownUntilMs = doneAt + 1500L
            }
        }
        return true
    }

    private fun isSupportedBrowser(packageName: String?): Boolean =
        listOf("Chrome", "Microsoft Edge").any {
            browsers.browserInfo(it).let { info -> info.installed && info.packageName == packageName }
        }

    companion object {
        private val POPUP_BACKOFF_SCENES = setOf(
            AutoScene.REWARD_CARD,
            AutoScene.ALBUM_DIALOG,
            AutoScene.PROMO_DECLINE,
            AutoScene.EVENT_POPUP,
            AutoScene.PROFILE_POPUP,
            AutoScene.TARGET_SWITCH_POPUP,
            AutoScene.SAFE_CLOSE,
            AutoScene.CONFIRM_POPUP,
        )
    }
}
