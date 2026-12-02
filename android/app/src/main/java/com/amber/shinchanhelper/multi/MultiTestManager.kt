package com.amber.shinchanhelper.multi

import com.amber.shinchanhelper.browser.BrowserLaunchResult

data class TestAccount(val id: String, val browser: String, val packageName: String?, val status: String)
data class SwitchRecord(val message: String, val foregroundPackage: String?, val success: Boolean)

/** Manual account handoff only. It never starts a timed or continuous rotation. */
class MultiTestManager {
    private var nextIndex = 0
    private var pendingBrowser: String? = null
    private var pendingAtMs = 0L
    private var activePackage: String? = null
    private var resultMessage = "尚未切換"
    private var result: SwitchRecord? = null
    private var chromePackage: String? = null
    private var edgePackage: String? = null

    val accounts: List<TestAccount>
        get() = listOf(
            TestAccount("Account A", "Chrome", chromePackage, accountStatus(chromePackage, "Chrome")),
            TestAccount("Account B", "Microsoft Edge", edgePackage, accountStatus(edgePackage, "Microsoft Edge")),
        )
    val lastResult: String get() = resultMessage

    fun nextBrowser(nowMs: Long = android.os.SystemClock.elapsedRealtime()): String {
        val browser = if (nextIndex == 0) "Chrome" else "Microsoft Edge"
        nextIndex = (nextIndex + 1) % 2
        pendingBrowser = browser
        pendingAtMs = nowMs
        result = null
        resultMessage = "已要求啟動 $browser，等待前景確認"
        return browser
    }

    fun onLaunchResult(browser: String, launch: BrowserLaunchResult) {
        if (pendingBrowser != browser) return
        if (!launch.success) {
            pendingBrowser = null
            result = SwitchRecord("切換失敗：${launch.message}", null, false)
            resultMessage = result!!.message
        }
    }

    fun observeForeground(packageName: String?): SwitchRecord? {
        val changed = packageName != activePackage
        activePackage = packageName
        if (packageName == "com.android.chrome") chromePackage = packageName
        if (packageName == "com.microsoft.emmx") edgePackage = packageName
        if (!changed) return null
        val expected = when (pendingBrowser) {
            "Chrome" -> "com.android.chrome"
            "Microsoft Edge" -> "com.microsoft.emmx"
            else -> null
        }
        if (expected == packageName) {
            val browser = pendingBrowser!!
            pendingBrowser = null
            result = SwitchRecord("切換成功：$browser 已成為前景 App", packageName, true)
            resultMessage = result!!.message
            return result
        }
        if (packageName in setOf("com.android.chrome", "com.microsoft.emmx")) {
            val message = if (expected == null) "前景瀏覽器：${if (packageName == "com.android.chrome") "Chrome" else "Microsoft Edge"}"
                else "切換未確認：預期 $pendingBrowser，實際前景套件為 $packageName"
            if (expected != null) pendingBrowser = null
            result = SwitchRecord(message, packageName, expected == null)
            resultMessage = message
            return result
        }
        return null
    }

    fun expirePending(nowMs: Long = android.os.SystemClock.elapsedRealtime()): SwitchRecord? {
        val browser = pendingBrowser ?: return null
        if (nowMs - pendingAtMs < 10_000) return null
        pendingBrowser = null
        result = SwitchRecord("切換失敗：10 秒內未觀察到 $browser 成為前景 App", activePackage, false)
        resultMessage = result!!.message
        return result
    }

    private fun accountStatus(packageName: String?, browser: String): String = when {
        packageName != null && packageName == activePackage -> "ACTIVE"
        pendingBrowser == browser -> "SWITCHING"
        else -> "IDLE"
    }
}
