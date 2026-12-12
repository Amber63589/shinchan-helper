package com.amber.shinchanhelper.ninja

import android.content.Context
import android.graphics.Bitmap
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.browser.BrowserManager
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.vision.NinjaScene
import com.amber.shinchanhelper.vision.NinjaSceneDetector
import com.amber.shinchanhelper.multi.BrowserSessionGuard

/** Real-time Ninja runner. It has no scheduler of its own; the visible user-controlled screen loop calls observe(). */
class NinjaAutomationController(context: Context, private val record: (String) -> Unit) {
    private val detector = NinjaSceneDetector(context.applicationContext)
    private val flow = NinjaFlow(record)
    private val session = BrowserSessionGuard(setOf("com.android.chrome", "com.microsoft.emmx"))
    private val browsers = BrowserManager(context.applicationContext)
    var running = false; private set
    var paused = false; private set
    var lastDetection = "尚未辨識"
    var lastScene = NinjaScene.UNKNOWN
    private var nonBrowserTicks = 0
    private var disconnectedTicks = 0

    fun start(): String {
        val foreground = GestureService.instance?.resolveForegroundPackage() ?: GestureService.currentPackage
        if (!CapturePreview.isActive) return "未啟動：請先授權並開始畫面擷取"
        if (GestureService.instance == null) return "未啟動：無障礙服務尚未連線"
        val knownBrowser = listOf("Chrome", "Microsoft Edge").map { browsers.browserInfo(it) }
            .filter { it.installed }.map { it.packageName }
        if (foreground !in knownBrowser || !session.bind(foreground)) return "未啟動：請先切到 Chrome 或 Edge 遊戲畫面再按開始"
        flow.reset()
        nonBrowserTicks = 0
        disconnectedTicks = 0
        GestureService.authorizeAutomation(true)
        running = true; paused = false
        record("使用者啟動 Ninja 監看；已綁定前景瀏覽器 $foreground")
        return "Ninja 監看中：等待忍者活動開始／領取畫面"
    }

    fun pause(): String {
        if (!running) return "Ninja 尚未啟動"
        paused = true; flow.suspend(); GestureService.authorizeAutomation(false)
        record("使用者暫停 Ninja")
        return "已暫停；目前不會觸控"
    }

    fun resume(): String {
        if (!running) return "Ninja 尚未啟動"
        val foreground = GestureService.instance?.resolveForegroundPackage() ?: GestureService.currentPackage
        if (!CapturePreview.isActive || GestureService.instance == null || !session.allows(foreground)) {
            return "無法繼續：擷取、無障礙服務或前景瀏覽器未就緒"
        }
        nonBrowserTicks = 0
        disconnectedTicks = 0
        paused = false; GestureService.authorizeAutomation(true); flow.suspend()
        record("使用者恢復 Ninja；辨識需重新累積兩個畫面")
        return "已恢復；重新確認畫面後才會操作"
    }

    fun stop(reason: String = "使用者停止 Ninja") {
        running = false; paused = false; nonBrowserTicks = 0; disconnectedTicks = 0
        flow.suspend(); session.clear(); GestureService.authorizeAutomation(false)
        record(reason)
    }

    fun observe(bitmap: Bitmap, nowMs: Long = android.os.SystemClock.elapsedRealtime()) {
        if (!running || paused) return
        if (!CapturePreview.isActive) {
            stop("畫面擷取已停止（${CapturePreview.status}）")
            return
        }
        val service = GestureService.instance
        if (service == null) {
            disconnectedTicks++
            flow.suspend()
            lastDetection = "無障礙服務暫時未回應（$disconnectedTicks/3）"
            if (disconnectedTicks >= 3) stop("無障礙服務已斷線，Ninja 已安全停止")
            return
        }
        disconnectedTicks = 0
        val foreground = service.resolveForegroundPackage() ?: GestureService.currentPackage
        val browserOk = session.allows(foreground) || service.isBrowserWindowVisible(session.boundPackage)
        if (!browserOk) {
            nonBrowserTicks++
            flow.suspend()
            GestureService.authorizeAutomation(false)
            lastDetection = "等待切回瀏覽器（目前：$foreground）"
            if (nonBrowserTicks >= 4) stop("已離開綁定瀏覽器（目前：${foreground ?: "未知"}），Ninja 已安全停止")
            return
        }
        if (nonBrowserTicks > 0) {
            nonBrowserTicks = 0
            GestureService.authorizeAutomation(true)
        }
        val detection = runCatching { detector.detect(bitmap) }.getOrElse {
            stop("Ninja 辨識錯誤，已安全停止：${it.message ?: it.javaClass.simpleName}"); return
        }
        lastScene = detection.scene
        if (detection.scene == NinjaScene.UNKNOWN) {
            flow.observe(NinjaScene.UNKNOWN, null, nowMs)
            lastDetection = "監看中：等待忍者活動畫面（${detection.reason}）"
            return
        }
        lastDetection = "${detection.scene} · ${detection.reason}"
        val plan = flow.observe(detection.scene, detection.action, nowMs) ?: return
        val target = detection.action ?: return
        if (target.label !in setOf("wheel_start", "blue_claim") ||
            target.x !in target.roi[0]..target.roi[2] || target.y !in target.roi[1]..target.roi[3]) {
            stop("辨識目標不符合操作白名單，已安全停止")
            return
        }
        val activeService = GestureService.instance ?: run { stop("AccessibilityService 中斷，已安全停止"); return }
        activeService.performWhitelistedTap(target, session.boundPackage) { success ->
            if (!running || paused) return@performWhitelistedTap
            if (success) {
                flow.sent(plan, android.os.SystemClock.elapsedRealtime())
                record("Ninja 手勢回報成功；等待新畫面再次辨識")
            } else stop("系統拒絕手勢或目標畫面已變更，Ninja 已安全停止")
        }
    }

    private fun isSupportedBrowser(packageName: String?): Boolean =
        listOf("Chrome", "Microsoft Edge").any { browsers.browserInfo(it).let { info -> info.installed && info.packageName == packageName } }
}
