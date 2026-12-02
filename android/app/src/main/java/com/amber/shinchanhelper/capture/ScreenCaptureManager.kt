package com.amber.shinchanhelper.capture

import android.content.Context
import android.content.Intent

class ScreenCaptureManager(private val context: Context) {
    fun start(resultCode: Int, data: Intent) {
        val intent = Intent(context, CaptureForegroundService::class.java)
            .putExtra(CaptureForegroundService.EXTRA_RESULT_CODE, resultCode)
            .putExtra(CaptureForegroundService.EXTRA_RESULT_DATA, data)
        context.startForegroundService(intent)
    }

    fun stop() {
        context.startService(Intent(context, CaptureForegroundService::class.java).setAction(CaptureForegroundService.ACTION_STOP))
    }
}
