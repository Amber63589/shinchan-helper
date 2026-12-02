package com.amber.shinchanhelper.auto

import com.amber.shinchanhelper.vision.NinjaAction
import com.amber.shinchanhelper.vision.NinjaScene
import kotlin.math.abs

data class AutoClaimPlan(val token: Long, val action: NinjaAction)

/** Safe one-shot subset of Auto: claim only a verified reward button and never repeat it. */
class AutoClaimFlow {
    private var token = 0L
    private var previous: Pair<NinjaAction, Long>? = null
    private var sent = false

    fun observe(scene: NinjaScene, action: NinjaAction?, nowMs: Long): AutoClaimPlan? {
        if (scene != NinjaScene.REWARD_CLAIM || action?.label != "blue_claim" || sent) {
            previous = null
            return null
        }
        val old = previous
        previous = action to nowMs
        val stable = old != null && nowMs - old.second in 1..10_000 &&
            abs(old.first.x - action.x) <= 4 && abs(old.first.y - action.y) <= 4
        return if (stable) AutoClaimPlan(token, action) else null
    }

    fun markSent(plan: AutoClaimPlan): Boolean {
        if (sent || plan.token != token || plan.action.label != "blue_claim") return false
        sent = true
        token++
        previous = null
        return true
    }

    fun suspend() { token++; previous = null }
    fun reset() { token++; previous = null; sent = false }
    val hasSent: Boolean get() = sent
}
