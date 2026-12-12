package com.amber.shinchanhelper.capture

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.util.DisplayMetrics
import android.view.WindowManager

class CaptureForegroundService : Service() {
    private var projection: MediaProjection? = null
    private var display: VirtualDisplay? = null
    private var reader: ImageReader? = null
    private var projectionCallback: MediaProjection.Callback? = null
    private var displayListener: DisplayManager.DisplayListener? = null
    private var captureThread: HandlerThread? = null
    private var captureHandler: Handler? = null
    private var lastFrameAtMs = 0L
    private var densityDpi = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopCapture("使用者停止擷取"); return START_NOT_STICKY }
        createNotificationChannel()
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
        } else {
            startForeground(NOTIFICATION_ID, notification())
        }
        return runCatching { beginCapture(intent ?: error("缺少使用者授權資料")); START_NOT_STICKY }
            .onFailure { stopCapture("擷取失敗：${it.message ?: it.javaClass.simpleName}") }
            .getOrDefault(START_NOT_STICKY)
    }

    private fun beginCapture(intent: Intent) {
        check(projection == null) { "目前已有擷取 session" }
        val resultCode = intent.getIntExtra(EXTRA_RESULT_CODE, 0)
        val data = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(EXTRA_RESULT_DATA, Intent::class.java)
            else legacyResultData(intent)
        val mediaProjection = getSystemService(MediaProjectionManager::class.java).getMediaProjection(resultCode, data ?: error("授權資料無效"))
            ?: error("系統未提供 MediaProjection")
        projection = mediaProjection
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        (getSystemService(WINDOW_SERVICE) as WindowManager).defaultDisplay.getRealMetrics(metrics)
        val width = metrics.widthPixels
        val height = metrics.heightPixels
        densityDpi = metrics.densityDpi
        val imageReader = createReader(width, height)
        reader = imageReader
        CapturePreview.resolution = "$width × $height"
        CapturePreview.status = "擷取中（僅即時預覽，不寫入檔案）"
        val callback = object : MediaProjection.Callback() { override fun onStop() { stopCapture("系統撤銷授權或擷取中斷") } }
        projectionCallback = callback
        mediaProjection.registerCallback(callback, Handler(Looper.getMainLooper()))
        val thread = HandlerThread("ShinchanCapture").apply { start() }
        val bgHandler = Handler(thread.looper)
        captureThread = thread
        captureHandler = bgHandler
        imageReader.setOnImageAvailableListener(::onImageAvailable, bgHandler)
        display = mediaProjection.createVirtualDisplay("ShinchanHelperPreview", width, height, metrics.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, imageReader.surface, null, null)
        val manager = getSystemService(DisplayManager::class.java)
        val listener = object : DisplayManager.DisplayListener {
            override fun onDisplayAdded(displayId: Int) = Unit
            override fun onDisplayRemoved(displayId: Int) = Unit
            override fun onDisplayChanged(displayId: Int) {
                if (displayId == android.view.Display.DEFAULT_DISPLAY) resizeIfNeeded()
            }
        }
        displayListener = listener
        manager.registerDisplayListener(listener, Handler(Looper.getMainLooper()))
    }

    private fun createReader(width: Int, height: Int) = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2)

    private fun onImageAvailable(source: ImageReader) {
        val image = source.acquireLatestImage() ?: return
        try {
            val now = android.os.SystemClock.elapsedRealtime()
            if (now - lastFrameAtMs < 450L) return
            lastFrameAtMs = now
            val plane = image.planes[0]
            val width = image.width
            val height = image.height
            val rowPadding = plane.rowStride - plane.pixelStride * width
            val bitmap = if (rowPadding == 0) {
                Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888).also {
                    it.copyPixelsFromBuffer(plane.buffer)
                }
            } else {
                val padded = Bitmap.createBitmap(width + rowPadding / plane.pixelStride, height, Bitmap.Config.ARGB_8888)
                padded.copyPixelsFromBuffer(plane.buffer)
                Bitmap.createBitmap(padded, 0, 0, width, height).also { padded.recycle() }
            }
            CapturePreview.update(bitmap)
        } finally { image.close() }
    }

    private fun resizeIfNeeded() {
        val virtual = display ?: return
        if (projection == null) return
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        (getSystemService(WINDOW_SERVICE) as WindowManager).defaultDisplay.getRealMetrics(metrics)
        val currentReader = reader ?: return
        if (currentReader.width == metrics.widthPixels && currentReader.height == metrics.heightPixels && densityDpi == metrics.densityDpi) return
        runCatching {
            val replacement = createReader(metrics.widthPixels, metrics.heightPixels)
            replacement.setOnImageAvailableListener(::onImageAvailable, captureHandler ?: Handler(Looper.getMainLooper()))
            virtual.resize(metrics.widthPixels, metrics.heightPixels, metrics.densityDpi)
            virtual.setSurface(replacement.surface)
            currentReader.setOnImageAvailableListener(null, null)
            reader = replacement
            currentReader.close()
            densityDpi = metrics.densityDpi
            CapturePreview.resolution = "${metrics.widthPixels} × ${metrics.heightPixels}"
            CapturePreview.status = "擷取中（方向／解析度已更新；僅即時預覽，不寫入檔案）"
            CapturePreview.onChanged?.invoke()
        }.onFailure { CapturePreview.status = "螢幕尺寸更新失敗：${it.message ?: it.javaClass.simpleName}"; CapturePreview.onChanged?.invoke() }
    }

    private fun stopCapture(reason: String) {
        display?.release(); display = null
        reader?.setOnImageAvailableListener(null, null)
        reader?.close(); reader = null
        captureThread?.quitSafely(); captureThread = null; captureHandler = null
        val current = projection
        projection = null
        projectionCallback?.let { current?.unregisterCallback(it) }
        projectionCallback = null
        displayListener?.let { getSystemService(DisplayManager::class.java).unregisterDisplayListener(it) }
        displayListener = null
        if (current != null) current.stop()
        CapturePreview.clear(reason)
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            val channel = NotificationChannel(CHANNEL_ID, "畫面測試擷取", NotificationManager.IMPORTANCE_LOW)
            getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
        }
    }

    @Suppress("DEPRECATION")
    private fun legacyResultData(intent: Intent): Intent? = intent.getParcelableExtra(EXTRA_RESULT_DATA)

    private fun notification(): Notification = if (Build.VERSION.SDK_INT >= 26) {
        Notification.Builder(this, CHANNEL_ID).setContentTitle("Shinchan Helper 畫面測試")
            .setContentText("即時預覽中；停止擷取可結束 session").setSmallIcon(android.R.drawable.ic_menu_view).build()
    } else {
        @Suppress("DEPRECATION")
        Notification.Builder(this).setContentTitle("Shinchan Helper 畫面測試")
            .setContentText("即時預覽中").setSmallIcon(android.R.drawable.ic_menu_view).build()
    }

    override fun onDestroy() { stopCapture("服務已結束"); super.onDestroy() }

    companion object {
        const val EXTRA_RESULT_CODE = "result_code"
        const val EXTRA_RESULT_DATA = "result_data"
        const val ACTION_STOP = "com.amber.shinchanhelper.STOP_CAPTURE"
        private const val CHANNEL_ID = "capture_test"
        private const val NOTIFICATION_ID = 41
    }
}

data class FrameSnapshot(
    val bitmap: Bitmap,
    val sequence: Long,
    val capturedAtMs: Long,
)

object CapturePreview {
    @Volatile var bitmap: Bitmap? = null
        private set
    @Volatile var resolution: String = "尚未授權"
    @Volatile var status: String = "尚未授權"
    @Volatile var onChanged: (() -> Unit)? = null
    @Volatile var isActive: Boolean = false
        private set
    @Volatile var frameSequence: Long = 0L
        private set
    @Volatile var lastFrameAtMs: Long = 0L
        private set

    fun update(next: Bitmap) {
        synchronized(this) {
            val old = bitmap
            bitmap = next
            isActive = true
            frameSequence += 1L
            lastFrameAtMs = android.os.SystemClock.elapsedRealtime()
            old?.recycle()
        }
        onChanged?.invoke()
    }

    fun clear(reason: String) {
        synchronized(this) {
            isActive = false
            bitmap?.recycle(); bitmap = null
            lastFrameAtMs = 0L
            status = reason
            resolution = reason
        }
        onChanged?.invoke()
    }

    @Synchronized fun snapshot(): Bitmap? = runCatching { bitmap?.takeUnless { it.isRecycled }?.copy(Bitmap.Config.ARGB_8888, false) }.getOrNull()

    @Synchronized fun snapshotStamped(maxAgeMs: Long = 1500L): FrameSnapshot? {
        val current = bitmap?.takeUnless { it.isRecycled } ?: return null
        val age = android.os.SystemClock.elapsedRealtime() - lastFrameAtMs
        if (lastFrameAtMs <= 0L || age < 0L || age > maxAgeMs) return null
        val copy = runCatching { current.copy(Bitmap.Config.ARGB_8888, false) }.getOrNull() ?: return null
        return FrameSnapshot(copy, frameSequence, lastFrameAtMs)
    }
}
