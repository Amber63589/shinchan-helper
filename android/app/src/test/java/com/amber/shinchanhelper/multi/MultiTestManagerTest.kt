package com.amber.shinchanhelper.multi

import com.amber.shinchanhelper.browser.BrowserLaunchResult
import org.junit.Assert.*
import org.junit.Test

class MultiTestManagerTest {
    @Test fun manualSwitchConfirmsOnlyWhenExpectedBrowserIsForeground() {
        val manager = MultiTestManager()
        assertEquals("Chrome", manager.nextBrowser(100))
        val chrome = manager.observeForeground("com.android.chrome")
        assertTrue(chrome!!.success)
        assertEquals("com.android.chrome", chrome.foregroundPackage)

        assertEquals("Microsoft Edge", manager.nextBrowser(200))
        val edge = manager.observeForeground("com.microsoft.emmx")
        assertTrue(edge!!.success)
        assertEquals("Microsoft Edge", manager.accounts[1].browser)
        assertEquals("ACTIVE", manager.accounts[1].status)
    }

    @Test fun launchFailureAndTimeoutAreRecordedAsFailures() {
        val manager = MultiTestManager()
        val browser = manager.nextBrowser(1_000)
        manager.onLaunchResult(browser, BrowserLaunchResult(false, "missing", "未安裝"))
        assertTrue(manager.lastResult.contains("切換失敗"))

        manager.nextBrowser(2_000)
        val timeout = manager.expirePending(12_000)
        assertFalse(timeout!!.success)
        assertTrue(timeout.message.contains("10 秒內未觀察到"))
    }
}

class BrowserSessionGuardTest {
    @Test fun automationRemainsBoundToTheBrowserThatStartedIt() {
        val guard = BrowserSessionGuard(setOf("com.android.chrome", "com.microsoft.emmx"))
        assertTrue(guard.bind("com.android.chrome"))
        assertTrue(guard.allows("com.android.chrome"))
        assertFalse(guard.allows("com.microsoft.emmx"))
        assertFalse(guard.allows("com.android.settings"))
        guard.clear()
        assertFalse(guard.allows("com.android.chrome"))
    }

    @Test fun unsupportedForegroundCannotBindAnAutomationSession() {
        val guard = BrowserSessionGuard(setOf("com.android.chrome", "com.microsoft.emmx"))
        assertFalse(guard.bind(null))
        assertFalse(guard.bind("com.android.settings"))
        assertEquals(null, guard.boundPackage)
    }
}
