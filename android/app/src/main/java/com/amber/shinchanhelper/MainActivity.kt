package com.amber.shinchanhelper

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.amber.shinchanhelper.accessibility.GestureService
import com.amber.shinchanhelper.capture.CapturePreview
import com.amber.shinchanhelper.capture.ScreenCaptureManager
import com.amber.shinchanhelper.hub.AutomationHub
import com.amber.shinchanhelper.hub.DashboardState
import com.amber.shinchanhelper.hub.RunState
import com.amber.shinchanhelper.overlay.FloatingDashboardService
import com.amber.shinchanhelper.vision.GameColumnDetector
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private enum class ConsoleTab(val label: String) {
    CONSOLE("控制台"),
    ACCOUNTS("雙帳號"),
    ADVANCED("進階"),
}

private val BgDark = Color(0xFF0F172A)
private val CardDark = Color(0xFF1E293B)
private val CardSubtle = Color(0xFF162033)
private val BorderSubtle = Color(0xFF334155)
private val TextPrimary = Color(0xFFF8FAFC)
private val TextSecondary = Color(0xFF94A3B8)
private val GreenOk = Color(0xFF22C55E)
private val AmberWarn = Color(0xFFF59E0B)
private val RedStop = Color(0xFFEF4444)
private val BlueAccent = Color(0xFF3B82F6)
private val PurpleAccent = Color(0xFF8B5CF6)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        AutomationHub.ensureInit(this)
        setContent {
            MaterialTheme(
                colorScheme = darkColorScheme(
                    primary = BlueAccent,
                    onPrimary = Color.White,
                    background = BgDark,
                    onBackground = TextPrimary,
                    surface = CardDark,
                    onSurface = TextPrimary,
                    surfaceVariant = CardSubtle,
                    onSurfaceVariant = TextSecondary,
                    secondary = GreenOk,
                    error = RedStop,
                )
            ) {
                Surface(modifier = Modifier.fillMaxSize(), color = BgDark) {
                    ShinchanConsoleApp()
                }
            }
        }
    }

    override fun onResume() {
        super.onResume()
        AutomationHub.refreshEnvironment()
    }
}

@Composable
private fun ShinchanConsoleApp() {
    val context = LocalContext.current
    val captureManager = remember { ScreenCaptureManager(context) }
    val columnDetector = remember { GameColumnDetector() }
    val prefs = remember { context.getSharedPreferences("user_setup", Context.MODE_PRIVATE) }
    val scope = rememberCoroutineScope()

    val state by AutomationHub.state.collectAsState()
    var tab by remember { mutableStateOf(ConsoleTab.CONSOLE) }
    var preview by remember { mutableStateOf(CapturePreview.bitmap) }
    var loginA by remember { mutableStateOf(prefs.getBoolean("login_a_confirmed", false)) }
    var loginB by remember { mutableStateOf(prefs.getBoolean("login_b_confirmed", false)) }
    var gestureResult by remember { mutableStateOf("尚未執行") }
    var boundsResult by remember { mutableStateOf("尚未分析") }
    var nowMs by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }

    val projectionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK && result.data != null) {
            runCatching { captureManager.start(result.resultCode, result.data!!) }
                .onSuccess { AutomationHub.addRecord("已授權畫面擷取") }
                .onFailure { AutomationHub.addRecord("畫面擷取啟動失敗：${it.message ?: "未知原因"}") }
        } else {
            CapturePreview.clear("尚未授權")
            AutomationHub.addRecord("未取得畫面擷取授權")
        }
        AutomationHub.refreshEnvironment()
    }

    DisposableEffect(Unit) {
        AutomationHub.attachConsumer(context)
        CapturePreview.onChanged = {
            preview = CapturePreview.bitmap
            AutomationHub.refreshEnvironment()
        }
        onDispose {
            CapturePreview.onChanged = null
            AutomationHub.detachConsumer()
        }
    }

    LaunchedEffect(state.runState) {
        while (state.runState == RunState.RUNNING) {
            nowMs = SystemClock.elapsedRealtime()
            delay(1000)
        }
    }

    val requestCapture: () -> Unit = {
        projectionLauncher.launch(context.getSystemService(MediaProjectionManager::class.java).createScreenCaptureIntent())
    }
    val openA11ySettings: () -> Unit = {
        context.startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
    }
    val toggleOverlay: () -> Unit = {
        if (!Settings.canDrawOverlays(context)) {
            val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}"))
            context.startActivity(intent)
            AutomationHub.addRecord("請先允許「顯示在其他應用程式上層」")
        } else if (state.overlayVisible) {
            FloatingDashboardService.hide(context)
        } else {
            FloatingDashboardService.show(context)
        }
    }
    val launchWithOverlay: (String) -> Unit = { browserName ->
        if (Settings.canDrawOverlays(context)) {
            if (!state.overlayVisible) FloatingDashboardService.show(context)
            AutomationHub.launchBrowser(browserName)
        } else {
            val intent = Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}"))
            context.startActivity(intent)
            AutomationHub.addRecord("請先允許懸浮視窗權限，再點一次啟動懸浮儀表板")
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // --- Compact Header Bar ---
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Shinchan Helper", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold, color = TextPrimary)
                StatusPill(state.runState)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.horizontalScroll(rememberScrollState())) {
                ConsoleTab.entries.forEach { item ->
                    val selected = tab == item
                    Surface(
                        shape = RoundedCornerShape(20.dp),
                        color = if (selected) BlueAccent else CardDark,
                        border = BorderStroke(1.dp, if (selected) BlueAccent else BorderSubtle),
                        modifier = Modifier.clickable { tab = item },
                    ) {
                        Text(
                            text = item.label,
                            color = if (selected) Color.White else TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 7.dp),
                        )
                    }
                }
            }
        }

        when (tab) {
            ConsoleTab.CONSOLE -> MainConsolePage(
                state = state,
                nowMs = nowMs,
                onRequestCapture = requestCapture,
                onStopCapture = { captureManager.stop(); AutomationHub.addRecord("已停止畫面擷取"); AutomationHub.refreshEnvironment() },
                onOpenA11y = openA11ySettings,
                onToggleOverlay = toggleOverlay,
                onLaunchWithOverlay = launchWithOverlay,
                onStartAuto = { AutomationHub.startAuto() },
                onStartNinja = { AutomationHub.startNinja() },
                onTogglePause = { AutomationHub.togglePause() },
                onStop = { AutomationHub.stopAll("使用者於控制台停止") },
            )
            ConsoleTab.ACCOUNTS -> AccountsConsolePage(
                state = state,
                loginA = loginA,
                loginB = loginB,
                onLaunch = { AutomationHub.launchBrowser(it) },
                onConfirmLogin = { account, confirmed ->
                    if (account == "A") {
                        loginA = confirmed; prefs.edit().putBoolean("login_a_confirmed", confirmed).apply()
                    } else {
                        loginB = confirmed; prefs.edit().putBoolean("login_b_confirmed", confirmed).apply()
                    }
                    AutomationHub.addRecord("使用者${if (confirmed) "確認" else "取消"}帳號 $account 登入狀態")
                },
                onSwitch = { AutomationHub.switchNextBrowser() },
            )
            ConsoleTab.ADVANCED -> AdvancedPage(
                state = state,
                preview = preview,
                gestureResult = gestureResult,
                boundsResult = boundsResult,
                onRequestCapture = requestCapture,
                onStopCapture = { captureManager.stop(); AutomationHub.addRecord("已停止畫面擷取"); AutomationHub.refreshEnvironment() },
                onOpenA11y = openA11ySettings,
                onGesture = {
                    val service = GestureService.instance
                    if (service == null) gestureResult = "失敗：無障礙服務未連線"
                    else service.performSingleTestGesture { ok ->
                        gestureResult = if (ok) "成功：已在 App 測試區完成手勢" else "失敗：系統未接受或測試區不可見"
                        AutomationHub.addRecord(gestureResult)
                    }
                },
                onBounds = {
                    val bmp = CapturePreview.snapshot()
                    if (bmp == null) boundsResult = "沒有授權中的即時畫面"
                    else scope.launch {
                        boundsResult = "分析中…"
                        val result = withContext(Dispatchers.Default) { columnDetector.findCandidate(bmp) }
                        bmp.recycle()
                        boundsResult = if (result.found) "候選邊界 ${result.left}–${result.right}（僅診斷）" else result.reason
                    }
                },
            )
        }
    }
}

@Composable
private fun MainConsolePage(
    state: DashboardState,
    nowMs: Long,
    onRequestCapture: () -> Unit,
    onStopCapture: () -> Unit,
    onOpenA11y: () -> Unit,
    onToggleOverlay: () -> Unit,
    onLaunchWithOverlay: (String) -> Unit,
    onStartAuto: () -> Unit,
    onStartNinja: () -> Unit,
    onTogglePause: () -> Unit,
    onStop: () -> Unit,
) {
    // 1. Compact Permission Strip (3 one-tap cards)
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        PermissionChip(
            modifier = Modifier.weight(1f),
            title = "1. 畫面擷取",
            status = if (state.captureActive) "已授權" else "點此開啟",
            ok = state.captureActive,
            onClick = { if (state.captureActive) onStopCapture() else onRequestCapture() },
        )
        PermissionChip(
            modifier = Modifier.weight(1f),
            title = "2. 無障礙權限",
            status = if (state.a11yEnabled) "已啟用" else "點此開啟",
            ok = state.a11yEnabled,
            onClick = onOpenA11y,
        )
        PermissionChip(
            modifier = Modifier.weight(1f),
            title = "3. 懸浮儀表板",
            status = when {
                state.overlayVisible -> "顯示中（點此關閉）"
                state.overlayPermission -> "點此顯示"
                else -> "點此授權"
            },
            ok = state.overlayVisible,
            neutral = state.overlayPermission && !state.overlayVisible,
            onClick = onToggleOverlay,
        )
    }

    if (!state.a11yEnabled) {
        Surface(
            color = Color(0xFF2A1F0D),
            shape = RoundedCornerShape(10.dp),
            border = BorderStroke(1.dp, Color(0xFF78350F)),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(
                text = "小米平板提示：若無障礙選項反灰，請長按桌面 App 圖示 → 應用程式資訊 → 開啟「允許受限設定」，再回無障礙開啟。",
                color = Color(0xFFFDE68A),
                fontSize = 12.5.sp,
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
            )
        }
    }

    // 2. Live Mini Dashboard Card
    val isRunning = state.runState == RunState.RUNNING
    val isPaused = state.runState == RunState.PAUSED
    val isActive = isRunning || isPaused
    val elapsedText = if (state.startedAtMs > 0L) {
        val sec = ((nowMs - state.startedAtMs) / 1000L).coerceAtLeast(0L)
        String.format("%02d:%02d", sec / 60, sec % 60)
    } else "--:--"

    Card(
        colors = CardDefaults.cardColors(containerColor = CardDark),
        shape = RoundedCornerShape(16.dp),
        border = BorderStroke(1.dp, if (isRunning) GreenOk else if (isPaused) AmberWarn else BorderSubtle),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Box(
                        modifier = Modifier
                            .size(12.dp)
                            .clip(CircleShape)
                            .background(when (state.runState) { RunState.RUNNING -> GreenOk; RunState.PAUSED -> AmberWarn; RunState.IDLE -> TextSecondary })
                    )
                    Text(
                        text = "即時小儀表板 · ${state.mode.label}",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = TextPrimary,
                    )
                }
                Text(
                    text = if (isActive) "運作 $elapsedText · 掃描 #${state.scanCount}" else "待機中",
                    color = if (isRunning) GreenOk else TextSecondary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                )
            }

            // Live metrics row
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                MetricBox(modifier = Modifier.weight(1f), label = "目前前景", value = state.foregroundLabel)
                MetricBox(modifier = Modifier.weight(2f), label = "辨識狀態", value = if (isActive) state.detectionText else state.statusDetail)
            }

            // Primary recommended action: Floating Dashboard + Launch Browser
            Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = { onLaunchWithOverlay("Chrome") },
                    enabled = state.chromeInstalled,
                    colors = ButtonDefaults.buttonColors(containerColor = BlueAccent),
                    shape = RoundedCornerShape(10.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("開啟懸浮儀表板並切到 Chrome", fontWeight = FontWeight.SemiBold)
                }
                if (state.edgeInstalled) {
                    OutlinedButton(
                        onClick = { onLaunchWithOverlay("Microsoft Edge") },
                        shape = RoundedCornerShape(10.dp),
                    ) {
                        Text("切到 Edge")
                    }
                }
            }

            // Direct Split-Screen Controls
            val ready = state.captureActive && state.a11yEnabled && (state.chromeInstalled || state.edgeInstalled)
            if (!isActive) {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Button(
                        onClick = onStartAuto,
                        enabled = ready,
                        colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF2563EB)),
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("▶ 開始 Auto 自動玩")
                    }
                    Button(
                        onClick = onStartNinja,
                        enabled = ready,
                        colors = ButtonDefaults.buttonColors(containerColor = PurpleAccent),
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("▶ 開始 Ninja 活動")
                    }
                }
                Text(
                    text = if (ready) "支援直式單開／橫式分割雙開（Edge + Chrome 同時自動）：GO、GET!!／水果前進、水果箱子、搗蛋黃圈、盲盒、監獄骰子、煙火挑戰、紙飛機／相簿／禮包拒絕。"
                    else "請先完成上方「1. 畫面擷取」與「2. 無障礙權限」即可啟動。",
                    color = TextSecondary,
                    fontSize = 12.sp,
                )
            } else {
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Button(
                        onClick = onTogglePause,
                        colors = ButtonDefaults.buttonColors(containerColor = if (isPaused) GreenOk else AmberWarn),
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text(if (isPaused) "▶ 繼續運作" else "⏸ 暫停", fontWeight = FontWeight.Bold)
                    }
                    Button(
                        onClick = onStop,
                        colors = ButtonDefaults.buttonColors(containerColor = RedStop),
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier.weight(1f),
                    ) {
                        Text("⏹ 停止", fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }

    // 3. Compact Recent Activity (latest 5)
    Card(
        colors = CardDefaults.cardColors(containerColor = CardSubtle),
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(1.dp, BorderSubtle),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("最近動態", color = TextPrimary, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
            if (state.records.isEmpty()) {
                Text("尚無紀錄，完成授權或啟動後會顯示在此。", color = TextSecondary, fontSize = 12.5.sp)
            } else {
                state.records.takeLast(5).reversed().forEach { line ->
                    Text("• $line", color = TextSecondary, fontSize = 12.5.sp)
                }
            }
        }
    }
}

@Composable
private fun PermissionChip(
    modifier: Modifier = Modifier,
    title: String,
    status: String,
    ok: Boolean,
    neutral: Boolean = false,
    onClick: () -> Unit,
) {
    val dotColor = when {
        ok -> GreenOk
        neutral -> BlueAccent
        else -> AmberWarn
    }
    val borderColor = when {
        ok -> Color(0xFF166534)
        neutral -> BorderSubtle
        else -> Color(0xFF92400E)
    }
    Surface(
        color = CardDark,
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, borderColor),
        modifier = modifier.clickable(onClick = onClick),
    ) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(modifier = Modifier.size(8.dp).clip(CircleShape).background(dotColor))
                Text(title, color = TextPrimary, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            }
            Text(status, color = dotColor, fontSize = 12.sp, fontWeight = FontWeight.Medium)
        }
    }
}

@Composable
private fun StatusPill(runState: RunState) {
    val color = when (runState) {
        RunState.RUNNING -> GreenOk
        RunState.PAUSED -> AmberWarn
        RunState.IDLE -> TextSecondary
    }
    Surface(
        color = color.copy(alpha = 0.16f),
        shape = RoundedCornerShape(16.dp),
        border = BorderStroke(1.dp, color.copy(alpha = 0.5f)),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Box(modifier = Modifier.size(8.dp).clip(CircleShape).background(color))
            Text(runState.label, color = color, fontSize = 12.sp, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun MetricBox(modifier: Modifier = Modifier, label: String, value: String) {
    Surface(color = CardSubtle, shape = RoundedCornerShape(10.dp), modifier = modifier) {
        Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(label, color = TextSecondary, fontSize = 11.5.sp)
            Text(value, color = TextPrimary, fontSize = 13.sp, fontWeight = FontWeight.Medium, maxLines = 2)
        }
    }
}

@Composable
private fun AccountsConsolePage(
    state: DashboardState,
    loginA: Boolean,
    loginB: Boolean,
    onLaunch: (String) -> Unit,
    onConfirmLogin: (String, Boolean) -> Unit,
    onSwitch: () -> Unit,
) {
    Text("雙帳號手動切換（不讀取帳密與 Cookie）", color = TextSecondary, fontSize = 13.sp)
    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        AccountItemCard(
            modifier = Modifier.weight(1f),
            title = "帳號 A · Chrome",
            installed = state.chromeInstalled,
            loggedIn = loginA,
            active = state.foregroundLabel == "Chrome",
            onLaunch = { onLaunch("Chrome") },
            onToggleLogin = { onConfirmLogin("A", !loginA) },
        )
        AccountItemCard(
            modifier = Modifier.weight(1f),
            title = "帳號 B · Edge",
            installed = state.edgeInstalled,
            loggedIn = loginB,
            active = state.foregroundLabel == "Edge",
            onLaunch = { onLaunch("Microsoft Edge") },
            onToggleLogin = { onConfirmLogin("B", !loginB) },
        )
    }
    Button(
        onClick = onSwitch,
        enabled = state.chromeInstalled || state.edgeInstalled,
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(10.dp),
    ) {
        Text("切換至下一個瀏覽器")
    }
    Text("切換狀態：${state.multiStatus}", color = TextSecondary, fontSize = 12.5.sp)
}

@Composable
private fun AccountItemCard(
    modifier: Modifier = Modifier,
    title: String,
    installed: Boolean,
    loggedIn: Boolean,
    active: Boolean,
    onLaunch: () -> Unit,
    onToggleLogin: () -> Unit,
) {
    Card(
        colors = CardDefaults.cardColors(containerColor = CardDark),
        shape = RoundedCornerShape(14.dp),
        border = BorderStroke(1.dp, if (active) GreenOk else BorderSubtle),
        modifier = modifier,
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(title, color = TextPrimary, fontWeight = FontWeight.Bold, fontSize = 15.sp)
            Text(
                text = if (!installed) "未安裝" else if (loggedIn) "已確認登入" else "尚未確認登入",
                color = if (loggedIn) GreenOk else TextSecondary,
                fontSize = 12.5.sp,
            )
            OutlinedButton(onClick = onLaunch, enabled = installed, modifier = Modifier.fillMaxWidth()) {
                Text("開啟瀏覽器")
            }
            Button(onClick = onToggleLogin, enabled = installed, modifier = Modifier.fillMaxWidth()) {
                Text(if (loggedIn) "取消確認" else "標記已登入")
            }
        }
    }
}

@Composable
private fun AdvancedPage(
    state: DashboardState,
    preview: android.graphics.Bitmap?,
    gestureResult: String,
    boundsResult: String,
    onRequestCapture: () -> Unit,
    onStopCapture: () -> Unit,
    onOpenA11y: () -> Unit,
    onGesture: () -> Unit,
    onBounds: () -> Unit,
) {
    Card(colors = CardDefaults.cardColors(containerColor = CardDark), shape = RoundedCornerShape(14.dp), modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("進階診斷與測試", color = TextPrimary, fontWeight = FontWeight.Bold, fontSize = 16.sp)
            Text(
                "裝置：${Build.MANUFACTURER} ${Build.MODEL} · Android ${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})\n前景套件：${state.foregroundPackage ?: "未知"}\n擷取狀態：${state.captureStatus}",
                color = TextSecondary,
                fontSize = 12.5.sp,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = onRequestCapture) { Text("授權擷取") }
                OutlinedButton(onClick = onStopCapture) { Text("停止擷取") }
                OutlinedButton(onClick = onOpenA11y) { Text("無障礙設定") }
            }
            val ctx = LocalContext.current
            OutlinedButton(onClick = {
                val intent = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}"))
                ctx.startActivity(intent)
            }) {
                Text("防 MIUI 殺後台：前往應用程式資訊（設為無限制省電）")
            }
            preview?.takeUnless { it.isRecycled }?.let {
                Image(it.asImageBitmap(), "即時預覽", Modifier.fillMaxWidth().height(200.dp))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(onClick = onBounds, enabled = preview != null) { Text("分析候選邊界") }
                Text(boundsResult, color = TextSecondary, fontSize = 12.sp)
            }
            Surface(
                color = CardSubtle,
                shape = RoundedCornerShape(10.dp),
                border = BorderStroke(1.dp, BorderSubtle),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(GestureService.TEST_REGION_LABEL, color = TextPrimary, fontWeight = FontWeight.SemiBold)
                    Text("僅在 App 測試區執行單次測試滑動：$gestureResult", color = TextSecondary, fontSize = 12.sp)
                    OutlinedButton(onClick = onGesture, enabled = state.a11yEnabled) { Text("執行一次 App 測試手勢") }
                }
            }
        }
    }

    Card(colors = CardDefaults.cardColors(containerColor = CardSubtle), shape = RoundedCornerShape(14.dp), modifier = Modifier.fillMaxWidth()) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("完整操作紀錄（本次記憶體，最多 50 筆）", color = TextPrimary, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
            if (state.records.isEmpty()) {
                Text("尚無紀錄", color = TextSecondary, fontSize = 12.sp)
            } else {
                state.records.takeLast(50).reversed().forEach { line ->
                    Text("• $line", color = TextSecondary, fontSize = 12.sp)
                }
            }
        }
    }
}
