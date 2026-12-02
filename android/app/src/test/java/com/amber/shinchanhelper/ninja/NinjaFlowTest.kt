package com.amber.shinchanhelper.ninja

import com.amber.shinchanhelper.vision.NinjaAction
import com.amber.shinchanhelper.vision.NinjaScene
import org.junit.Assert.*
import org.junit.Test

class NinjaFlowTest {
    private val wheel = NinjaAction("wheel_start", 500, 900, intArrayOf(450, 850, 550, 950))
    private val claim = NinjaAction("blue_claim", 500, 900, intArrayOf(450, 850, 550, 950))

    @Test fun wheelNeedsTwoStableFramesAndRetryWait() {
        val flow = NinjaFlow()
        assertNull(flow.observe(NinjaScene.WHEEL_START, wheel, 1_000))
        val first = flow.observe(NinjaScene.WHEEL_START, wheel, 1_500)
        assertNotNull(first)
        assertTrue(flow.sent(first!!, 1_500))
        assertEquals(NinjaState.WAIT_START, flow.state)
        assertNull(flow.observe(NinjaScene.WHEEL_START, wheel, 16_000))
        val retry = flow.observe(NinjaScene.WHEEL_START, wheel, 16_500)
        assertNotNull(retry)
        assertTrue(flow.sent(retry!!, 16_500))
        assertEquals(1, flow.retries)
        assertEquals(46_500L, flow.deadlineMs)
    }

    @Test fun unknownAndStalePlansCannotAuthorizeInput() {
        val flow = NinjaFlow()
        flow.observe(NinjaScene.WHEEL_START, wheel, 1_000)
        val plan = flow.observe(NinjaScene.WHEEL_START, wheel, 1_500)!!
        flow.suspend()
        assertFalse(flow.sent(plan, 1_600))
        assertNull(flow.observe(NinjaScene.UNKNOWN, null, 2_000))
    }

    @Test fun runningSceneCancelsStartRetryAndRewardIsLatched() {
        val flow = NinjaFlow()
        flow.observe(NinjaScene.WHEEL_START, wheel, 1_000)
        flow.observe(NinjaScene.WHEEL_START, wheel, 1_500)?.let { flow.sent(it, 1_500) }
        flow.observe(NinjaScene.RUNNING, null, 2_000)
        assertEquals(NinjaState.PLAYING, flow.state)
        assertNull(flow.deadlineMs)

        flow.observe(NinjaScene.REWARD_CLAIM, claim, 3_000)
        val reward = flow.observe(NinjaScene.REWARD_CLAIM, claim, 3_500)
        assertNotNull(reward)
        assertTrue(flow.sent(reward!!, 3_500))
        assertEquals(NinjaState.WAIT_NEXT, flow.state)
        flow.observe(NinjaScene.REWARD_CLAIM, claim, 4_000)
        assertNull(flow.observe(NinjaScene.REWARD_CLAIM, claim, 4_500))
    }
}
