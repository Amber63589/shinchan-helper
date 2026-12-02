package com.amber.shinchanhelper

import android.accessibilityservice.AccessibilityServiceInfo
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.accessibility.AccessibilityManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.auto.AutoClaimController
import com.amber.shinchanhelper.browser.BrowserManager
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.capture.ScreenCaptureManager
import com.amber.shinchanhelper.multi.MultiTestManager
import com.amber.shinchanhelper.ninja.NinjaAutomationController
import com.amber.shinchanhelper.vision.GameColumnDetector
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private enum class AppPage(val label: String) {
    HOME("總覽"), SETUP("初次設定"), AUTOMATION("Auto"), ACCOUNTS("雙帳號"), NINJA("Ninja"), RECORDS("操作紀錄"), SETTINGS("設定／診斷")
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(
                primary = Color(0xFF3B82F6), onPrimary = Color.White,
                background = Color(0xFF111827), onBackground = Color(0xFFF9FAFB),
                surface = Color(0xFF1F2937), onSurface = Color(0xFFF9FAFB),
                surfaceVariant = Color(0xFF172033), onSurfaceVariant = Color(0xFFD1D5DB),
                secondary = Color(0xFF22C55E), error = Color(0xFFEF4444)
            )) { FormalApp() }
        }
    }
}

@Composable
private fun FormalApp() {
    val context = LocalContext.current
    val browserManager = remember { BrowserManager(context) }
    val captureManager = remember { ScreenCaptureManager(context) }
    val multiManager = remember { MultiTestManager() }
    val columnDetector = remember { GameColumnDetector() }
    val prefs = remember { context.getSharedPreferences("user_setup", Context.MODE_PRIVATE) }
    val records = remember { mutableStateListOf<String>() }
    var page by remember { mutableStateOf(if (prefs.getBoolean("setup_complete", false)) AppPage.HOME else AppPage.SETUP) }
    var setupStep by remember { mutableStateOf(0) }
    var loginA by remember { mutableStateOf(prefs.getBoolean("login_a_confirmed", false)) }
    var loginB by remember { mutableStateOf(prefs.getBoolean("login_b_confirmed", false)) }
    var foreground by remember { mutableStateOf(GestureService.currentPackage) }
    var captureStatus by remember { mutableStateOf(CapturePreview.status) }
    var preview by remember { mutableStateOf(CapturePreview.bitmap) }
    var a11y by remember { mutableStateOf(isAccessibilityServiceEnabled(context)) }
    var autoStatus by remember { mutableStateOf("尚未啟動") }
    var autoDetection by remember { mutableStateOf("尚未辨識") }
    var ninjaStatus by remember { mutableStateOf("尚未啟動") }
    var ninjaDetection by remember { mutableStateOf("尚未辨識") }
    var multiStatus by remember { mutableStateOf(multiManager.lastResult) }
    var gestureResult by remember { mutableStateOf("尚未執行") }
    var boundsResult by remember { mutableStateOf("尚未分析") }
    val scope = rememberCoroutineScope()
    val ninja = remember { NinjaAutomationController(context) { records.add(it) } }
    val auto = remember { AutoClaimController(context) { records.add(it) } }

    val projectionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK && result.data != null) {
            runCatching { captureManager.start(result.resultCode, result.data!!) }
                .onSuccess { records.add("畫面擷取已取得同意，正在建立即時預覽") }
                .onFailure { captureStatus = "啟動失敗：${it.message ?: "未知原因"}"; records.add(captureStatus) }
        } else {
            captureStatus = "尚未授權"; CapturePreview.clear("使用者未授權畫面擷取")
            records.add("畫面擷取未開始：未取得系統授權")
        }
    }

    DisposableEffect(Unit) {
        CapturePreview.onChanged = { captureStatus = CapturePreview.status; preview = CapturePreview.bitmap }
        onDispose {
            CapturePreview.onChanged = null
            ninja.stop("App 離開前景，Ninja 已停止")
            auto.stop("App 離開前景，Auto 已停止")
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            foreground = GestureService.currentPackage
            multiManager.observeForeground(foreground)?.let { records.add(it.message); multiStatus = it.message }
            multiManager.expirePending()?.let { records.add(it.message); multiStatus = it.message }
            captureStatus = CapturePreview.status
            preview = CapturePreview.bitmap
            a11y = isAccessibilityServiceEnabled(context)
            if (auto.running && !auto.paused) {
                CapturePreview.snapshot()?.let { frame ->
                    withContext(Dispatchers.Default) { auto.observe(frame) }; frame.recycle()
                    autoStatus = if (auto.running) "執行中" else "已停止"
                    autoDetection = auto.lastDetection
                }
            } else if (auto.running) autoStatus = "已暫停"
            if (ninja.running && !ninja.paused) {
                CapturePreview.snapshot()?.let { frame ->
                    withContext(Dispatchers.Default) { ninja.observe(frame) }; frame.recycle()
                    ninjaStatus = if (ninja.running) "執行中" else "已停止"
                    ninjaDetection = ninja.lastDetection
                }
            } else if (ninja.running) ninjaStatus = "已暫停"
            delay(900)
        }
    }

    val chrome = browserManager.browserInfo("Chrome")
    val edge = browserManager.browserInfo("Microsoft Edge")
    val activeLabel = when (foreground) { chrome.packageName -> "Chrome"; edge.packageName -> "Microsoft Edge"; else -> "無法確認" }

    BoxWithConstraints(Modifier.fillMaxSize()) {
        val wide = maxWidth >= 700.dp
        Row(Modifier.fillMaxSize()) {
            if (wide) {
                NavigationRail(containerColor = Color(0xFF172033)) {
                    AppPage.entries.forEach { item ->
                        NavigationRailItem(selected = page == item, onClick = { page = item }, icon = {}, label = { Text(item.label) }, alwaysShowLabel = true)
                    }
                }
            }
            Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Text("Shinchan Helper", style = MaterialTheme.typography.headlineMedium)
                if (!wide) Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                    AppPage.entries.forEach { item ->
                        if (page == item) Button(onClick = { page = item }) { Text(item.label) }
                        else OutlinedButton(onClick = { page = item }) { Text(item.label) }
                    }
                }
                when (page) {
                    AppPage.HOME -> HomePage(chrome.installed, edge.installed, loginA, loginB, captureStatus, a11y, autoStatus, ninjaStatus, multiStatus, activeLabel,
                        onSetup = { page = AppPage.SETUP }, onAutomation = { page = AppPage.AUTOMATION })
                    AppPage.SETUP -> SetupPage(setupStep, { setupStep = it }, chrome.installed, edge.installed, loginA, loginB, captureStatus, a11y,
                        onLaunch = { browser -> val result = browserManager.launch(browser); records.add(result.message); result.message },
                        onLogin = { account, confirmed ->
                            if (account == "A") { loginA = confirmed; prefs.edit().putBoolean("login_a_confirmed", confirmed).apply() }
                            else { loginB = confirmed; prefs.edit().putBoolean("login_b_confirmed", confirmed).apply() }
                            records.add("使用者${if (confirmed) "確認" else "取消確認"}帳號 $account 已登入")
                        },
                        onProjection = { projectionLauncher.launch(context.getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent()) },
                        onA11y = { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) },
                        onCheck = { records.add("環境檢查：Chrome=${chrome.installed}, Edge=${edge.installed}, 擷取=${CapturePreview.isActive}, 無障礙=$a11y") },
                        onComplete = { prefs.edit().putBoolean("setup_complete", true).apply(); page = AppPage.HOME })
                    AppPage.AUTOMATION -> AutomationPage(chrome.installed || edge.installed, CapturePreview.isActive, a11y, autoStatus, autoDetection,
                        canStart = !auto.running && !ninja.running, onStart = { val result = auto.start(); autoStatus = if (auto.running) "執行中" else result; records.add(result) },
                        onPause = { val result = if (auto.paused) auto.resume() else auto.pause(); autoStatus = if (auto.paused) "已暫停" else if (auto.running) "執行中" else result; records.add(result) },
                        onStop = { auto.stop(); autoStatus = "已停止" }, onNinja = { page = AppPage.NINJA })
                    AppPage.ACCOUNTS -> AccountsPage(chrome.installed, edge.installed, loginA, loginB, activeLabel, multiStatus,
                        launch = { browser -> val r = browserManager.launch(browser); records.add(r.message); r.message },
                        confirmLogin = { account, value ->
                            if (account == "A") { loginA = value; prefs.edit().putBoolean("login_a_confirmed", value).apply() }
                            else { loginB = value; prefs.edit().putBoolean("login_b_confirmed", value).apply() }
                            records.add("使用者${if (value) "確認" else "取消確認"}帳號 $account 登入狀態")
                        },
                        switch = {
                            val browser = multiManager.nextBrowser()
                            val r = browserManager.launch(browser); multiManager.onLaunchResult(browser, r)
                            multiStatus = multiManager.lastResult; records.add("帳號切換 $browser：${r.message}")
                        })
                    AppPage.NINJA -> NinjaPage(CapturePreview.isActive, a11y, foreground in listOf(chrome.packageName, edge.packageName), ninjaStatus, ninjaDetection,
                        canStart = !ninja.running && !auto.running,
                        onStart = { val result = ninja.start(); ninjaStatus = if (ninja.running) "執行中" else result; records.add(result) },
                        onPause = { val result = if (ninja.paused) ninja.resume() else ninja.pause(); ninjaStatus = if (ninja.paused) "已暫停" else if (ninja.running) "執行中" else result; records.add(result) },
                        onStop = { ninja.stop(); ninjaStatus = "已停止" })
                    AppPage.RECORDS -> RecordsPage(records.toList())
                    AppPage.SETTINGS -> SettingsPage(
                        onReconfigure = { setupStep = 0; page = AppPage.SETUP },
                        onA11y = { context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) },
                        onProjection = { projectionLauncher.launch(context.getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent()) },
                        onStopCapture = { captureManager.stop(); records.add("已停止畫面擷取") },
                        captureStatus = captureStatus, preview = preview, foreground = foreground ?: "未知", a11y = a11y,
                        gestureResult = gestureResult, onGesture = {
                            val service = GestureService.instance
                            if (service == null) gestureResult = "失敗：服務未連線"
                            else service.performSingleTestGesture { ok -> gestureResult = if (ok) "成功：僅在 App 測試區完成手勢" else "失敗：系統未接受或測試區不可見"; records.add(gestureResult) }
                        },
                        onBounds = {
                            val bmp = CapturePreview.snapshot()
                            if (bmp == null) boundsResult = "沒有授權中的即時畫面"
                            else scope.launch {
                                boundsResult = "分析中"
                                val result = withContext(Dispatchers.Default) { columnDetector.findCandidate(bmp) }
                                bmp.recycle(); boundsResult = if (result.found) "候選邊界 ${result.left}–${result.right}，不是遊戲辨識" else result.reason
                            }
                        }, boundsResult = boundsResult, records = records.toList())
                }
            }
        }
    }
}

@Composable private fun HomePage(chrome: Boolean, edge: Boolean, loginA: Boolean, loginB: Boolean, capture: String, a11y: Boolean, auto: String, ninja: String, multi: String, foreground: String, onSetup: () -> Unit, onAutomation: () -> Unit) {
    PageTitle("控制總覽", "快速確認設定和目前可用功能")
    InfoCard("初始設定", if (chrome && edge && capture == "擷取中" && a11y) "權限與瀏覽器已就緒；登入狀態由你自行確認" else "尚有項目需要確認")
    InfoCard("帳號 A · Chrome", if (!chrome) "未安裝" else if (loginA) "你已確認登入 · App 無法讀取登入資料" else "請確認遊戲登入狀態")
    InfoCard("帳號 B · Microsoft Edge", if (!edge) "未安裝" else if (loginB) "你已確認登入 · App 無法讀取登入資料" else "請確認遊戲登入狀態")
    InfoCard("目前前景瀏覽器", foreground)
    InfoCard("畫面擷取 / 操作權限", "$capture / ${if (a11y) "已啟用" else "未啟用"}")
    InfoCard("自動化引擎", "Auto 領取：$auto；Ninja：$ninja；完整 Auto／Multi 任務：開發中")
    Button(onClick = onSetup, modifier = Modifier.fillMaxWidth()) { Text("開始／重新設定") }
    OutlinedButton(onClick = onAutomation, modifier = Modifier.fillMaxWidth()) { Text("前往自動化") }
}

@Composable private fun SetupPage(step: Int, setStep: (Int) -> Unit, chrome: Boolean, edge: Boolean, loginA: Boolean, loginB: Boolean,
    capture: String, a11y: Boolean, onLaunch: (String) -> Unit, onLogin: (String, Boolean) -> Unit, onProjection: () -> Unit,
    onA11y: () -> Unit, onCheck: () -> Unit, onComplete: () -> Unit) {
    PageTitle("初次設定", "依序完成；登入狀態只依你的確認記錄，不讀取瀏覽器私人資料")
    val labels = listOf("選擇瀏覽器", "登入遊戲", "開啟必要權限", "檢查環境", "完成設定")
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { labels.forEachIndexed { index, label -> if (index == step) Button(onClick = {}, enabled = false) { Text("${index + 1}. $label") } else OutlinedButton(onClick = { setStep(index) }) { Text("${index + 1}. $label") } } }
    when (step) {
        0 -> { InfoCard("帳號 A · Chrome", if (chrome) "已安裝" else "未安裝，請先從 Play 商店安裝 Chrome"); InfoCard("帳號 B · Edge", if (edge) "已安裝" else "未安裝，請先從 Play 商店安裝 Microsoft Edge"); OutlinedButton(onClick = { onLaunch("Chrome") }, enabled = chrome) { Text("開啟 Chrome") }; OutlinedButton(onClick = { onLaunch("Microsoft Edge") }, enabled = edge) { Text("開啟 Edge") } }
        1 -> { InfoCard("帳號 A", "在 Chrome 手動登入；完成後由你確認"); OutlinedButton(onClick = { onLaunch("Chrome") }, enabled = chrome) { Text("開啟 Chrome 登入") }; Button(onClick = { onLogin("A", !loginA) }) { Text(if (loginA) "取消已登入確認 A" else "我已完成帳號 A 登入") }; InfoCard("帳號 B", "在 Edge 手動登入；完成後由你確認"); OutlinedButton(onClick = { onLaunch("Microsoft Edge") }, enabled = edge) { Text("開啟 Edge 登入") }; Button(onClick = { onLogin("B", !loginB) }) { Text(if (loginB) "取消已登入確認 B" else "我已完成帳號 B 登入") } }
        2 -> { InfoCard("畫面擷取", "只用於即時辨識，不寫入截圖檔；每次由 Android 顯示同意畫面"); Button(onClick = onProjection) { Text("授權畫面擷取") }; InfoCard("操作權限", "無障礙服務只在你啟動已完成的自動化流程後派送白名單手勢"); OutlinedButton(onClick = onA11y) { Text("前往無障礙設定") }; InfoCard("目前狀態", "擷取：$capture；無障礙：${if (a11y) "已啟用" else "未啟用"}") }
        3 -> { InfoCard("環境檢查", "Chrome：${if (chrome) "可用" else "未安裝"}\nEdge：${if (edge) "可用" else "未安裝"}\n畫面擷取：$capture\n無障礙服務：${if (a11y) "已啟用" else "未啟用"}\n自動化核心：部分移植；完整 Auto/Multi 開發中"); OutlinedButton(onClick = onCheck) { Text("重新檢查環境") } }
        else -> { InfoCard("設定摘要", "Chrome：${if (chrome) "已安裝" else "未安裝"}；Edge：${if (edge) "已安裝" else "未安裝"}\n帳號 A：${if (loginA) "由你確認已登入" else "尚未確認"}\n帳號 B：${if (loginB) "由你確認已登入" else "尚未確認"}\nAuto／Ninja 仍屬未實機驗證 Alpha"); Button(onClick = onComplete) { Text("完成並前往總覽") } }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) { OutlinedButton(onClick = { setStep((step - 1).coerceAtLeast(0)) }, enabled = step > 0) { Text("上一步") }; Button(onClick = { setStep((step + 1).coerceAtMost(4)) }, enabled = step < 4) { Text("下一步") } }
}

@Composable private fun AutomationPage(browser: Boolean, capture: Boolean, a11y: Boolean, status: String, detection: String, canStart: Boolean, onStart: () -> Unit, onPause: () -> Unit, onStop: () -> Unit, onNinja: () -> Unit) {
    PageTitle("Auto 自動化", "目前只有單次獎勵領取子流程；其他原版場景仍在開發")
    InfoCard("可用功能", "單次藍色獎勵領取辨識。GO/AUTO、盲盒、搗蛋黃圈、骰子、完整付款防護：開發中且不可執行。")
    InfoCard("開始條件", "瀏覽器：${if (browser) "可用" else "不可用"}；擷取：${if (capture) "已授權" else "未授權"}；無障礙：${if (a11y) "已啟用" else "未啟用"}")
    InfoCard("目前狀態", "$status\n辨識：$detection")
    Button(onClick = onStart, enabled = canStart && browser && capture && a11y) { Text("開始單次領取辨識") }
    OutlinedButton(onClick = onPause, enabled = status == "執行中" || status == "已暫停") { Text(if (status == "已暫停") "繼續" else "暫停") }
    Button(onClick = onStop, enabled = status == "執行中" || status == "已暫停") { Text("停止") }
    OutlinedButton(onClick = onNinja) { Text("開啟 Ninja 專頁") }
    InfoCard("安全說明", "這個 Alpha 未在 Xiaomi Pad 5 校準，請勿當成可靠遊戲版。未知畫面或服務中斷即停止；按鈕只在你明確開始後才可能觸控。")
}

@Composable private fun AccountsPage(chrome: Boolean, edge: Boolean, loginA: Boolean, loginB: Boolean, foreground: String, result: String,
    launch: (String) -> Unit, confirmLogin: (String, Boolean) -> Unit, switch: () -> Unit) {
    PageTitle("雙帳號", "Android 以前景輪流切換；不讀取帳密，也不會確認遊戲登入")
    AccountCard("帳號 A", "Chrome", chrome, loginA, foreground == "Chrome", { launch("Chrome") }, { confirmLogin("A", !loginA) })
    AccountCard("帳號 B", "Microsoft Edge", edge, loginB, foreground == "Microsoft Edge", { launch("Microsoft Edge") }, { confirmLogin("B", !loginB) })
    Button(onClick = switch, enabled = chrome || edge) { Text("切換至下一個瀏覽器") }
    InfoCard("切換結果", result)
    InfoCard("自動輪替", "輪替排程與帳號獨立遊戲任務仍在開發，尚未移植，不提供虛假的開始／暫停按鈕。切換後需重新確認遊戲畫面。")
}

@Composable private fun AccountCard(title: String, browser: String, installed: Boolean, login: Boolean, active: Boolean, launch: () -> Unit, confirm: () -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = Color(0xFF1F2937)), modifier = Modifier.fillMaxWidth()) { Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) { Text("$title · $browser", style = MaterialTheme.typography.titleLarge); Text("瀏覽器：${if (installed) "已安裝" else "未安裝"} · 前景：${if (active) "目前使用中" else "未使用"}"); Text(if (login) "登入狀態：你已確認（App 無法讀取）" else "登入狀態：請自行確認"); OutlinedButton(onClick = { launch() }, enabled = installed) { Text("切換至此帳號／開啟瀏覽器") }; Button(onClick = confirm, enabled = installed) { Text(if (login) "取消登入確認" else "我已登入此帳號") } } }
}

@Composable private fun NinjaPage(capture: Boolean, a11y: Boolean, browser: Boolean, status: String, detection: String, canStart: Boolean, onStart: () -> Unit, onPause: () -> Unit, onStop: () -> Unit) {
    PageTitle("Ninja", "部分移植 · 開始／領取白名單流程尚未實機驗證")
    InfoCard("移植狀態", "已實作參考畫面比對、雙幀確認、狀態鎖存及開始重試。實際畫面辨識準確度和手勢結果尚未驗證。")
    InfoCard("目前階段", "$status\n辨識結果：$detection")
    InfoCard("啟動條件", "Chrome／Edge 前景：${if (browser) "符合" else "不符合"}；擷取：${if (capture) "有效" else "未授權"}；操作權限：${if (a11y) "有效" else "未啟用"}")
    Button(onClick = onStart, enabled = canStart && browser && capture && a11y) { Text("開始 Ninja") }
    OutlinedButton(onClick = onPause, enabled = status.startsWith("執行中") || status == "已暫停") { Text(if (status == "已暫停") "繼續" else "暫停") }
    Button(onClick = onStop, enabled = status.startsWith("執行中") || status == "已暫停") { Text("停止") }
}

@Composable private fun RecordsPage(records: List<String>) {
    PageTitle("操作紀錄", "只保留目前 App 執行期間的摘要，不含截圖、密碼或 Cookie")
    if (records.isEmpty()) InfoCard("尚無紀錄", "完成切換或操作後，結果會顯示於此。")
    records.takeLast(50).reversed().forEach { InfoCard("執行紀錄", it) }
}

@Composable private fun SettingsPage(onReconfigure: () -> Unit, onA11y: () -> Unit, onProjection: () -> Unit, onStopCapture: () -> Unit,
    captureStatus: String, preview: android.graphics.Bitmap?, foreground: String, a11y: Boolean, gestureResult: String, onGesture: () -> Unit,
    onBounds: () -> Unit, boundsResult: String, records: List<String>) {
    PageTitle("設定與進階診斷", "一般操作不需要理解以下技術項目")
    OutlinedButton(onClick = onReconfigure) { Text("重新開啟設定精靈") }
    InfoCard("權限", "畫面擷取：$captureStatus\n無障礙服務：${if (a11y) "已啟用" else "未啟用"}")
    OutlinedButton(onClick = onProjection) { Text("授權畫面擷取") }
    OutlinedButton(onClick = onStopCapture) { Text("停止畫面擷取") }
    OutlinedButton(onClick = onA11y) { Text("前往無障礙設定") }
    preview?.takeUnless { it.isRecycled }?.let { Image(it.asImageBitmap(), "診斷用即時預覽", Modifier.fillMaxWidth().height(230.dp)) }
    InfoCard("工程資訊", "裝置：${Build.MANUFACTURER} ${Build.MODEL} · Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})\n目前前景套件：$foreground\nPackage ID、邊界觀察及手勢測試僅限此進階區。")
    OutlinedButton(onClick = onBounds, enabled = preview != null) { Text("診斷：分析候選畫面邊界") }
    Text(boundsResult)
    InfoCard("單次 App 測試手勢", "只對本 App 可見測試區執行，不是遊戲測試。結果：$gestureResult")
    OutlinedButton(onClick = onGesture, enabled = a11y) { Text("執行一次 App 測試手勢") }
    Text("詳細技術紀錄（本次記憶體，最多 50 筆）")
    records.takeLast(50).reversed().forEach { Text("• $it") }
}

@Composable private fun PageTitle(title: String, detail: String) { Text(title, style = MaterialTheme.typography.headlineSmall); Text(detail, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant) }
@Composable private fun InfoCard(title: String, detail: String) { Card(colors = CardDefaults.cardColors(containerColor = Color(0xFF1F2937)), modifier = Modifier.fillMaxWidth()) { Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) { Text(title, style = MaterialTheme.typography.titleMedium); Text(detail, style = MaterialTheme.typography.bodyLarge) } } }

private fun isAccessibilityServiceEnabled(context: Context): Boolean {
    val manager = context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager
    return manager.getEnabledAccessibilityServiceList(AccessibilityServiceInfo.FEEDBACK_ALL_MASK)
        .any { it.resolveInfo.serviceInfo.packageName == context.packageName && it.resolveInfo.serviceInfo.name.endsWith("GestureService") }
}
