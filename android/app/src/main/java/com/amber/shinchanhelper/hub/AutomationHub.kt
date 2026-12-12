package com.amber.shinchanhelper.hub

import android.accessibilityservice.AccessibilityServiceInfo
import android.content.Context
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.auto.AutoClaimController
import com.amber.shinchanhelper.browser.BrowserManager
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.multi.MultiTestManager
import com.amber.shinchanhelper.ninja.NinjaAutomationController
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

enum class AutomationMode(val label: String) {
    IDLE("待機"),
    AUTO("Auto 自動玩"),
    NINJA("Ninja 活動"),
}

enum class RunState(val label: String) {
    IDLE("待機中"),
    RUNNING("運作中"),
    PAUSED("已暫停"),
}

data class DashboardState(
    val mode: AutomationMode = AutomationMode.IDLE,
    val runState: RunState = RunState.IDLE,
    val statusDetail: String = "尚未啟動",
    val detectionText: String = "等待開始",
    val foregroundPackage: String? = null,
    val foregroundLabel: String = "未偵測",
    val chromeInstalled: Boolean = false,
    val edgeInstalled: Boolean = false,
    val captureActive: Boolean = false,
    val captureStatus: String = "尚未授權",
    val a11yEnabled: Boolean = false,
    val overlayPermission: Boolean = false,
    val overlayVisible: Boolean = false,
    val scanCount: Int = 0,
    val startedAtMs: Long = 0L,
    val multiStatus: String = "尚未切換",
    val records: List<String> = emptyList(),
)

/**
 * Shared state holder & observation loop so both the in-app dashboard and the floating mini
 * dashboard stay in sync while preserving all existing safety/whitelist controllers.
 */
object AutomationHub {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var initialized = false
    private lateinit var appContext: Context
    private lateinit var browserManager: BrowserManager
    private lateinit var autoController: AutoClaimController
    private lateinit var ninjaController: NinjaAutomationController
    private val multiManager = MultiTestManager()

    private val _state = MutableStateFlow(DashboardState())
    val state: StateFlow<DashboardState> = _state.asStateFlow()

    private var loopJob: Job? = null
    private var activeConsumers = 0

    fun ensureInit(context: Context) {
        if (initialized) return
        synchronized(this) {
            if (initialized) return
            appContext = context.applicationContext
            browserManager = BrowserManager(appContext)
            autoController = AutoClaimController(appContext) { msg -> addRecord(msg) }
            ninjaController = NinjaAutomationController(appContext) { msg -> addRecord(msg) }
            initialized = true
        }
        refreshEnvironment()
    }

    fun attachConsumer(context: Context) {
        ensureInit(context)
        activeConsumers += 1
        startLoopIfNeeded()
    }

    fun detachConsumer() {
        activeConsumers = (activeConsumers - 1).coerceAtLeast(0)
        if (activeConsumers == 0 && !autoController.running && !ninjaController.running) {
            loopJob?.cancel()
            loopJob = null
        }
    }

    fun setOverlayVisible(visible: Boolean) {
        _state.update { it.copy(overlayVisible = visible) }
    }

    fun addRecord(message: String) {
        _state.update { current ->
            val updated = (current.records + message).takeLast(50)
            current.copy(records = updated)
        }
    }

    fun refreshEnvironment() {
        if (!initialized) return
        val chrome = browserManager.browserInfo("Chrome")
        val edge = browserManager.browserInfo("Microsoft Edge")
        val service = GestureService.instance
        val visibleBrowsers = service?.visibleBrowserWindows().orEmpty()
        val fg = service?.resolveForegroundPackage() ?: GestureService.currentPackage
        val fgLabel = when {
            visibleBrowsers.size >= 2 -> visibleBrowsers.joinToString(" + ") {
                if (it.packageName == edge.packageName) "Edge" else "Chrome"
            } + "（雙開）"
            fg == chrome.packageName -> "Chrome"
            fg == edge.packageName -> "Edge"
            fg == appContext.packageName -> "Shinchan Helper"
            fg == null -> "未偵測"
            else -> "其他 App"
        }
        val a11y = isAccessibilityEnabled(appContext)
        val overlayOk = Settings.canDrawOverlays(appContext)
        _state.update {
            it.copy(
                foregroundPackage = fg,
                foregroundLabel = fgLabel,
                chromeInstalled = chrome.installed,
                edgeInstalled = edge.installed,
                captureActive = CapturePreview.isActive,
                captureStatus = CapturePreview.status,
                a11yEnabled = a11y,
                overlayPermission = overlayOk,
            )
        }
    }

    fun startAuto(): String {
        if (!initialized) return "尚未初始化"
        if (ninjaController.running) ninjaController.stop("切換至 Auto，Ninja 已停止")
        val result = autoController.start()
        if (autoController.running) {
            startLoopIfNeeded()
            _state.update {
                it.copy(
                    mode = AutomationMode.AUTO,
                    runState = RunState.RUNNING,
                    statusDetail = "Auto 領取運作中",
                    detectionText = "掃描獎勵領取畫面中…",
                    scanCount = 0,
                    startedAtMs = android.os.SystemClock.elapsedRealtime(),
                )
            }
        } else {
            addRecord(result)
            _state.update { it.copy(statusDetail = result) }
        }
        return result
    }

    fun startNinja(): String {
        if (!initialized) return "尚未初始化"
        if (autoController.running) autoController.stop("切換至 Ninja，Auto 已停止")
        val result = ninjaController.start()
        if (ninjaController.running) {
            startLoopIfNeeded()
            _state.update {
                it.copy(
                    mode = AutomationMode.NINJA,
                    runState = RunState.RUNNING,
                    statusDetail = "Ninja 運作中",
                    detectionText = "掃描忍者活動畫面中…",
                    scanCount = 0,
                    startedAtMs = android.os.SystemClock.elapsedRealtime(),
                )
            }
        } else {
            addRecord(result)
            _state.update { it.copy(statusDetail = result) }
        }
        return result
    }

    fun togglePause(): String {
        if (!initialized) return "尚未初始化"
        return when {
            autoController.running -> {
                val res = if (autoController.paused) autoController.resume() else autoController.pause()
                _state.update {
                    it.copy(
                        runState = if (autoController.paused) RunState.PAUSED else RunState.RUNNING,
                        statusDetail = if (autoController.paused) "Auto 已暫停" else "Auto 領取運作中",
                    )
                }
                res
            }
            ninjaController.running -> {
                val res = if (ninjaController.paused) ninjaController.resume() else ninjaController.pause()
                _state.update {
                    it.copy(
                        runState = if (ninjaController.paused) RunState.PAUSED else RunState.RUNNING,
                        statusDetail = if (ninjaController.paused) "Ninja 已暫停" else "Ninja 運作中",
                    )
                }
                res
            }
            else -> "目前沒有執行中的任務"
        }
    }

    fun stopAll(reason: String = "使用者停止自動化") {
        if (!initialized) return
        if (autoController.running) autoController.stop(reason)
        if (ninjaController.running) ninjaController.stop(reason)
        _state.update {
            it.copy(
                mode = AutomationMode.IDLE,
                runState = RunState.IDLE,
                statusDetail = "已停止",
                detectionText = "待機中",
                startedAtMs = 0L,
            )
        }
    }

    fun launchBrowser(name: String): String {
        if (!initialized) return "尚未初始化"
        val res = browserManager.launch(name)
        addRecord(res.message)
        return res.message
    }

    fun switchNextBrowser(): String {
        if (!initialized) return "尚未初始化"
        val browser = multiManager.nextBrowser()
        val r = browserManager.launch(browser)
        multiManager.onLaunchResult(browser, r)
        addRecord("帳號切換 $browser：${r.message}")
        _state.update { it.copy(multiStatus = multiManager.lastResult) }
        return multiManager.lastResult
    }

    private fun startLoopIfNeeded() {
        if (loopJob?.isActive == true) return
        loopJob = scope.launch {
            while (activeConsumers > 0 || autoController.running || ninjaController.running) {
                refreshEnvironment()
                val fg = GestureService.instance?.resolveForegroundPackage() ?: GestureService.currentPackage
                multiManager.observeForeground(fg)?.let {
                    addRecord(it.message)
                    _state.update { s -> s.copy(multiStatus = it.message) }
                }
                multiManager.expirePending()?.let {
                    addRecord(it.message)
                    _state.update { s -> s.copy(multiStatus = it.message) }
                }

                if (autoController.running && !autoController.paused) {
                    val frame = CapturePreview.snapshot()
                    if (frame != null) {
                        withContext(Dispatchers.Default) { autoController.observe(frame) }
                        frame.recycle()
                        _state.update { s ->
                            val stillRunning = autoController.running
                            val latestReason = s.records.lastOrNull() ?: "Auto 已安全停止"
                            s.copy(
                                mode = if (stillRunning) AutomationMode.AUTO else AutomationMode.IDLE,
                                runState = if (stillRunning) RunState.RUNNING else RunState.IDLE,
                                statusDetail = if (stillRunning) "Auto 監看運作中" else latestReason,
                                detectionText = autoController.lastDetection,
                                scanCount = s.scanCount + 1,
                                startedAtMs = if (stillRunning) s.startedAtMs else 0L,
                            )
                        }
                    }
                } else if (ninjaController.running && !ninjaController.paused) {
                    val frame = CapturePreview.snapshot()
                    if (frame != null) {
                        withContext(Dispatchers.Default) { ninjaController.observe(frame) }
                        frame.recycle()
                        _state.update { s ->
                            val stillRunning = ninjaController.running
                            val latestReason = s.records.lastOrNull() ?: "Ninja 已安全停止"
                            s.copy(
                                mode = if (stillRunning) AutomationMode.NINJA else AutomationMode.IDLE,
                                runState = if (stillRunning) RunState.RUNNING else RunState.IDLE,
                                statusDetail = if (stillRunning) "Ninja 監看運作中" else latestReason,
                                detectionText = ninjaController.lastDetection,
                                scanCount = s.scanCount + 1,
                                startedAtMs = if (stillRunning) s.startedAtMs else 0L,
                            )
                        }
                    }
                }
                delay(850)
            }
        }
    }

    fun isAccessibilityEnabled(context: Context): Boolean {
        val manager = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
        return manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
            .any { it.resolveInfo.serviceInfo.packageName == context.packageName && it.resolveInfo.serviceInfo.name.endsWith("GestureService") }
    }
}
