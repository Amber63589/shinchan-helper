package com.amber.shinchanhelper.auto

import com.amber.shinchanhelper.vision.NinjaAction
import com.amber.shinchanhelper.vision.NinjaScene
import org.junit.Assert.*
import org.junit.Test

class AutoClaimFlowTest {
    private val claim = NinjaAction("blue_claim", 600, 900, intArrayOf(550, 860, 650, 950))

    @Test fun claimNeedsStableTargetAndIsSentAtMostOnce() {
        val flow = AutoClaimFlow()
        assertNull(flow.observe(NinjaScene.REWARD_CLAIM, claim, 1_000))
        val plan = flow.observe(NinjaScene.REWARD_CLAIM, claim, 1_500)!!
        assertTrue(flow.markSent(plan))
        assertTrue(flow.hasSent)
        assertNull(flow.observe(NinjaScene.REWARD_CLAIM, claim, 2_000))
    }

    @Test fun otherScenesAndStalePlansCannotSendClaims() {
        val flow = AutoClaimFlow()
        flow.observe(NinjaScene.REWARD_CLAIM, claim, 1_000)
        val plan = flow.observe(NinjaScene.REWARD_CLAIM, claim, 1_500)!!
        flow.suspend()
        assertFalse(flow.markSent(plan))
        assertNull(flow.observe(NinjaScene.WHEEL_START, claim, 2_000))
        assertNull(flow.observe(NinjaScene.UNKNOWN, claim, 2_500))
    }
}
