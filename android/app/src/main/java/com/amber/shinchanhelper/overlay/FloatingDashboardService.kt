package com.amber.shinchanhelper.overlay

import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.IBinder
import android.os.SystemClock
import android.provider.Settings
import android.text.TextUtils
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import com.amber.shinchanhelper.MainActivity
import com.amber.shinchanhelper.hub.AutomationHub
import com.amber.shinchanhelper.hub.DashboardState
import com.amber.shinchanhelper.hub.RunState
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import kotlin.math.abs

/**
 * Compact draggable floating mini dashboard so the user can always see live automation status
 * and start/pause/stop while playing in Chrome or Edge without leaving the game.
 */
class FloatingDashboardService : Service() {
    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var windowManager: WindowManager? = null
    private var rootView: LinearLayout? = null
    private var layoutParams: WindowManager.LayoutParams? = null
    private var collapsed = false
    private var keepScreenOnApplied = false

    // Expanded views
    private lateinit var expandedBox: LinearLayout
    private lateinit var collapsedPill: LinearLayout
    private lateinit var statusDot: View
    private lateinit var pillDot: View
    private lateinit var pillText: TextView
    private lateinit var titleText: TextView
    private lateinit var metricText: TextView
    private lateinit var infoText: TextView
    private lateinit var detectText: TextView
    private lateinit var idleButtonsRow: LinearLayout
    private lateinit var activeButtonsRow: LinearLayout
    private lateinit var pauseBtn: TextView

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_HIDE) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "請先允許「顯示在其他應用程式上層」權限", Toast.LENGTH_SHORT).show()
            stopSelf()
            return START_NOT_STICKY
        }
        if (rootView == null) {
            AutomationHub.attachConsumer(this)
            AutomationHub.setOverlayVisible(true)
            createOverlay()
            observeHub()
        }
        return START_NOT_STICKY
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun roundedBg(fillColor: Int, radiusDp: Int, strokeColor: Int = Color.TRANSPARENT, strokeDp: Int = 0): GradientDrawable =
        GradientDrawable().apply {
            setColor(fillColor)
            cornerRadius = dp(radiusDp).toFloat()
            if (strokeDp > 0) setStroke(dp(strokeDp), strokeColor)
        }

    private fun createOverlay() {
        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        windowManager = wm

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = dp(16)
            y = dp(48)
        }
        layoutParams = params

        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
        }

        // --- Collapsed Pill ---
        pillDot = View(this).apply {
            layoutParams = LinearLayout.LayoutParams(dp(10), dp(10)).apply { marginEnd = dp(6) }
            background = roundedBg(Color.parseColor("#94A3B8"), 5)
        }
        pillText = TextView(this).apply {
            text = "待機"
            setTextColor(Color.parseColor("#F8FAFC"))
            textSize = 12f
            setTypeface(null, Typeface.BOLD)
        }
        collapsedPill = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(12), dp(8), dp(14), dp(8))
            background = roundedBg(Color.parseColor("#E60F172A"), 20, Color.parseColor("#475569"), 1)
            visibility = View.GONE
            addView(pillDot)
            addView(pillText)
        }
        attachDragAndTap(collapsedPill) { setCollapsed(false) }

        // --- Expanded Mini Dashboard ---
        expandedBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            minimumWidth = dp(224)
            setPadding(dp(12), dp(10), dp(12), dp(10))
            background = roundedBg(Color.parseColor("#EB0F172A"), 14, Color.parseColor("#334155"), 1)
        }

        // Header row (draggable handle)
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        statusDot = View(this).apply {
            layoutParams = LinearLayout.LayoutParams(dp(10), dp(10)).apply { marginEnd = dp(6) }
            background = roundedBg(Color.parseColor("#94A3B8"), 5)
        }
        titleText = TextView(this).apply {
            text = "小新儀表板"
            setTextColor(Color.parseColor("#F8FAFC"))
            textSize = 13f
            setTypeface(null, Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        metricText = TextView(this).apply {
            text = "待機"
            setTextColor(Color.parseColor("#94A3B8"))
            textSize = 11f
            setPadding(0, 0, dp(6), 0)
        }
        val minBtn = makeIconBtn("−") { setCollapsed(true) }
        val closeBtn = makeIconBtn("×") { stopSelf() }
        header.addView(statusDot)
        header.addView(titleText)
        header.addView(metricText)
        header.addView(minBtn)
        header.addView(closeBtn)
        attachDragAndTap(header, onTap = null)

        // Info & detection lines
        infoText = TextView(this).apply {
            text = "前景：未偵測"
            setTextColor(Color.parseColor("#CBD5E1"))
            textSize = 11.5f
            setPadding(0, dp(6), 0, dp(2))
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
        }
        detectText = TextView(this).apply {
            text = "準備就緒"
            setTextColor(Color.parseColor("#94A3B8"))
            textSize = 11f
            setPadding(0, 0, 0, dp(8))
            maxLines = 3
            ellipsize = TextUtils.TruncateAt.END
        }

        // Idle buttons: Auto / Ninja / Home
        idleButtonsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        val autoBtn = makeActionBtn("▶ Auto", Color.parseColor("#2563EB")) {
            val msg = AutomationHub.startAuto()
            if (AutomationHub.state.value.runState != RunState.RUNNING) {
                Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
            }
        }
        val ninjaBtn = makeActionBtn("▶ Ninja", Color.parseColor("#7C3AED")) {
            val msg = AutomationHub.startNinja()
            if (AutomationHub.state.value.runState != RunState.RUNNING) {
                Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()
            }
        }
        val openAppBtn = makeActionBtn("主頁", Color.parseColor("#334155")) {
            val i = Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            startActivity(i)
        }
        idleButtonsRow.addView(autoBtn, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(5) })
        idleButtonsRow.addView(ninjaBtn, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(5) })
        idleButtonsRow.addView(openAppBtn, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT))

        // Active buttons: Pause / Stop
        activeButtonsRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            visibility = View.GONE
            layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        pauseBtn = makeActionBtn("⏸ 暫停", Color.parseColor("#D97706")) {
            AutomationHub.togglePause()
        }
        val stopBtn = makeActionBtn("⏹ 停止", Color.parseColor("#DC2626")) {
            AutomationHub.stopAll("使用者由懸浮儀表板停止")
        }
        activeButtonsRow.addView(pauseBtn, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = dp(6) })
        activeButtonsRow.addView(stopBtn, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))

        expandedBox.addView(header)
        expandedBox.addView(infoText)
        expandedBox.addView(detectText)
        expandedBox.addView(idleButtonsRow)
        expandedBox.addView(activeButtonsRow)

        container.addView(collapsedPill)
        container.addView(expandedBox)
        rootView = container
        wm.addView(container, params)
    }

    private fun makeIconBtn(label: String, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        setTextColor(Color.parseColor("#CBD5E1"))
        textSize = 14f
        gravity = Gravity.CENTER
        setPadding(dp(7), dp(2), dp(7), dp(2))
        background = roundedBg(Color.parseColor("#1E293B"), 6)
        layoutParams = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
            marginStart = dp(4)
        }
        setOnClickListener { onClick() }
    }

    private fun makeActionBtn(label: String, bgColor: Int, onClick: () -> Unit): TextView = TextView(this).apply {
        text = label
        setTextColor(Color.WHITE)
        textSize = 12f
        setTypeface(null, Typeface.BOLD)
        gravity = Gravity.CENTER
        setPadding(dp(8), dp(7), dp(8), dp(7))
        background = roundedBg(bgColor, 8)
        setOnClickListener { onClick() }
    }

    private fun setCollapsed(next: Boolean) {
        collapsed = next
        collapsedPill.visibility = if (next) View.VISIBLE else View.GONE
        expandedBox.visibility = if (next) View.GONE else View.VISIBLE
    }

    private fun attachDragAndTap(target: View, onTap: (() -> Unit)?) {
        var initialX = 0
        var initialY = 0
        var downRawX = 0f
        var downRawY = 0f
        var moved = false
        target.setOnTouchListener { _, event ->
            val lp = layoutParams ?: return@setOnTouchListener false
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    initialX = lp.x
                    initialY = lp.y
                    downRawX = event.rawX
                    downRawY = event.rawY
                    moved = false
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downRawX).toInt()
                    val dy = (event.rawY - downRawY).toInt()
                    if (abs(dx) > dp(4) || abs(dy) > dp(4)) moved = true
                    if (moved) {
                        // Gravity is TOP | END, so dragging right decreases x
                        lp.x = (initialX - dx).coerceAtLeast(0)
                        lp.y = (initialY + dy).coerceAtLeast(0)
                        rootView?.let { windowManager?.updateViewLayout(it, lp) }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) onTap?.invoke()
                    true
                }
                else -> false
            }
        }
    }

    private fun observeHub() {
        serviceScope.launch {
            AutomationHub.state.collectLatest { state -> render(state) }
        }
    }

    private fun render(state: DashboardState) {
        if (rootView == null) return
        val shouldKeepAwake = state.runState == RunState.RUNNING
        if (shouldKeepAwake != keepScreenOnApplied) {
            keepScreenOnApplied = shouldKeepAwake
            layoutParams?.let { lp ->
                if (shouldKeepAwake) lp.flags = lp.flags or WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
                else lp.flags = lp.flags and WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON.inv()
                rootView?.let { runCatching { windowManager?.updateViewLayout(it, lp) } }
            }
        }
        val dotColor = when (state.runState) {
            RunState.RUNNING -> Color.parseColor("#22C55E")
            RunState.PAUSED -> Color.parseColor("#F59E0B")
            RunState.IDLE -> Color.parseColor("#94A3B8")
        }
        statusDot.background = roundedBg(dotColor, 5)
        pillDot.background = roundedBg(dotColor, 5)

        val elapsed = if (state.startedAtMs > 0L) {
            val sec = ((SystemClock.elapsedRealtime() - state.startedAtMs) / 1000L).coerceAtLeast(0L)
            String.format("%02d:%02d", sec / 60, sec % 60)
        } else null

        metricText.text = when (state.runState) {
            RunState.RUNNING -> "${elapsed ?: "00:00"} · #${state.scanCount}"
            RunState.PAUSED -> "已暫停"
            RunState.IDLE -> "待機"
        }
        pillText.text = when (state.runState) {
            RunState.RUNNING -> "運作 #${state.scanCount}"
            RunState.PAUSED -> "暫停"
            RunState.IDLE -> "小新"
        }

        val readyHint = when {
            !state.captureActive -> "⚠ 未授權畫面擷取"
            !state.a11yEnabled -> "⚠ 未啟用無障礙"
            else -> "前景：${state.foregroundLabel} · ${state.mode.label}"
        }
        infoText.text = readyHint
        detectText.text = if (state.runState == RunState.IDLE) state.statusDetail else state.detectionText

        val active = state.runState != RunState.IDLE
        idleButtonsRow.visibility = if (active) View.GONE else View.VISIBLE
        activeButtonsRow.visibility = if (active) View.VISIBLE else View.GONE
        pauseBtn.text = if (state.runState == RunState.PAUSED) "▶ 繼續" else "⏸ 暫停"
        pauseBtn.background = roundedBg(
            if (state.runState == RunState.PAUSED) Color.parseColor("#16A34A") else Color.parseColor("#D97706"),
            8,
        )
    }

    override fun onDestroy() {
        serviceScope.cancel()
        rootView?.let { runCatching { windowManager?.removeView(it) } }
        rootView = null
        AutomationHub.setOverlayVisible(false)
        AutomationHub.detachConsumer()
        super.onDestroy()
    }

    companion object {
        const val ACTION_SHOW = "com.amber.shinchanhelper.OVERLAY_SHOW"
        const val ACTION_HIDE = "com.amber.shinchanhelper.OVERLAY_HIDE"

        fun show(context: Context) {
            context.startService(Intent(context, FloatingDashboardService::class.java).setAction(ACTION_SHOW))
        }

        fun hide(context: Context) {
            context.startService(Intent(context, FloatingDashboardService::class.java).setAction(ACTION_HIDE))
        }
    }
}
