package com.amber.shinchanhelper.ninja

import com.amber.shinchanhelper.vision.NinjaAction
import com.amber.shinchanhelper.vision.NinjaScene
import kotlin.math.abs

enum class NinjaState { IDLE, PLAYING, READY, WAIT_START, REWARD, WAIT_NEXT }

data class NinjaPlan(val token: Long, val state: NinjaState, val action: NinjaAction)

/** Single-loop Android port of app/ninja_flow.py; deadlines are checked as data. */
class NinjaFlow(private val record: (String) -> Unit = {}) {
    var state = NinjaState.IDLE; private set
    var token = 0L; private set
    var retries = 0; private set
    var deadlineMs: Long? = null; private set
    private var target: Pair<NinjaScene, Pair<NinjaAction, Long>>? = null
    private var lastScene = NinjaScene.UNKNOWN

    fun suspend() { token++; target = null }
    fun reset() {
        token++; state = NinjaState.IDLE; retries = 0; deadlineMs = null
        target = null; lastScene = NinjaScene.UNKNOWN
    }

    fun observe(scene: NinjaScene, action: NinjaAction?, nowMs: Long): NinjaPlan? {
        val previous = target
        target = null
        if (scene == NinjaScene.RUNNING) {
            if (lastScene != scene) record("忍者遊戲進行中畫面已辨識")
            cancelRetry(); transition(NinjaState.PLAYING)
        } else if (scene == NinjaScene.UNKNOWN && lastScene != scene) {
            record("未知畫面，已停止觸控")
        }
        lastScene = scene
        val expected = when (scene) {
            NinjaScene.WHEEL_START -> "wheel_start"
            NinjaScene.REWARD_CLAIM -> "blue_claim"
            else -> null
        }
        if (action == null || expected == null || action.label != expected) return null
        target = scene to (action to nowMs)
        val stable = previous != null && previous.first == scene &&
            nowMs - previous.second.second in 1..10_000 &&
            abs(previous.second.first.x - action.x) <= 4 && abs(previous.second.first.y - action.y) <= 4
        if (!stable) return null
        if (scene == NinjaScene.REWARD_CLAIM) {
            if (state == NinjaState.WAIT_NEXT) return null
            cancelRetry(); transition(NinjaState.REWARD); record("已確認獎勵領取目標")
        } else if (state == NinjaState.WAIT_START) {
            if (deadlineMs == null || nowMs < deadlineMs!!) return null
        } else {
            cancelRetry(); transition(NinjaState.READY); record("已連續確認忍者開始按鈕")
        }
        return NinjaPlan(token, state, action)
    }

    fun sent(plan: NinjaPlan, nowMs: Long): Boolean {
        if (plan.token != token || plan.state != state) { record("忽略過期的手勢許可"); return false }
        token++
        if (plan.action.label == "blue_claim") {
            record("系統已送出領取手勢")
            transition(NinjaState.WAIT_NEXT)
        } else {
            val retry = state == NinjaState.WAIT_START
            if (retry) retries++ else retries = 0
            record(if (retry) "開始按鈕未消失，已送出第 $retries 次安全重試" else "系統已送出開始手勢")
            transition(NinjaState.WAIT_START)
            deadlineMs = nowMs + when (retries) { 0 -> 15_000L; 1 -> 30_000L; else -> 60_000L }
        }
        target = null
        return true
    }

    private fun cancelRetry() {
        if (deadlineMs != null) record("取消 Ninja 開始重試")
        deadlineMs = null; retries = 0
    }

    private fun transition(next: NinjaState) {
        if (state == next) return
        val previous = state; state = next; token++
        record("Ninja 狀態：$previous → $next")
    }
}
