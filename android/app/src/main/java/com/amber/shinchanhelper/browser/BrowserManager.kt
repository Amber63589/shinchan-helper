package com.amber.shinchanhelper.browser

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build

data class BrowserInfo(val label: String, val packageName: String, val installed: Boolean)

data class BrowserLaunchResult(val success: Boolean, val packageName: String, val message: String)

class BrowserManager(private val context: Context) {
    private val candidates = listOf(
        "Chrome" to listOf("com.android.chrome"),
        "Microsoft Edge" to listOf("com.microsoft.emmx"),
    )

    fun browserInfo(label: String): BrowserInfo {
        val packages = candidates.first { it.first == label }.second
        val installedPackage = packages.firstOrNull(::isInstalled)
        return BrowserInfo(label, installedPackage ?: packages.first(), installedPackage != null)
    }

    fun launch(label: String): BrowserLaunchResult {
        val info = browserInfo(label)
        if (!info.installed) return BrowserLaunchResult(false, info.packageName, "未安裝 $label")
        val intent = context.packageManager.getLaunchIntentForPackage(info.packageName)
            ?: return BrowserLaunchResult(false, info.packageName, "找不到 $label 的啟動入口")
        return runCatching {
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(intent)
            BrowserLaunchResult(true, info.packageName, "已送出 $label 啟動要求")
        }.getOrElse { BrowserLaunchResult(false, info.packageName, "啟動失敗：${it.message ?: it.javaClass.simpleName}") }
    }

    private fun isInstalled(packageName: String): Boolean = runCatching {
        if (Build.VERSION.SDK_INT >= 33) {
            context.packageManager.getPackageInfo(packageName, PackageManager.PackageInfoFlags.of(0))
        } else {
            legacyPackageInfo(packageName)
        }
    }.isSuccess

    @Suppress("DEPRECATION")
    private fun legacyPackageInfo(packageName: String) = context.packageManager.getPackageInfo(packageName, 0)
}
