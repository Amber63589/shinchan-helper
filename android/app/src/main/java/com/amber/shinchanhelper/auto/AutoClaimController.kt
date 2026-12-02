package com.amber.shinchanhelper.auto

import android.content.Context
import android.graphics.Bitmap
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.browser.BrowserManager
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.vision.NinjaScene
import com.amber.shinchanhelper.vision.NinjaSceneDetector
import com.amber.shinchanhelper.multi.BrowserSessionGuard

/** User-started Auto subset: one verified reward claim; no blind retry or other scene action. */
class AutoClaimController(context: Context, private val record: (String) -> Unit) {
    private val detector = NinjaSceneDetector(context.applicationContext)
    private val flow = AutoClaimFlow()
    private val session = BrowserSessionGuard(setOf("com.android.chrome", "com.microsoft.emmx"))
    private val browsers = BrowserManager(context.applicationContext)
    var running = false; private set
    var paused = false; private set
    var lastDetection = "尚未辨識"

    fun start(): String {
        val foreground = GestureService.currentPackage
        if (!CapturePreview.isActive) return "未啟動：請先授權並開始畫面擷取"
        if (GestureService.instance == null) return "未啟動：AccessibilityService 尚未連線"
        if (!isSupportedBrowser(foreground) || !session.bind(foreground)) return "未啟動：目前前景不是已安裝的 Chrome 或 Edge"
        flow.reset()
        GestureService.authorizeAutomation(true)
        running = true; paused = false
        record("使用者啟動 Auto 領取子功能；綁定前景瀏覽器 $foreground")
        return "Auto 已啟動：只辨識符合原版規則的獎勵領取按鈕，最多送出一次"
    }

    fun pause(): String {
        if (!running) return "Auto 尚未啟動"
        paused = true; flow.suspend(); GestureService.authorizeAutomation(false)
        record("使用者暫停 Auto 領取子功能")
        return "Auto 已暫停；不會觸控"
    }

    fun resume(): String {
        if (!running) return "Auto 尚未啟動"
        if (!CapturePreview.isActive || GestureService.instance == null || !session.allows(GestureService.currentPackage)) {
            return "無法繼續：擷取、無障礙服務或前景瀏覽器未就緒"
        }
        paused = false; flow.suspend(); GestureService.authorizeAutomation(!flow.hasSent)
        record("使用者恢復 Auto；需重新累積兩個畫面")
        return "Auto 已恢復；只會重新確認尚未送出的領取目標"
    }

    fun stop(reason: String = "使用者停止 Auto 領取子功能") {
        running = false; paused = false; flow.suspend(); session.clear(); GestureService.authorizeAutomation(false)
        record(reason)
    }

    fun observe(bitmap: Bitmap) {
        if (!running || paused) return
        if (!CapturePreview.isActive || GestureService.instance == null || !session.allows(GestureService.currentPackage)) {
            stop("擷取／無障礙／前景瀏覽器中斷，Auto 已安全停止"); return
        }
        val detection = runCatching { detector.detectRewardClaim(bitmap) }.getOrElse {
            stop("Auto 領取辨識錯誤，已安全停止：${it.message ?: it.javaClass.simpleName}"); return
        }
        lastDetection = "${detection.scene} · ${detection.reason}"
        if (detection.scene != NinjaScene.REWARD_CLAIM) {
            stop(if (flow.hasSent) "領取目標已不再符合畫面規則；已停止，不推定遊戲是否接受手勢"
                else "目前畫面不是白名單獎勵領取畫面，Auto 已安全停止")
            return
        }
        val plan = flow.observe(detection.scene, detection.action, android.os.SystemClock.elapsedRealtime()) ?: return
        val action = plan.action
        if (action.label != "blue_claim" || action.roi.size != 4 ||
            action.x !in action.roi[0]..action.roi[2] || action.y !in action.roi[1]..action.roi[3]) {
            stop("領取目標不符合原版白名單 ROI，Auto 已安全停止"); return
        }
        val service = GestureService.instance ?: run { stop("AccessibilityService 中斷，Auto 已安全停止"); return }
        service.performWhitelistedTap(action, session.boundPackage) { success ->
            if (!running || paused) return@performWhitelistedTap
            if (success && flow.markSent(plan)) record("系統已送出一次白名單領取手勢；等待重新辨識，不會重複點擊")
            else stop("領取手勢遭系統拒絕或操作許可過期，Auto 已安全停止")
        }
    }

    private fun isSupportedBrowser(packageName: String?): Boolean =
        listOf("Chrome", "Microsoft Edge").any { browsers.browserInfo(it).let { info -> info.installed && info.packageName == packageName } }
}
