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

    fun start(): String {
        val foreground = GestureService.currentPackage
        if (!CapturePreview.isActive) return "未啟動：請先授權並開始畫面擷取"
        if (GestureService.instance == null) return "未啟動：AccessibilityService 尚未連線"
        val knownBrowser = listOf("Chrome", "Microsoft Edge").map { browsers.browserInfo(it) }
            .filter { it.installed }.map { it.packageName }
        if (foreground !in knownBrowser || !session.bind(foreground)) return "未啟動：目前前景不是已安裝的 Chrome 或 Edge"
        flow.reset()
        GestureService.authorizeAutomation(true)
        running = true; paused = false
        record("使用者啟動 Ninja；已綁定前景瀏覽器 $foreground")
        return "Ninja 已啟動；只會操作辨識白名單內的開始／領取按鈕"
    }

    fun pause(): String {
        if (!running) return "Ninja 尚未啟動"
        paused = true; flow.suspend(); GestureService.authorizeAutomation(false)
        record("使用者暫停 Ninja")
        return "已暫停；目前不會觸控"
    }

    fun resume(): String {
        if (!running) return "Ninja 尚未啟動"
        val foreground = GestureService.currentPackage
        if (!CapturePreview.isActive || GestureService.instance == null || !session.allows(foreground)) {
            return "無法繼續：擷取、無障礙服務或前景瀏覽器未就緒"
        }
        paused = false; GestureService.authorizeAutomation(true); flow.suspend()
        record("使用者恢復 Ninja；辨識需重新累積兩個畫面")
        return "已恢復；重新確認畫面後才會操作"
    }

    fun stop(reason: String = "使用者停止 Ninja") {
        running = false; paused = false; flow.suspend(); session.clear(); GestureService.authorizeAutomation(false)
        record(reason)
    }

    fun observe(bitmap: Bitmap, nowMs: Long = android.os.SystemClock.elapsedRealtime()) {
        if (!running || paused) return
        val foreground = GestureService.currentPackage
        if (!CapturePreview.isActive || !session.allows(foreground) || GestureService.instance == null) {
            stop("擷取／無障礙／前景瀏覽器中斷，Ninja 已安全停止")
            return
        }
        val detection = runCatching { detector.detect(bitmap) }.getOrElse {
            stop("Ninja 辨識錯誤，已安全停止：${it.message ?: it.javaClass.simpleName}"); return
        }
        lastScene = detection.scene
        lastDetection = "${detection.scene} · ${detection.reason}"
        if (detection.scene == NinjaScene.UNKNOWN) {
            flow.observe(NinjaScene.UNKNOWN, null, nowMs)
            stop("未知畫面，Ninja 已安全停止觸控")
            return
        }
        val plan = flow.observe(detection.scene, detection.action, nowMs) ?: return
        val target = detection.action ?: return
        if (target.label !in setOf("wheel_start", "blue_claim") ||
            target.x !in target.roi[0]..target.roi[2] || target.y !in target.roi[1]..target.roi[3]) {
            stop("辨識目標不符合操作白名單，已安全停止")
            return
        }
        val service = GestureService.instance ?: run { stop("AccessibilityService 中斷，已安全停止"); return }
        service.performWhitelistedTap(target, session.boundPackage) { success ->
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
