package com.amber.shinchanhelper.vision

import android.content.Context
import android.graphics.Bitmap
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

enum class AutoScene(val displayName: String) {
    REWARD_CLAIM("獎勵領取"),
    REWARD_CARD("獎勵卡片"),
    CONFIRM_POPUP("確認視窗"),
    SAFE_CLOSE("表情視窗關閉"),
    EVENT_POPUP("活動彈窗關閉"),
    PROMO_DECLINE("禮包拒絕／關閉"),
    FLIGHT_EVENT("紙飛機活動"),
    ALBUM_DIALOG("相簿視窗"),
    PROFILE_POPUP("簽到／資料關閉"),
    TARGET_SWITCH_POPUP("目標名單關閉"),
    ACTIVITY_NEXT("活動下一頁"),
    FIREWORK_CONTINUE("煙火挑戰繼續"),
    FIREWORK_CLOSE("煙火挑戰關閉"),
    FRUIT_BOX("水果三選一箱子"),
    PRANK_BUILDING("搗蛋黃圈"),
    MAIN_GO("主畫面 GO"),
    MAIN_AUTO("遊戲 AUTO 運作中"),
    BLIND_BOX("盲盒開箱"),
    BLIND_BOX_COMPLETE("盲盒已連線完成"),
    PURPLE_COLLECTION("紫色收集"),
    BROWN_DICE("棕色骰子"),
    JAIL_DICE("監獄骰子"),
    PAYMENT_GUARD("疑似付費保護"),
    WAIT("一般待機"),
}

data class AutoDetection(
    val scene: AutoScene,
    val confidence: Double,
    val action: NinjaAction? = null,
    val candidates: List<NinjaAction> = emptyList(),
    val holdMs: Long = 80L,
    val gameWidthPx: Int = 0,
    val screenKey: String = "",
    val reason: String,
)

/**
 * Native Android port of Windows EventDetector + FastDetector + prank_vision.
 * Normalizes any high-DPI tablet column width to ~504px (matching desktop FastDetector),
 * checks 23 verified Windows reference screens first (including GET!! blank-side dismiss,
 * promo decline, flight, and album), then applies strict glyph/geometry checks.
 * Never guesses on unknown screens or payment-like UI.
 */
class AutoSceneDetector(
    context: Context? = null,
    private val columns: GameColumnDetector = GameColumnDetector(),
) {
    private val eventDetector = context?.let { EventScreenDetector(it) }
    private var fruitBoxChoice: Int? = null

    fun resetFruitBoxChoice() {
        fruitBoxChoice = null
    }

    fun detect(bitmap: Bitmap): AutoDetection {
        val origW = bitmap.width
        val origH = bitmap.height
        if (origH < 100 || origW < 360) {
            return AutoDetection(AutoScene.WAIT, 0.0, reason = "畫面尺寸不足")
        }
        val origBounds = columns.findCandidate(bitmap)
        val estimatedColW = if (origBounds.found) origBounds.width else (origH * 527.0 / 1032.0).roundToInt().coerceAtLeast(240)

        // Normalize to ~504px game column width just like Windows FastDetector.commander_detect
        val needsScale = estimatedColW !in 440..620
        val workBitmap: Bitmap
        val sx: Double
        val sy: Double
        val bounds: GameColumnResult?
        if (needsScale) {
            val factor = 504.0 / estimatedColW
            val scaledW = max(360, (origW * factor).roundToInt())
            val scaledH = max(100, (origH * factor).roundToInt())
            sx = scaledW.toDouble() / origW
            sy = scaledH.toDouble() / origH
            workBitmap = Bitmap.createScaledBitmap(bitmap, scaledW, scaledH, true)
            bounds = if (origBounds.found) {
                GameColumnResult(
                    found = true,
                    left = (origBounds.left * sx).roundToInt(),
                    right = (origBounds.right * sx).roundToInt(),
                    reason = origBounds.reason,
                )
            } else null
        } else {
            sx = 1.0
            sy = 1.0
            workBitmap = bitmap
            bounds = if (origBounds.found) origBounds else null
        }

        val w = workBitmap.width
        val h = workBitmap.height
        val pixels = IntArray(w * h)
        workBitmap.getPixels(pixels, 0, w, 0, 0, w, h)
        if (needsScale) workBitmap.recycle()

        val raw = detectNormalized(pixels, w, h, bounds, origBounds.reason)
        if (!needsScale) return raw.copy(gameWidthPx = estimatedColW)

        fun mapX(v: Int) = (v / sx).roundToInt().coerceIn(0, origW - 1)
        fun mapY(v: Int) = (v / sy).roundToInt().coerceIn(0, origH - 1)
        fun mapAction(a: NinjaAction): NinjaAction {
            val mappedRoi = intArrayOf(mapX(a.roi[0]), mapY(a.roi[1]), mapX(a.roi[2]), mapY(a.roi[3]))
            return NinjaAction(a.label, mapX(a.x), mapY(a.y), mappedRoi)
        }
        return raw.copy(
            action = raw.action?.let(::mapAction),
            candidates = raw.candidates.map(::mapAction),
            gameWidthPx = estimatedColW,
        )
    }

    private fun detectNormalized(
        pixels: IntArray, w: Int, h: Int, b: GameColumnResult?, boundsReason: String,
    ): AutoDetection {
        // 0. Windows EventDetector (23 approved reference screens, including centered album fallback)
        eventDetector?.detect(pixels, w, h, b)?.let { match ->
            if (match.artworkMatchedOnly) {
                return AutoDetection(AutoScene.WAIT, 0.0, reason = match.reason)
            }
            return AutoDetection(
                scene = match.scene,
                confidence = 0.98,
                action = match.action,
                screenKey = match.screenName,
                reason = match.reason,
            )
        }

        if (b == null || !b.found) {
            return AutoDetection(AutoScene.WAIT, 0.0, reason = boundsReason)
        }
        return detectAtNormalizedBounds(pixels, w, h, b)
    }

    private fun detectAtNormalizedBounds(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection {
        // 1. Verified reward card / GET!! blank-side dismiss / expression sheet / blue 確定 / 領取 buttons
        detectRewardCardPopup(pixels, w, h, b)?.let { return it }
        detectGetCardBlankDismiss(pixels, w, h, b)?.let { return it }
        detectExpressionClose(pixels, w, h, b)?.let { return it }
        detectConfirmPopup(pixels, w, h, b)?.let { return it }
        detectRewardClaim(pixels, w, h, b)?.let { return it }

        // 2. Red X inside circular gold ring popup close (upper-right or bottom-center)
        detectEventPopup(pixels, w, h, b, bottomCenter = false)?.let { return it }
        detectEventPopup(pixels, w, h, b, bottomCenter = true)?.let { return it }

        // 3. Fireworks Challenge popup & Fruit Advance card (dimmed board only)
        detectFireworkChallenge(pixels, w, h, b)?.let { return it }
        detectFruitAdvanceCard(pixels, w, h, b)?.let { return it }

        // 4. Profile / target-list / login book dialogs (before prank rings & board controls)
        detectProfilePopup(pixels, w, h, b)?.let { return it }
        detectTargetSwitchPopup(pixels, w, h, b)?.let { return it }
        detectLoginBook(pixels, w, h, b)?.let { return it }

        // 5. Payment guard: block heuristic board/prank actions if store/paid UI covers center/bottom
        if (isStoreOrPaymentDialog(pixels, w, h, b)) {
            return AutoDetection(AutoScene.PAYMENT_GUARD, 0.95, reason = "偵測到疑似付費／商店畫面，安全略過不點擊")
        }

        // 6. Prank building glowing yellow rings (runs before fruit 3-box picker so green park prank boards never get stuck)
        detectPrankRings(pixels, w, h, b)?.let { return it }

        // 7. Fruit 3-box picker & transition guard (runs before MAIN_AUTO, excludes prank footer & main HUD)
        detectFruitBoxPicker(pixels, w, h, b)?.let { return it }

        // 8. Main board AUTO recognition (must run before GO & special controls so active AUTO is never toggled off)
        detectMainAuto(pixels, w, h, b)?.let { return it }

        // 9. Main board GO control (strictly verified red GO button -> hold to start AUTO; runs before special controls)
        detectMainGo(pixels, w, h, b)?.let { return it }

        // 10. Special lower-center controls (purple collection / brown dice / jail dice — blocked on main HUD)
        detectSpecialCenterControl(pixels, w, h, b)?.let { return it }
        detectJailDice(pixels, w, h, b)?.let { return it }

        // 9. Blind box scene (gold/red shelves + 3-in-a-row completion check + unopened boxes)
        detectBlindBox(pixels, w, h, b)?.let { return it }

        return AutoDetection(AutoScene.WAIT, 0.0, reason = "一般畫面或動畫中，持續監看")
    }

    // --- 1a. Reward / Forward Pink Portrait Card ---
    private fun detectRewardCardPopup(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (!isDimmedBackdrop(pixels, w, h, b)) return null
        val x0 = b.left + (b.width * 0.12).toInt(); val x1 = b.left + (b.width * 0.88).toInt()
        val y0 = (h * 0.20).toInt(); val y1 = (h * 0.82).toInt()
        val isMagenta: (Int) -> Boolean = { p -> red(p) > 230 && blue(p) > 210 && green(p) in 101..209 }
        if (colorRatio(pixels, w, x0, y0, x1, y1, isMagenta) <= 0.03) return null
        for (c in components(pixels, w, x0, y0, x1, y1, isMagenta)) {
            val cw = c.width; val ch = c.height
            if (cw <= b.width * 0.52 || cw >= b.width * 0.72) continue
            val ratio = ch.toDouble() / cw
            val fill = c.area.toDouble() / (cw * ch)
            if (ratio !in 1.05..1.40 || fill !in 0.08..0.28) continue
            val left = x0 + c.minX; val top = y0 + c.minY
            if (abs(left + cw / 2.0 - (b.left + b.width / 2.0)) > b.width * 0.05) continue
            if (!matchesKnownWord(pixels, w, left + (cw * 0.38).toInt(), top + (cw * 0.025).toInt(),
                    left + (cw * 0.64).toInt(), top + (cw * 0.14).toInt(), listOf(WORD_REWARD, WORD_FORWARD))) continue
            val footerWhite = colorRatio(pixels, w, left, top + ch, left + cw, top + ch + (cw * 0.23).toInt(), ::isWhite)
            if (footerWhite < 0.30) continue
            val cx = left + (cw * 0.50).roundToInt()
            val cy = top + (ch * 0.60).roundToInt()
            val roi = intArrayOf(left + (cw * 0.18).toInt(), top + (ch * 0.20).toInt(),
                left + (cw * 0.82).toInt(), top + (ch * 0.90).toInt())
            return AutoDetection(AutoScene.REWARD_CARD, 0.97, NinjaAction("reward_card", cx, cy, roi), reason = "獎勵／前進卡片，點擊領取")
        }
        return null
    }

    // --- 1a-2. General GET!! Reward Card (any character/costume skin) -> dismiss on dim right-lower blank space ---
    private fun detectGetCardBlankDismiss(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (!isDimmedBackdrop(pixels, w, h, b)) return null
        // Must NOT have a blue action button in the lower area (confirm/claim are handled separately)
        val bottomBlue = colorRatio(pixels, w, b.left + (b.width * 0.15).toInt(), (h * 0.70).toInt(),
            b.left + (b.width * 0.85).toInt(), (h * 0.96).toInt(), ::isBlueBtn)
        if (bottomBlue > 0.025) return null

        // Verify the multi-color 'GET!!' badge in the upper-left corner of the centered card
        val gx0 = b.left + (b.width * 0.08).toInt(); val gx1 = b.left + (b.width * 0.42).toInt()
        val gy0 = (h * 0.16).toInt(); val gy1 = (h * 0.34).toInt()
        val badgeRed = colorRatio(pixels, w, gx0, gy0, gx1, gy1) { p -> red(p) > 185 && green(p) < 95 && blue(p) < 95 }
        val badgeWhite = colorRatio(pixels, w, gx0, gy0, gx1, gy1) { p -> red(p) > 215 && green(p) > 215 && blue(p) > 215 }
        val badgeTealOrGold = colorRatio(pixels, w, gx0, gy0, gx1, gy1) { p ->
            (green(p) > 145 && blue(p) > 130 && red(p) < 140) || (red(p) > 220 && green(p) > 180 && blue(p) < 120)
        }
        val snowBlueCard = colorRatio(pixels, w, b.left + (b.width * 0.12).toInt(), (h * 0.20).toInt(),
            b.left + (b.width * 0.88).toInt(), (h * 0.82).toInt()) { p ->
            blue(p) > 205 && green(p) > 175 && red(p) > 130 && blue(p) - red(p) > 35
        }
        val brownPill = colorRatio(pixels, w, b.left + (b.width * 0.30).toInt(), (h * 0.61).toInt(),
            b.left + (b.width * 0.70).toInt(), (h * 0.71).toInt()) { p ->
            red(p) in 101..174 && green(p) in 86..154 && blue(p) in 66..134
        }
        val isWinterGet = snowBlueCard > 0.12 && brownPill > 0.20
        if (badgeRed < 0.008 || (!isWinterGet && (badgeWhite < 0.020 || badgeTealOrGold < 0.015))) return null

        // Verify centered white card frame bottom and dark dimmed area beneath & beside it
        val cardX0 = b.left + (b.width * 0.22).toInt(); val cardX1 = b.left + (b.width * 0.78).toInt()
        var cardBotY = -1
        for (y in (h * 0.78).toInt() downTo (h * 0.58).toInt()) {
            val rowWhite = colorRatio(pixels, w, cardX0, y, cardX1, y + 1, ::isWhite)
            if (rowWhite > 0.45) { cardBotY = y; break }
        }
        if (cardBotY < 0) return null
        val belowDark = colorRatio(pixels, w, cardX0, cardBotY + (h * 0.015).toInt(),
            cardX1, (cardBotY + (h * 0.09).toInt()).coerceAtMost(h),
        ) { p -> maxOf(red(p), green(p), blue(p)) < 155 }
        if (belowDark < 0.55) return null

        // Verify dim blank right-lower dismiss area (exact equivalent of Windows get_dismiss_side)
        val sx0 = b.left + (b.width * 0.83).toInt(); val sx1 = b.left + (b.width * 0.92).toInt()
        val sy0 = (cardBotY - (h * 0.08).toInt()).coerceAtLeast((h * 0.45).toInt())
        val sy1 = (cardBotY + (h * 0.03).toInt()).coerceAtMost((h * 0.86).toInt())
        val sideDark = colorRatio(pixels, w, sx0, sy0, sx1, sy1) { p -> maxOf(red(p), green(p), blue(p)) < 155 }
        if (sideDark < 0.88) return null

        val cx = (sx0 + sx1) / 2
        val cy = (sy0 + sy1) / 2
        return AutoDetection(
            AutoScene.REWARD_CARD, 0.96,
            NinjaAction("reward_card", cx, cy, intArrayOf(sx0, sy0, sx1, sy1)),
            screenKey = "get_card_blank",
            reason = "GET!! 獎勵卡片，點擊空白處繼續",
        )
    }

    // --- 1b. Expression Sheet Safe Close ---
    private fun detectExpressionClose(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val pale = colorRatio(pixels, w, b.left + (b.width * 0.08).toInt(), (h * 0.62).toInt(),
            b.left + (b.width * 0.92).toInt(), (h * 0.90).toInt()) { p -> minOf(red(p), green(p), blue(p)) > 175 }
        if (pale <= 0.55) return null
        if (!matchesKnownWord(pixels, w, b.left + (b.width * 0.23).toInt(), (h * 0.54).toInt(),
                b.left + (b.width * 0.77).toInt(), (h * 0.62).toInt(), listOf(WORD_EXPRESSION), wine = true)) return null
        val close = detectEventPopup(pixels, w, h, b, bottomCenter = true) ?: return null
        val act = close.action ?: return null
        return close.copy(
            scene = AutoScene.SAFE_CLOSE,
            action = act.copy(label = "safe_close"),
            reason = "表情視窗，點擊下方關閉",
        )
    }

    // --- 4a. Profile Card (beige clipboard over dimmed backdrop with bottom close X) ---
    private fun detectProfilePopup(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val middleBeige = colorRatio(pixels, w, b.left + (b.width * 0.06).toInt(), (h * 0.20).toInt(),
            b.left + (b.width * 0.94).toInt(), (h * 0.54).toInt()) { p ->
            red(p) > 185 && green(p) > 160 && blue(p) > 115 && red(p) - blue(p) > 25
        }
        val bottomDark = colorRatio(pixels, w, b.left + (b.width * 0.35).toInt(), (h * 0.86).toInt(),
            b.left + (b.width * 0.65).toInt(), (h * 0.985).toInt()) { p -> red(p) < 90 && green(p) < 90 && blue(p) < 90 }
        val bottomBlue = colorRatio(pixels, w, b.left + (b.width * 0.50).toInt(), (h * 0.84).toInt(),
            b.left + (b.width * 0.96).toInt(), (h * 0.985).toInt(), ::isBlueBtn)
        if (middleBeige <= 0.45 || bottomDark <= 0.45 || bottomBlue >= 0.04) return null
        detectEventPopup(pixels, w, h, b, bottomCenter = true)?.let { close ->
            val act = close.action ?: return@let
            return close.copy(scene = AutoScene.PROFILE_POPUP, action = act.copy(label = "profile_close"), reason = "人物資料卡，點擊下方關閉")
        }
        val cx = b.left + (b.width * 0.50).roundToInt()
        val cy = (h * 0.945).roundToInt()
        return AutoDetection(
            AutoScene.PROFILE_POPUP, 0.90,
            NinjaAction("profile_close", cx, cy, intArrayOf(cx - 36, cy - 36, cx + 36, cy + 36)),
            reason = "人物資料卡，點擊下方關閉",
        )
    }

    // --- 4b. Target-Switch List Dialog (safely close with bottom-center X) ---
    private fun detectTargetSwitchPopup(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val middleWhite = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), (h * 0.25).toInt(),
            b.left + (b.width * 0.96).toInt(), (h * 0.82).toInt(), ::isWhite)
        val rightListBlue = colorRatio(pixels, w, b.left + (b.width * 0.75).toInt(), (h * 0.38).toInt(),
            b.left + (b.width * 0.95).toInt(), (h * 0.84).toInt(), ::isBlueBtn)
        val darkTop = colorRatio(pixels, w, b.left + (b.width * 0.03).toInt(), (h * 0.18).toInt(),
            b.left + (b.width * 0.97).toInt(), (h * 0.30).toInt()) { p -> red(p) < 90 && green(p) < 90 && blue(p) < 90 }
        if (middleWhite <= 0.40 || rightListBlue <= 0.04 || darkTop <= 0.65) return null
        detectEventPopup(pixels, w, h, b, bottomCenter = true)?.let { close ->
            val act = close.action ?: return@let
            return close.copy(scene = AutoScene.TARGET_SWITCH_POPUP, action = act.copy(label = "target_switch_close"), reason = "目標名單視窗，點擊下方關閉")
        }
        val cx = b.left + (b.width * 0.50).roundToInt()
        val cy = (h * 0.945).roundToInt()
        return AutoDetection(
            AutoScene.TARGET_SWITCH_POPUP, 0.90,
            NinjaAction("target_switch_close", cx, cy, intArrayOf(cx - 36, cy - 36, cx + 36, cy + 36)),
            reason = "目標名單視窗，點擊下方關閉",
        )
    }

    // --- 4c. Login Book / Profile Sheet ---
    private fun detectLoginBook(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val beige = colorRatio(pixels, w, b.left + (b.width * 0.06).toInt(), (h * 0.20).toInt(),
            b.left + (b.width * 0.94).toInt(), (h * 0.80).toInt()) { p ->
            red(p) > 185 && green(p) > 160 && blue(p) > 115 && red(p) - blue(p) > 25
        }
        val darkFooter = colorRatio(pixels, w, b.left + (b.width * 0.10).toInt(), (h * 0.87).toInt(),
            b.left + (b.width * 0.90).toInt(), (h * 0.98).toInt()) { p -> red(p) < 90 && green(p) < 90 && blue(p) < 90 }
        if (beige <= 0.20 || darkFooter <= 0.60) return null

        detectEventPopup(pixels, w, h, b, bottomCenter = true)?.let { close ->
            val act = close.action ?: return@let
            return close.copy(scene = AutoScene.PROFILE_POPUP, action = act.copy(label = "profile_close"), reason = "簽到／資料頁，點擊下方關閉")
        }
        val x0 = b.left + (b.width * 0.25).toInt(); val x1 = b.left + (b.width * 0.75).toInt()
        val y0 = (h * 0.87).toInt(); val y1 = (h * 0.98).toInt()
        val isBlueControl: (Int) -> Boolean = { p -> blue(p) > 145 && green(p) > 115 && red(p) < 135 }
        for (c in components(pixels, w, x0, y0, x1, y1, isBlueControl)) {
            val cw = c.width; val ch = c.height
            if (cw > b.width * 0.30 && cw < b.width * 0.48 && ch > b.width * 0.06 && ch < b.width * 0.14 &&
                c.area.toDouble() / (cw * ch) > 0.65) {
                val cx = x0 + (c.minX + c.maxX) / 2
                val cy = y0 + (c.minY + c.maxY) / 2
                return AutoDetection(
                    AutoScene.ACTIVITY_NEXT, 0.95,
                    NinjaAction("activity_next_page", cx, cy, intArrayOf(x0 + c.minX, y0 + c.minY, x0 + c.maxX, y0 + c.maxY)),
                    reason = "活動簽到頁，點擊下一頁",
                )
            }
        }
        return null
    }

    // --- 1. Confirm Popup (dimmed sheet + centered blue button + 確定 glyph) ---
    private fun detectConfirmPopup(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (!isDimmedBackdrop(pixels, w, h, b)) return null
        val x0 = b.left + (b.width * 0.25).roundToInt()
        val x1 = b.left + (b.width * 0.75).roundToInt()
        val y0 = (h * 0.70).roundToInt()
        val y1 = (h * 0.86).roundToInt()
        for (c in components(pixels, w, x0, y0, x1, y1, ::isBlueBtn)) {
            val bw = c.width; val bh = c.height
            val cx = x0 + (c.minX + c.maxX) / 2.0
            val cy = y0 + (c.minY + c.maxY) / 2.0
            if (bw !in (b.width * 0.30).toInt()..(b.width * 0.43).toInt()) continue
            if (bh !in (b.width * 0.06).toInt()..(b.width * 0.12).toInt()) continue
            if (c.area.toDouble() / (bw * bh) <= 0.65) continue
            if (cx <= b.left + b.width * 0.46 || cx >= b.left + b.width * 0.54) continue
            if (cy <= h * 0.72 || cy >= h * 0.84) continue
            val left = x0 + c.minX; val top = y0 + c.minY
            if (!matchesKnownWord(pixels, w, left + (bw * 0.15).roundToInt(), top + (bh * 0.18).roundToInt(),
                    left + (bw * 0.85).roundToInt(), top + (bh * 0.82).roundToInt(), listOf(WORD_CONFIRM))) continue
            return AutoDetection(
                AutoScene.CONFIRM_POPUP, 0.97,
                NinjaAction("confirm", cx.roundToInt(), cy.roundToInt(), intArrayOf(left, top, left + bw, top + bh)),
                reason = "確認視窗（已驗證確定字形）",
            )
        }
        return null
    }

    // --- 1b. Reward Claim (blue 領取 button + verified glyph + pair / single flower / dimmed layout) ---
    private fun detectRewardClaim(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val x0 = b.left + (b.width * 0.05).roundToInt()
        val x1 = b.right - (b.width * 0.05).roundToInt()
        val y0 = (h * 0.81).roundToInt()
        val y1 = (h * 0.985).roundToInt()
        if (colorRatio(pixels, w, x0, y0, x1, y1, ::isBlueBtn) < 0.025) return null
        val sideDim = sideDimRatio(pixels, w, h, b)
        val dim = sideDim > 0.65
        for (c in components(pixels, w, x0, y0, x1, y1, ::isBlueBtn)) {
            val bw = c.width; val bh = c.height
            if (bw !in (b.width * 0.30).toInt()..(b.width * 0.43).toInt()) continue
            if (bh !in (b.width * 0.06).toInt()..(b.width * 0.12).toInt()) continue
            if (c.area.toDouble() / (bw * bh) <= 0.65) continue
            val left = x0 + c.minX; val top = y0 + c.minY
            if (!matchesKnownWord(pixels, w, left + (bw * 0.30).roundToInt(), top + (bh * 0.12).roundToInt(),
                    left + (bw * 0.70).roundToInt(), top + (bh * 0.88).roundToInt(), listOf(WORD_CLAIM_PAIR, WORD_CLAIM_SINGLE))) continue
            val cx = left + bw / 2
            val cy = top + bh / 2
            val relX = (cx - b.left).toDouble() / b.width
            // Align orange 分享 and white sheet checks relative to the detected blue button so both
            // portrait and shorter landscape split-screen aspect ratios match cleanly.
            val oy0 = (top - (bh * 0.10).roundToInt()).coerceAtLeast(0)
            val oy1 = (top + bh + (bh * 0.10).roundToInt()).coerceAtMost(h)
            val orange = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), oy0, b.left + (b.width * 0.50).toInt(), oy1, ::isOrange)
            val py0 = (top - (b.width * 0.36).roundToInt()).coerceAtLeast(0)
            val paper = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), py0, b.left + (b.width * 0.96).toInt(), top, ::isWhite)
            val okPair = relX in 0.60..0.85 && orange > 0.20 && paper > 0.35
            var okCentered = false
            if (relX in 0.45..0.55) {
                if (dim) {
                    okCentered = true
                } else if (sideDim > 0.45) {
                    val topIsDark = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), (h * 0.15).toInt(),
                        b.left + (b.width * 0.96).toInt(), (h * 0.24).toInt()) { p -> maxOf(red(p), green(p), blue(p)) < 155 } > 0.70
                    if (topIsDark) {
                        val yellowFlower = colorRatio(pixels, w, b.left + (b.width * 0.08).toInt(), (h * 0.34).toInt(),
                            b.left + (b.width * 0.92).toInt(), (h * 0.79).toInt()) { p -> red(p) > 230 && green(p) > 210 && blue(p) < 200 }
                        if (yellowFlower > 0.40) okCentered = true
                    }
                }
            }
            if (okPair || okCentered) {
                return AutoDetection(
                    AutoScene.REWARD_CLAIM, 0.97,
                    NinjaAction("blue_claim", cx, cy, intArrayOf(left, top, left + bw, top + bh)),
                    reason = "獎勵領取按鈕（已驗證領取字形）",
                )
            }
        }
        return null
    }

    // --- 2. Red X in Gold Circular Close Button ---
    private fun detectEventPopup(pixels: IntArray, w: Int, h: Int, b: GameColumnResult, bottomCenter: Boolean): AutoDetection? {
        val x0 = if (bottomCenter) b.left + (b.width * 0.40).toInt() else b.left + (b.width * 0.70).toInt()
        val x1 = if (bottomCenter) b.left + (b.width * 0.60).toInt() else b.right - (b.width * 0.025).toInt()
        val y0 = if (bottomCenter) (h * 0.78).toInt() else (h * 0.22).toInt()
        val y1 = if (bottomCenter) (h * 0.98).toInt() else (h * 0.48).toInt()
        val matches = ArrayList<Triple<Int, Int, Int>>()
        for (c in components(pixels, w, x0, y0, x1, y1, ::isCloseRed)) {
            val cw = c.width; val ch = c.height
            if (cw < b.width * 0.033 || cw > b.width * 0.065) continue
            val aspect = cw.toDouble() / ch
            if (aspect < 0.80 || aspect > 1.25) continue
            // Sample 20x20 normalized shape to verify diagonal X (4 corners filled, 4 cardinal edges empty)
            fun meanBox(rx1: Int, ry1: Int, rx2: Int, ry2: Int): Double {
                var hit = 0; var total = 0
                for (sy in ry1 until ry2) {
                    val py = y0 + c.minY + ((sy + 0.5) * ch / 20.0).toInt().coerceIn(0, ch - 1)
                    for (sx in rx1 until rx2) {
                        val px = x0 + c.minX + ((sx + 0.5) * cw / 20.0).toInt().coerceIn(0, cw - 1)
                        if (isCloseRed(pixels[py * w + px])) hit++
                        total++
                    }
                }
                return if (total == 0) 0.0 else hit.toDouble() / total
            }
            val minCorner = minOf(meanBox(2, 2, 7, 7), meanBox(13, 2, 18, 7), meanBox(2, 13, 7, 18), meanBox(13, 13, 18, 18))
            if (minCorner < 0.45) continue
            val maxEdge = maxOf(meanBox(8, 0, 12, 3), meanBox(8, 17, 12, 20), meanBox(0, 8, 3, 12), meanBox(17, 8, 20, 12))
            if (maxEdge > 0.30) continue
            val cx = x0 + (c.minX + c.maxX) / 2
            val cy = y0 + (c.minY + c.maxY) / 2
            val radius = (max(cw, ch) * 1.25).roundToInt()
            if (cx - radius < 0 || cy - radius < 0 || cx + radius >= w || cy + radius >= h) continue
            val rMin = max(cw, ch) * 0.78
            val rMax = max(cw, ch) * 1.08
            var goldHit = 0; var annTotal = 0
            for (dy in -radius..radius) {
                for (dx in -radius..radius) {
                    val dist = hypot(dx.toDouble(), dy.toDouble())
                    if (dist in rMin..rMax) {
                        annTotal++
                        val p = pixels[(cy + dy) * w + (cx + dx)]
                        val r = red(p); val g = green(p); val bl = blue(p)
                        if (r > 220 && g > 150 && bl < 180 && r - bl > 60) goldHit++
                    }
                }
            }
            if (annTotal == 0 || goldHit.toDouble() / annTotal < 0.80) continue
            matches += Triple(cx, cy, radius)
        }
        if (matches.size != 1) return null
        val (cx, cy, rad) = matches[0]
        return AutoDetection(
            AutoScene.EVENT_POPUP, 0.95,
            NinjaAction("event_close", cx, cy, intArrayOf(cx - rad, cy - rad, cx + rad, cy + rad)),
            reason = "活動彈窗關閉鈕（金圈紅叉）",
        )
    }

    // --- 3. Fireworks Challenge Popup ---
    private fun detectFireworkChallenge(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val darkNight = colorRatio(pixels, w, b.left + (b.width * 0.15).toInt(), (h * 0.35).toInt(),
            b.left + (b.width * 0.85).toInt(), (h * 0.68).toInt()) { p -> red(p) < 95 && green(p) < 105 && blue(p) < 130 }
        if (darkNight < 0.45) return null
        val blueFrame = colorRatio(pixels, w, b.left + (b.width * 0.05).toInt(), (h * 0.25).toInt(),
            b.left + (b.width * 0.11).toInt(), (h * 0.85).toInt()) { p -> blue(p) > 140 && blue(p) - red(p) > 40 }
        if (blueFrame < 0.30) return null
        val whiteCard = colorRatio(pixels, w, b.left + (b.width * 0.15).toInt(), (h * 0.72).toInt(),
            b.left + (b.width * 0.85).toInt(), (h * 0.84).toInt(), ::isWhite)
        if (whiteCard < 0.15) return null

        val xx1 = b.left + (b.width * 0.80).toInt(); val xx2 = b.left + (b.width * 0.96).toInt()
        val xy1 = (h * 0.16).toInt(); val xy2 = (h * 0.26).toInt()
        var redCount = 0; var minRx = xx2; var maxRx = xx1; var minRy = xy2; var maxRy = xy1
        var warmCount = 0; var totalX = 0
        for (y in xy1 until min(h, xy2)) {
            for (x in xx1 until min(w, xx2)) {
                val p = pixels[y * w + x]
                totalX++
                if (isRed(p)) {
                    redCount++
                    if (x < minRx) minRx = x; if (x > maxRx) maxRx = x
                    if (y < minRy) minRy = y; if (y > maxRy) maxRy = y
                }
                if (red(p) > 200 && green(p) > 155 && blue(p) < 145) warmCount++
            }
        }
        if (redCount < 35 || totalX == 0 || warmCount.toDouble() / totalX < 0.12) return null

        // Check completed-task bottom pair: left red Abandon + right blue Continue
        val ly1 = (h * 0.75).toInt(); val ly2 = (h * 0.84).toInt()
        val lx1 = b.left + (b.width * 0.25).toInt(); val lx2 = b.left + (b.width * 0.49).toInt()
        val rx1 = b.left + (b.width * 0.51).toInt(); val rx2 = b.left + (b.width * 0.75).toInt()
        val leftRed = colorRatio(pixels, w, lx1, ly1, lx2, ly2) { p -> red(p) > 190 && green(p) < 120 && blue(p) < 120 }
        var blueCount = 0; var totalR = 0; var minBx = rx2; var maxBx = rx1; var minBy = ly2; var maxBy = ly1
        for (y in ly1 until min(h, ly2)) {
            for (x in rx1 until min(w, rx2)) {
                val p = pixels[y * w + x]
                totalR++
                if (red(p) < 90 && green(p) > 150 && blue(p) > 200) {
                    blueCount++
                    if (x < minBx) minBx = x; if (x > maxBx) maxBx = x
                    if (y < minBy) minBy = y; if (y > maxBy) maxBy = y
                }
            }
        }
        if (leftRed > 0.025 && totalR > 0 && blueCount.toDouble() / totalR > 0.08) {
            return AutoDetection(
                AutoScene.FIREWORK_CONTINUE, 0.96,
                NinjaAction("firework_continue", (minBx + maxBx) / 2, (minBy + maxBy) / 2, intArrayOf(rx1, ly1, rx2, ly2)),
                reason = "煙火挑戰任務完成，點擊繼續",
            )
        }
        return AutoDetection(
            AutoScene.FIREWORK_CLOSE, 0.96,
            NinjaAction("firework_close", (minRx + maxRx) / 2, (minRy + maxRy) / 2, intArrayOf(xx1, xy1, xx2, xy2)),
            reason = "煙火挑戰彈窗，點擊右上關閉",
        )
    }

    // --- 3b. Fruit Advance Card ("前進！" + apple basket + green >> on dimmed board) ---
    private fun detectFruitAdvanceCard(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (!isDimmedBackdrop(pixels, w, h, b)) return null
        val skyBlue = colorRatio(pixels, w, b.left + (b.width * 0.24).toInt(), (h * 0.20).toInt(),
            b.left + (b.width * 0.76).toInt(), (h * 0.29).toInt()) { p ->
            blue(p) > 205 && green(p) > 165 && red(p) < 160
        }
        val greenArrows = colorRatio(pixels, w, b.left + (b.width * 0.28).toInt(), (h * 0.59).toInt(),
            b.left + (b.width * 0.72).toInt(), (h * 0.72).toInt()) { p ->
            green(p) > 175 && green(p) - red(p) > 25 && green(p) - blue(p) > 60
        }
        val redApple = colorRatio(pixels, w, b.left + (b.width * 0.32).toInt(), (h * 0.33).toInt(),
            b.left + (b.width * 0.68).toInt(), (h * 0.58).toInt()) { p ->
            red(p) > 180 && green(p) < 130 && blue(p) < 130
        }
        val cardWhite = colorRatio(pixels, w, b.left + (b.width * 0.25).toInt(), (h * 0.56).toInt(),
            b.left + (b.width * 0.75).toInt(), (h * 0.72).toInt(), ::isWhite)
        if (skyBlue > 0.14 && greenArrows > 0.14 && redApple > 0.055 && cardWhite > 0.22) {
            val sx0 = b.left + (b.width * 0.84).toInt(); val sx1 = b.left + (b.width * 0.88).toInt()
            val sy0 = (h * 0.71).toInt(); val sy1 = (h * 0.76).toInt()
            val sideDark = colorRatio(pixels, w, sx0, sy0, sx1, sy1) { p -> maxOf(red(p), green(p), blue(p)) < 155 }
            if (sideDark >= 0.88) {
                return AutoDetection(
                    AutoScene.REWARD_CARD, 0.97,
                    NinjaAction("reward_card", (sx0 + sx1) / 2, (sy0 + sy1) / 2, intArrayOf(sx0, sy0, sx1, sy1)),
                    screenKey = "fruit_advance_card",
                    reason = "水果前進卡片，點擊右側空白處繼續",
                )
            }
        }
        return null
    }

    // --- 7. Fruit 3-Box Picker ("來培育水果囉！" green banner + green grass; excludes prank footer & main HUD) ---
    private fun detectFruitBoxPicker(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (isPrankFooter(pixels, w, h, b) || hasMainHud(pixels, w, h, b)) return null
        val bannerTop = colorRatio(pixels, w, b.left + (b.width * 0.22).toInt(), (h * 0.05).toInt(),
            b.left + (b.width * 0.78).toInt(), (h * 0.15).toInt()) { p ->
            green(p) > 165 && green(p) - red(p) > 20
        }
        val bannerAndroid = colorRatio(pixels, w, b.left + (b.width * 0.22).toInt(), (h * 0.13).toInt(),
            b.left + (b.width * 0.78).toInt(), (h * 0.23).toInt()) { p ->
            green(p) > 165 && green(p) - red(p) > 20
        }
        val greenGrass = colorRatio(pixels, w, b.left + (b.width * 0.10).toInt(), (h * 0.80).toInt(),
            b.left + (b.width * 0.90).toInt(), (h * 0.95).toInt()) { p ->
            green(p) > 140 && green(p) - red(p) > 15 && green(p) - blue(p) > 45
        }
        if (max(bannerTop, bannerAndroid) > 0.10 && greenGrass > 0.12) {
            val brownPill = colorRatio(pixels, w, b.left + (b.width * 0.33).toInt(), (h * 0.58).toInt(),
                b.left + (b.width * 0.67).toInt(), (h * 0.69).toInt()) { p ->
                red(p) in 91..164 && green(p) in 56..119 && blue(p) < 90
            }
            if (brownPill > 0.04) {
                val slots = arrayOf(0.08 to 0.34, 0.37 to 0.63, 0.66 to 0.92)
                for (yBand in arrayOf(0.71 to 0.85, 0.66 to 0.81)) {
                    val boxes = ArrayList<NinjaAction>(3)
                    for ((bx1, bx2) in slots) {
                        val px1 = b.left + (b.width * bx1).roundToInt()
                        val py1 = (h * yBand.first).roundToInt()
                        val px2 = b.left + (b.width * bx2).roundToInt()
                        val py2 = (h * yBand.second).roundToInt()
                        val tanBox = colorRatio(pixels, w, px1, py1, px2, py2) { p ->
                            red(p) > 185 && green(p) > 155 && blue(p) > 105 && red(p) - blue(p) > 25
                        }
                        val appleRed = colorRatio(pixels, w, px1, py1, px2, py2) { p ->
                            red(p) > 185 && green(p) < 110 && blue(p) < 100
                        }
                        if (tanBox > 0.32 && appleRed > 0.014) {
                            boxes += NinjaAction("fruit_box", (px1 + px2) / 2, (py1 + py2) / 2, intArrayOf(px1, py1, px2, py2))
                        }
                    }
                    if (boxes.size == 3) {
                        val choice = fruitBoxChoice?.takeIf { it in 0..2 }
                            ?: kotlin.random.Random.nextInt(3).also { fruitBoxChoice = it }
                        return AutoDetection(
                            AutoScene.FRUIT_BOX, 0.96,
                            action = boxes[choice],
                            candidates = boxes,
                            reason = "水果三選一箱子，點擊第 ${choice + 1} 個箱子",
                        )
                    }
                }
            }
            return AutoDetection(AutoScene.WAIT, 0.0, reason = "水果活動移動過場中，等待三個箱子出現")
        }
        return null
    }

    private fun isPrankFooter(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean {
        val fx0 = b.left + (b.width * 0.04).toInt(); val fx1 = b.right - (b.width * 0.04).toInt()
        val paleFooter = colorRatio(pixels, w, fx0, (h * 0.85).toInt(), fx1, (h * 0.93).toInt()) { p ->
            red(p) > 220 && green(p) > 210 && blue(p) > 170 && red(p) - blue(p) > 10
        } > 0.35
        val redFooter = colorRatio(pixels, w, fx0, (h * 0.90).toInt(), fx1, (h * 0.985).toInt()) { p ->
            red(p) > 150 && red(p) - green(p) > 60 && red(p) - blue(p) > 30
        } > 0.15
        return paleFooter && redFooter
    }

    // --- 4. Prank Building Yellow Glowing Rings (prank_vision port) ---
    private fun detectPrankRings(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val margin = max(4, (b.width * 0.025).toInt())
        val x0 = b.left + margin; val x1 = b.right - margin
        val y0 = (h * 0.24).toInt(); val y1 = (h * 0.88).toInt()
        if (x1 <= x0 || y1 <= y0) return null

        val isBright: (Int) -> Boolean = { p -> red(p) > 245 && green(p) > 225 }
        val isYellow: (Int) -> Boolean = { p -> red(p) > 245 && green(p) > 225 && blue(p) < 220 }

        val rings = ArrayList<Pair<NinjaAction, Double>>()
        for (c in components(pixels, w, x0, y0, x1, y1, isBright)) {
            val cw = c.width; val ch = c.height
            if (cw < b.width * 0.10 || cw > b.width * 0.26) continue
            if (ch < b.width * 0.10 || ch > b.width * 0.26) continue
            val aspect = cw.toDouble() / ch
            if (aspect < 0.82 || aspect > 1.22) continue

            val cx = (c.minX + c.maxX) / 2.0
            val cy = (c.minY + c.maxY) / 2.0
            val dists = ArrayList<Double>(c.area)
            val xs = ArrayList<Double>(c.area)
            val ys = ArrayList<Double>(c.area)
            val yellows = ArrayList<Boolean>(c.area)
            for (py in c.minY..c.maxY) {
                val rowOff = (y0 + py) * w + x0
                for (px in c.minX..c.maxX) {
                    val p = pixels[rowOff + px]
                    if (isBright(p)) {
                        val dx = px - cx; val dy = py - cy
                        dists += hypot(dx, dy)
                        xs += dx; ys += dy
                        yellows += isYellow(p)
                    }
                }
            }
            if (dists.size < 40) continue
            val sorted = dists.sorted()
            val radius = sorted[sorted.size / 2]
            if (radius < 10.0) continue
            val innerCount = dists.count { it < radius * 0.60 }
            val innerDensity = innerCount / (Math.PI * (radius * 0.60) * (radius * 0.60))
            if (innerDensity > 0.22) continue
            val p10 = sorted[(sorted.size * 0.10).toInt()]
            val p90 = sorted[(sorted.size * 0.90).toInt().coerceAtMost(sorted.lastIndex)]
            val spread = (p90 - p10) / radius
            if (spread > 0.28) continue

            val angleBins = BooleanArray(72)
            var annCount = 0; var yellowAnn = 0
            for (i in dists.indices) {
                if (abs(dists[i] - radius) <= radius * 0.15) {
                    annCount++
                    if (yellows[i]) yellowAnn++
                    val bin = (((atan2(ys[i], xs[i]) + Math.PI) * 72.0 / (2.0 * Math.PI)).toInt()) % 72
                    angleBins[(bin + 72) % 72] = true
                }
            }
            val coverage = angleBins.count { it } / 72.0
            if (coverage < 0.85) continue
            val yellowFrac = if (annCount == 0) 0.0 else yellowAnn.toDouble() / annCount
            if (yellowFrac < 0.15) continue

            val conf = min(0.99, 0.85 + 0.10 * coverage + 0.04 * yellowFrac)
            rings += NinjaAction(
                "yellow_ring",
                (x0 + cx).roundToInt(),
                (y0 + cy).roundToInt(),
                intArrayOf(x0 + c.minX, y0 + c.minY, x0 + c.maxX, y0 + c.maxY),
            ) to conf
        }

        // Check confirmed prank footer (cream "切換目標" bar + red strip beneath it, accounting for Android nav bar)
        val fx0 = b.left + (b.width * 0.04).toInt(); val fx1 = b.right - (b.width * 0.04).toInt()
        val paleFooter = colorRatio(pixels, w, fx0, (h * 0.85).toInt(), fx1, (h * 0.93).toInt()) { p ->
            red(p) > 220 && green(p) > 210 && blue(p) > 170 && red(p) - blue(p) > 10
        } > 0.40
        val redFooter = colorRatio(pixels, w, fx0, (h * 0.90).toInt(), fx1, (h * 0.985).toInt()) { p ->
            red(p) > 150 && red(p) - green(p) > 60 && red(p) - blue(p) > 30
        } > 0.18
        val confirmedFooter = paleFooter && redFooter

        // Port of prank_vision._fragmented_rings: detects rings that touch bright floors/gold borders
        // or have anti-aliasing gaps, using half-resolution circular annulus voting.
        if (confirmedFooter || rings.isEmpty()) {
            val fallback = detectFragmentedRings(pixels, w, h, b, x0, y0, x1, y1, confirmedFooter, yellowOutline = false)
            for (cand in fallback) {
                val (act, _) = cand
                val minDist = (b.width * 0.08).toInt()
                if (rings.none { hypot((act.x - it.first.x).toDouble(), (act.y - it.first.y).toDouble()) < minDist }) {
                    rings += cand
                }
            }
        }
        // Snow/bright-floor fallback using saturated yellow outline (matching prank_vision.py)
        if (rings.isEmpty()) {
            val coldScene = colorRatio(pixels, w, x0, y0, x1, y1) { p ->
                blue(p) > 170 && green(p) > 160 && red(p) < 235
            } > 0.30
            if (confirmedFooter || coldScene) {
                val fallbackYellow = detectFragmentedRings(pixels, w, h, b, x0, y0, x1, y1, confirmedFooter, yellowOutline = true)
                rings += fallbackYellow
            }
        }

        if (rings.isEmpty()) return null
        // Sort deterministically (top-to-bottom, left-to-right) so multi-ring shimmer never flips target between frames
        val ordered = rings.sortedWith(compareBy({ it.first.y / 40 }, { it.first.x }))
        val actions = ordered.map { it.first }
        val minConf = ordered.minOf { it.second }
        return AutoDetection(
            AutoScene.PRANK_BUILDING, minConf,
            action = actions.first(),
            candidates = actions,
            reason = "偵測到 ${actions.size} 個搗蛋黃圈目標",
        )
    }

    /**
     * Port of prank_vision._fragmented_rings: finds circular glowing yellow/white rings even when
     * they touch bright floors, golden carpet trim, or have anti-aliasing gaps.
     */
    private fun detectFragmentedRings(
        pixels: IntArray, w: Int, h: Int, b: GameColumnResult,
        x0: Int, y0: Int, x1: Int, y1: Int,
        confirmedFooter: Boolean, yellowOutline: Boolean,
    ): List<Pair<NinjaAction, Double>> {
        val rw = x1 - x0; val rh = y1 - y0
        if (rw < 60 || rh < 60) return emptyList()

        val bright = BooleanArray(rw * rh)
        val strict = BooleanArray(rw * rh)
        val yellow = BooleanArray(rw * rh)
        var brightCount = 0
        for (y in 0 until rh) {
            val rowOff = (y0 + y) * w + x0
            val dstOff = y * rw
            for (x in 0 until rw) {
                val p = pixels[rowOff + x]
                val r = red(p); val g = green(p); val bl = blue(p)
                val isB = r > 240 && g > 210 && (!yellowOutline || bl < 220)
                if (isB) {
                    bright[dstOff + x] = true
                    brightCount++
                    if (bl < 220) yellow[dstOff + x] = true
                    if (r > 245 && g > 225 && (!yellowOutline || bl < 220)) strict[dstOff + x] = true
                }
            }
        }
        if (brightCount < 48 || brightCount.toDouble() / (rw * rh) > 0.55) return emptyList()

        // Half-resolution 3x3 dilated search mask for fast circle voting
        val sw = (rw + 1) / 2; val sh = (rh + 1) / 2
        val search = BooleanArray(sw * sh)
        for (sy in 0 until sh) {
            val cy = sy * 2
            for (sx in 0 until sw) {
                val cx = sx * 2
                var hit = false
                loop@ for (dy in -1..1) {
                    val ny = cy + dy; if (ny !in 0 until rh) continue
                    val off = ny * rw
                    for (dx in -1..1) {
                        val nx = cx + dx; if (nx !in 0 until rw) continue
                        if (bright[off + nx]) { hit = true; break@loop }
                    }
                }
                search[sy * sw + sx] = hit
            }
        }

        val numAngles = 36
        val cosA = DoubleArray(numAngles) { kotlin.math.cos(it * 2.0 * Math.PI / numAngles) }
        val sinA = DoubleArray(numAngles) { kotlin.math.sin(it * 2.0 * Math.PI / numAngles) }
        val rMin = (b.width * 0.06).roundToInt().coerceAtLeast(22)
        val rMax = (b.width * 0.11).roundToInt().coerceAtLeast(rMin + 4)
        val minScoreRatio = if (yellowOutline) 0.80 else if (confirmedFooter) 0.86 else 0.92
        val found = ArrayList<Pair<NinjaAction, Double>>()

        var radius = rMin
        while (radius <= rMax) {
            val offsetSet = LinkedHashSet<Pair<Int, Int>>()
            for (k in 0 until numAngles) {
                offsetSet += Pair((cosA[k] * radius / 2.0).roundToInt(), (sinA[k] * radius / 2.0).roundToInt())
            }
            val ox = IntArray(offsetSet.size); val oy = IntArray(offsetSet.size)
            offsetSet.forEachIndexed { idx, (dx, dy) -> ox[idx] = dx; oy[idx] = dy }
            val threshold = kotlin.math.ceil(ox.size * minScoreRatio).toInt()
            val pad = (radius / 2) + 2

            val hits = ArrayList<Triple<Int, Int, Int>>() // (sx, sy, score)
            for (sy in pad until sh - pad) {
                for (sx in pad until sw - pad) {
                    var score = 0
                    for (k in ox.indices) {
                        if (search[(sy + oy[k]) * sw + (sx + ox[k])]) score++
                    }
                    if (score >= threshold) hits += Triple(sx, sy, score)
                }
            }
            hits.sortByDescending { it.third }
            val checkLimit = min(hits.size, 96)
            for (idx in 0 until checkLimit) {
                val (sx, sy, score) = hits[idx]
                val cx = sx * 2; val cy = sy * 2
                val absX = x0 + cx; val absY = y0 + cy
                if (found.any { hypot((absX - it.first.x).toDouble(), (absY - it.first.y).toDouble()) < radius }) continue
                val extent = kotlin.math.ceil(radius * 1.35).toInt()
                if (cx - extent < 0 || cy - extent < 0 || cx + extent >= rw || cy + extent >= rh) continue

                var innerStrict = 0; var innerBright = 0; var innerTotal = 0
                var outerBright = 0; var outerTotal = 0
                var annYellow = 0; var annTotal = 0
                val rIn = radius * 0.60
                val rOut1 = radius * 1.15; val rOut2 = radius * 1.35
                val rAnn1 = radius * 0.90; val rAnn2 = radius * 1.10
                for (dy in -extent..extent step 2) {
                    val rowOff = (cy + dy) * rw + cx
                    for (dx in -extent..extent step 2) {
                        val d = hypot(dx.toDouble(), dy.toDouble())
                        val pos = rowOff + dx
                        when {
                            d < rIn -> {
                                innerTotal++
                                if (strict[pos]) innerStrict++
                                if (bright[pos]) innerBright++
                            }
                            d in rOut1..rOut2 -> {
                                outerTotal++
                                if (bright[pos]) outerBright++
                            }
                            d in rAnn1..rAnn2 -> {
                                annTotal++
                                if (yellow[pos]) annYellow++
                            }
                        }
                    }
                }
                if (innerTotal == 0 || outerTotal == 0 || annTotal == 0) continue
                val innerDensity = innerStrict.toDouble() / innerTotal
                val softInner = innerBright.toDouble() / innerTotal
                val outerDensity = outerBright.toDouble() / outerTotal
                val yellowFrac = annYellow.toDouble() / annTotal
                if (innerDensity > (if (confirmedFooter) 0.78 else 0.55)) continue
                if (softInner > 0.88) continue
                if (outerDensity > (if (confirmedFooter) 0.45 else 0.22)) continue
                if (yellowFrac < 0.16) continue

                val coverage = score.toDouble() / ox.size
                val conf = min(0.98, 0.84 + 0.10 * coverage)
                found += NinjaAction(
                    "yellow_ring", absX, absY,
                    intArrayOf(absX - radius, absY - radius, absX + radius, absY + radius),
                ) to conf
            }
            radius += 2
        }
        return found
    }

    // --- 5. Special Lower-Center Controls (Purple Collection / Brown Dice) ---
    private fun detectSpecialCenterControl(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        // Never fire on the main board (gold AUTO shading can look brown if main HUD is visible)
        if (hasMainHud(pixels, w, h, b)) return null
        val x0 = b.left + (b.width * 0.24).toInt(); val x1 = b.left + (b.width * 0.76).toInt()
        val y0 = (h * 0.70).toInt(); val y1 = (h * 0.93).toInt()
        val specs = listOf(
            Triple(AutoScene.PURPLE_COLLECTION, "purple_collect", 1500 to 0.20),
            Triple(AutoScene.BROWN_DICE, "brown_die", 700 to 0.07),
        )
        for ((scene, label, thresholds) in specs) {
            val predicate: (Int) -> Boolean = if (scene == AutoScene.PURPLE_COLLECTION) {
                { p -> val r = red(p); val g = green(p); val bl = blue(p); r > 100 && bl > 120 && r - g > 25 && bl - g > 35 && bl > g * 1.35 }
            } else {
                { p -> val r = red(p); val g = green(p); val bl = blue(p); r in 81..189 && g in 51..139 && bl < 120 && r - g > 20 && g - bl > 5 }
            }
            val maxWFactor = if (scene == AutoScene.BROWN_DICE) 0.52 else 0.36
            val maxHFactor = if (scene == AutoScene.BROWN_DICE) 0.45 else 0.36
            for (c in components(pixels, w, x0, y0, x1, y1, predicate)) {
                if (c.area < thresholds.first) continue
                val cw = c.width; val ch = c.height
                if (cw < b.width * 0.12 || cw > b.width * maxWFactor || ch < b.width * 0.11 || ch > b.width * maxHFactor) continue
                val aspect = cw.toDouble() / ch
                val fill = c.area.toDouble() / (cw * ch)
                if (aspect < 0.65 || aspect > 1.55 || fill < thresholds.second) continue
                val cx = x0 + (c.minX + c.maxX) / 2
                val cy = y0 + (c.minY + c.maxY) / 2
                val relX = (cx - b.left).toDouble() / b.width
                val relY = cy.toDouble() / h
                if (relX !in 0.38..0.62 || relY !in 0.73..0.93) continue
                val pad = max(12, (b.width * 0.035).toInt())
                val roi = intArrayOf(max(b.left, x0 + c.minX - pad), max(0, y0 + c.minY - pad),
                    min(b.right, x0 + c.maxX + pad), min(h - 1, y0 + c.maxY + pad))
                return AutoDetection(scene, 0.90, NinjaAction(label, cx, cy, roi), reason = "偵測到${scene.displayName}")
            }
        }
        return null
    }

    // --- 7b. Jail Dice Screen (blue lower panel + dark central die) ---
    private fun detectJailDice(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (hasMainHud(pixels, w, h, b)) return null
        val bottomBlue = colorRatio(pixels, w, b.left + (b.width * 0.50).toInt(), (h * 0.80).toInt(),
            b.left + (b.width * 0.96).toInt(), (h * 0.96).toInt(), ::isBlueBtn)
        val bottomDark = colorRatio(pixels, w, b.left + (b.width * 0.35).toInt(), (h * 0.82).toInt(),
            b.left + (b.width * 0.65).toInt(), (h * 0.96).toInt()) { p -> red(p) < 90 && green(p) < 90 && blue(p) < 90 }
        val bottomOrange = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), (h * 0.80).toInt(),
            b.left + (b.width * 0.50).toInt(), (h * 0.96).toInt(), ::isOrange)
        val lowerWhite = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), (h * 0.64).toInt(),
            b.left + (b.width * 0.96).toInt(), (h * 0.96).toInt(), ::isWhite)
        if (bottomBlue <= 0.14 || bottomDark <= 0.06 || bottomOrange >= 0.055 || lowerWhite >= 0.12) return null
        val cx = b.left + (b.width * 0.50).roundToInt()
        val cy = (h * 0.80).roundToInt()
        return AutoDetection(
            AutoScene.JAIL_DICE, 0.92,
            NinjaAction("jail_die", cx, cy, intArrayOf(cx - 70, cy - 70, cx + 70, cy + 70)),
            reason = "監獄骰子畫面，點擊擲骰",
        )
    }

    // --- 8. Main Board GO Control (verified strict GO glyph + red circle + teal stamina footer -> hold to AUTO) ---
    private fun detectMainGo(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val x0 = b.left + (b.width * 0.32).toInt(); val x1 = b.left + (b.width * 0.68).toInt()
        val y0 = (h * 0.68).toInt(); val y1 = (h * 0.94).toInt()
        val isGoRed: (Int) -> Boolean = { p -> red(p) > 190 && green(p) < 135 && blue(p) < 110 }
        for (c in components(pixels, w, x0, y0, x1, y1, isGoRed)) {
            val cw = c.width; val ch = c.height
            if (cw <= b.width * 0.20 || cw >= b.width * 0.33) continue
            if (ch <= b.width * 0.19 || ch >= b.width * 0.33) continue
            val aspect = cw.toDouble() / ch
            if (aspect <= 0.80 || aspect >= 1.25 || c.area.toDouble() / (cw * ch) <= 0.35) continue
            val left = x0 + c.minX; val top = y0 + c.minY
            // Ensure button interior is predominantly red, not gold AUTO
            val btnGold = colorRatio(pixels, w, left, top, left + cw, top + ch) { p ->
                red(p) > 195 && green(p) in 150..225 && blue(p) < 115
            }
            if (btnGold > 0.10) continue
            if (!matchesKnownWord(pixels, w, left + (cw * 0.12).roundToInt(), top + (ch * 0.18).roundToInt(),
                    left + (cw * 0.88).roundToInt(), top + (ch * 0.64).roundToInt(),
                    listOf(WORD_MAIN_GO), minPrec = 0.90, minRec = 0.84)) continue
            val fy0 = top + ch + (b.width * 0.025).toInt()
            val fy1 = top + ch + (b.width * 0.105).toInt()
            val teal = colorRatio(pixels, w, b.left + (b.width * 0.36).toInt(), fy0, b.left + (b.width * 0.64).toInt(), fy1) { p ->
                val r = red(p); val g = green(p); val bl = blue(p); r < 100 && g > 145 && bl > 140 && abs(g - bl) < 55
            }
            if (teal < 0.18) continue
            return AutoDetection(
                AutoScene.MAIN_GO, 0.98,
                NinjaAction("go_hold", left + cw / 2, top + ch / 2, intArrayOf(left, top, left + cw, top + ch)),
                holdMs = 1600L,
                reason = "主畫面 GO 按鈕（長按啟動遊戲 AUTO）",
            )
        }
        return null
    }

    // --- 8b. Main Board AUTO Active Recognition (status display only; never taps center button) ---
    private fun detectMainAuto(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        if (!hasMainHud(pixels, w, h, b)) return null
        val x0 = b.left + (b.width * 0.36).toInt(); val x1 = b.left + (b.width * 0.64).toInt()
        val y0 = (h * 0.72).toInt(); val y1 = (h * 0.90).toInt()
        val strictGold = colorRatio(pixels, w, x0, y0, x1, y1) { p ->
            red(p) > 195 && green(p) in 150..225 && blue(p) < 115
        }
        val goRed = colorRatio(pixels, w, x0, y0, x1, y1) { p ->
            red(p) > 190 && green(p) < 135 && blue(p) < 110
        }
        if (strictGold < 0.14 || goRed > strictGold) return null
        return AutoDetection(AutoScene.MAIN_AUTO, 0.95, reason = "遊戲 AUTO 自動擲骰運作中")
    }

    // --- Payment / Store Guard (blocks board/prank heuristics when store/paid dialog covers screen) ---
    private fun isStoreOrPaymentDialog(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean {
        if (hasMainHud(pixels, w, h, b)) return false
        val centerPink = colorRatio(pixels, w, b.left + (b.width * 0.15).toInt(), (h * 0.30).toInt(),
            b.left + (b.width * 0.85).toInt(), (h * 0.88).toInt(), ::isPink)
        val bottomOrange = colorRatio(pixels, w, b.left + (b.width * 0.08).toInt(), (h * 0.78).toInt(),
            b.left + (b.width * 0.92).toInt(), (h * 0.94).toInt(), ::isOrange)
        val bottomBlue = colorRatio(pixels, w, b.left + (b.width * 0.08).toInt(), (h * 0.78).toInt(),
            b.left + (b.width * 0.92).toInt(), (h * 0.94).toInt(), ::isBlueBtn)
        // Store / checkout cards show heavy pink + orange/blue buy buttons without blind-box shelves
        val isStoreButtons = bottomOrange > 0.16 && bottomBlue > 0.05 && centerPink > 0.12 &&
            !hasGoldShelves(pixels, w, h, b) && !hasRedShelves(pixels, w, h, b)
        return isStoreButtons
    }

    private fun hasMainHud(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean {
        val bottomBlue = colorRatio(pixels, w, b.left + (b.width * 0.23).toInt(), (h * 0.84).toInt(),
            b.left + (b.width * 0.89).toInt(), (h * 0.96).toInt()) { p -> blue(p) > 130 && green(p) > 115 && red(p) < 95 }
        val autoGold = colorRatio(pixels, w, b.left + (b.width * 0.31).toInt(), (h * 0.76).toInt(),
            b.left + (b.width * 0.69).toInt(), (h * 0.95).toInt(), ::isOrange)
        val sideRed = colorRatio(pixels, w, b.left + (b.width * 0.02).toInt(), (h * 0.24).toInt(),
            b.left + (b.width * 0.22).toInt(), (h * 0.86).toInt(), ::isRed)
        val sideBlue = colorRatio(pixels, w, b.left + (b.width * 0.02).toInt(), (h * 0.24).toInt(),
            b.left + (b.width * 0.22).toInt(), (h * 0.86).toInt(), ::isBlueBtn)
        val sideOrange = colorRatio(pixels, w, b.left + (b.width * 0.78).toInt(), (h * 0.22).toInt(),
            b.left + (b.width * 0.99).toInt(), (h * 0.86).toInt(), ::isOrange)
        return (bottomBlue > 0.05 && autoGold > 0.03) || (sideRed + sideBlue + sideOrange) > 0.055
    }

    // --- 7. Blind Box Scene (gold/red shelves + unopened pink/gold boxes) ---
    private fun detectBlindBox(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): AutoDetection? {
        val pale = colorRatio(pixels, w, b.left + (b.width * 0.04).toInt(), (h * 0.28).toInt(),
            b.right - (b.width * 0.04).toInt(), (h * 0.62).toInt()) { p ->
            val r = red(p); val g = green(p); val bl = blue(p)
            r > 175 && g > 155 && bl > 110 && r - bl > 5 && r - g < 65 && g - bl < 85
        }
        if (pale <= 0.25) return null
        val redShelves = hasRedShelves(pixels, w, h, b)
        val goldShelves = hasGoldShelves(pixels, w, h, b)
        if (!goldShelves && !redShelves) return null

        // Check 3x3 collection board: if any row has 3 highlighted yellow cells, stop clicking boxes
        if (hasCompletedBlindBoxRow(pixels, w, h, b, redShelves)) {
            return AutoDetection(AutoScene.BLIND_BOX_COMPLETE, 1.0, reason = "盲盒已集滿 3 個連線，等待結算")
        }

        val top = (h * 0.52).toInt(); val bottom = (h * 0.99).toInt()
        val x0 = b.left + 8; val x1 = b.right - 8
        val boxPred: (Int) -> Boolean = if (redShelves) {
            { p -> isPink(p) || (red(p) > 185 && green(p) > 135 && blue(p) < 140 && red(p) - blue(p) > 65) }
        } else ::isPink

        val foundBoxes = ArrayList<NinjaAction>()
        for (c in components(pixels, w, x0, top, x1, bottom, boxPred)) {
            val cw = c.width; val ch = c.height
            if (cw < b.width * 0.16 || cw > b.width * 0.28 || ch < 95 || ch > 190) continue
            val aspect = cw.toDouble() / ch
            if (aspect < 0.48 || aspect > 1.25 || c.area.toDouble() / (cw * ch) < 0.18) continue
            val cx = x0 + (c.minX + c.maxX) / 2
            val cy = top + (c.minY + c.maxY) / 2
            if (cy >= h * 0.54 && cy <= h * 0.965) {
                foundBoxes += NinjaAction("blind_box", cx, cy, intArrayOf(x0 + c.minX, top + c.minY, x0 + c.maxX, top + c.maxY))
            }
        }
        if (foundBoxes.isNotEmpty()) {
            val ordered = foundBoxes.sortedWith(compareBy({ it.y / 60 }, { it.x }))
            return AutoDetection(
                AutoScene.BLIND_BOX, 0.90,
                action = ordered.first(),
                candidates = ordered,
                reason = "盲盒畫面，點擊未開啟盲盒（剩 ${ordered.size} 個）",
            )
        }
        return AutoDetection(AutoScene.BLIND_BOX_COMPLETE, 0.90, reason = "盲盒畫面中，暫無未開盲盒")
    }

    private fun hasCompletedBlindBoxRow(pixels: IntArray, w: Int, h: Int, b: GameColumnResult, redShelves: Boolean): Boolean {
        val rows = if (redShelves) {
            listOf(
                listOf(doubleArrayOf(0.135, 0.338, 0.255, 0.394), doubleArrayOf(0.280, 0.338, 0.400, 0.394), doubleArrayOf(0.425, 0.338, 0.545, 0.394)),
                listOf(doubleArrayOf(0.170, 0.407, 0.280, 0.459), doubleArrayOf(0.300, 0.407, 0.410, 0.459), doubleArrayOf(0.430, 0.407, 0.540, 0.459)),
                listOf(doubleArrayOf(0.215, 0.475, 0.310, 0.519), doubleArrayOf(0.330, 0.475, 0.425, 0.519), doubleArrayOf(0.445, 0.475, 0.540, 0.519)),
            )
        } else {
            listOf(
                listOf(doubleArrayOf(0.135, 0.300, 0.265, 0.375), doubleArrayOf(0.275, 0.300, 0.405, 0.375), doubleArrayOf(0.415, 0.300, 0.545, 0.375)),
                listOf(doubleArrayOf(0.165, 0.375, 0.285, 0.445), doubleArrayOf(0.300, 0.375, 0.420, 0.445), doubleArrayOf(0.425, 0.375, 0.550, 0.445)),
                listOf(doubleArrayOf(0.210, 0.440, 0.315, 0.505), doubleArrayOf(0.320, 0.440, 0.425, 0.505), doubleArrayOf(0.430, 0.440, 0.550, 0.505)),
            )
        }
        return rows.any { row ->
            row.all { cell ->
                val ratio = colorRatio(
                    pixels, w,
                    b.left + (b.width * cell[0]).toInt(), (h * cell[1]).toInt(),
                    b.left + (b.width * cell[2]).toInt(), (h * cell[3]).toInt(),
                ) { p -> red(p) > 220 && green(p) > 140 && blue(p) < 160 && red(p) - green(p) < 150 }
                ratio >= 0.20
            }
        }
    }

    private fun hasGoldShelves(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean {
        val x0 = b.left + (b.width * 0.03).toInt(); val x1 = b.right - (b.width * 0.03).toInt()
        val y0 = (h * 0.52).toInt(); val y1 = (h * 0.99).toInt()
        var streak = 0
        for (y in y0 until min(h, y1)) {
            var hit = 0; var total = 0
            for (x in x0 until min(w, x1)) {
                val p = pixels[y * w + x]
                val r = red(p); val g = green(p); val bl = blue(p)
                if (r > 190 && g > 130 && bl < 190 && r - bl > 40 && g - bl > 25 && r - g < 75) hit++
                total++
            }
            if (total > 0 && hit.toDouble() / total > 0.75) {
                if (++streak >= 8) return true
            } else streak = 0
        }
        return false
    }

    private fun hasRedShelves(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean {
        val x0 = b.left + 8; val x1 = b.right - 8
        val y0 = (h * 0.52).toInt(); val y1 = (h * 0.99).toInt()
        var bands = 0; var streak = 0
        for (y in y0 until min(h, y1)) {
            var hit = 0; var total = 0
            for (x in x0 until min(w, x1)) {
                val p = pixels[y * w + x]
                val r = red(p); val g = green(p); val bl = blue(p)
                if (r > 170 && r - g > 60 && g in 46..154 && bl < 130) hit++
                total++
            }
            if (total > 0 && hit.toDouble() / total > 0.75) {
                streak++
            } else {
                if (streak >= 8) bands++
                streak = 0
            }
        }
        if (streak >= 8) bands++
        return bands >= 3
    }

    // --- Shared helpers ---
    private fun sideDimRatio(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Double {
        val leftDark = colorRatio(pixels, w, b.left + (b.width * 0.025).toInt(), (h * 0.25).toInt(),
            b.left + (b.width * 0.14).toInt(), (h * 0.78).toInt()) { p -> maxOf(red(p), green(p), blue(p)) < 155 }
        val rightDark = colorRatio(pixels, w, b.left + (b.width * 0.86).toInt(), (h * 0.25).toInt(),
            b.left + (b.width * 0.975).toInt(), (h * 0.78).toInt()) { p -> maxOf(red(p), green(p), blue(p)) < 155 }
        return (leftDark + rightDark) / 2.0
    }

    private fun isDimmedBackdrop(pixels: IntArray, w: Int, h: Int, b: GameColumnResult): Boolean =
        sideDimRatio(pixels, w, h, b) > 0.65

    private fun matchesKnownWord(
        pixels: IntArray, w: Int, x0: Int, y0: Int, x1: Int, y1: Int,
        words: List<BooleanArray>, wine: Boolean = false,
        minPrec: Double = 0.84, minRec: Double = 0.78,
    ): Boolean {
        val left = x0.coerceAtLeast(0); val top = y0.coerceAtLeast(0)
        val right = x1.coerceAtMost(w); val bottom = y1.coerceAtMost(pixels.size / w)
        if (right <= left || bottom <= top) return false
        val rw = right - left; val rh = bottom - top
        val predicates: List<(Int) -> Boolean> = if (wine) {
            listOf { p -> red(p) in 56..139 && green(p) < 90 && blue(p) < 110 && red(p) - green(p) > 10 }
        } else {
            listOf(
                { p -> red(p) > 190 && green(p) > 190 && blue(p) > 190 },
                { p -> red(p) > 220 && green(p) > 220 && blue(p) > 220 },
                { p -> red(p) > 170 && green(p) > 170 && blue(p) > 170 },
            )
        }
        for (pred in predicates) {
            var minX = rw; var minY = rh; var maxX = -1; var maxY = -1; var count = 0
            val mask = BooleanArray(rw * rh)
            for (y in 0 until rh) {
                val off = (top + y) * w + left
                for (x in 0 until rw) {
                    if (pred(pixels[off + x])) {
                        mask[y * rw + x] = true
                        count++
                        if (x < minX) minX = x; if (x > maxX) maxX = x
                        if (y < minY) minY = y; if (y > maxY) maxY = y
                    }
                }
            }
            if (count < 30 || maxX - minX < 10 || maxY - minY < 6) continue
            val gw = maxX - minX + 1; val gh = maxY - minY + 1
            val norm = BooleanArray(64 * 20)
            var normSum = 0
            for (ny in 0 until 20) {
                val sy = minY + ((ny + 0.5) * gh / 20.0).toInt().coerceIn(0, gh - 1)
                for (nx in 0 until 64) {
                    val sx = minX + ((nx + 0.5) * gw / 64.0).toInt().coerceIn(0, gw - 1)
                    if (mask[sy * rw + sx]) { norm[ny * 64 + nx] = true; normSum++ }
                }
            }
            if (normSum == 0) continue
            val normExp = expand3x3(norm, 64, 20)
            for (ref in words) {
                val refExp = expand3x3(ref, 64, 20)
                var precHit = 0; var recHit = 0; var refSum = 0
                for (i in norm.indices) {
                    if (norm[i] && refExp[i]) precHit++
                    if (ref[i]) {
                        refSum++
                        if (normExp[i]) recHit++
                    }
                }
                val precision = precHit.toDouble() / normSum
                val recall = recHit.toDouble() / max(1, refSum)
                // Slight tolerance for Android Chrome font anti-aliasing while keeping layout checks strict
                if (precision >= minPrec && recall >= minRec) return true
            }
        }
        return false
    }

    private fun expand3x3(src: BooleanArray, w: Int, h: Int): BooleanArray {
        val out = BooleanArray(w * h)
        for (y in 0 until h) {
            for (x in 0 until w) {
                if (!src[y * w + x]) continue
                for (dy in -1..1) {
                    val ny = y + dy; if (ny !in 0 until h) continue
                    for (dx in -1..1) {
                        val nx = x + dx; if (nx !in 0 until w) continue
                        out[ny * w + nx] = true
                    }
                }
            }
        }
        return out
    }

    private data class Comp(val area: Int, val minX: Int, val minY: Int, val maxX: Int, val maxY: Int) {
        val width: Int get() = maxX - minX + 1
        val height: Int get() = maxY - minY + 1
    }

    private fun components(pixels: IntArray, w: Int, x0: Int, y0: Int, x1: Int, y1: Int, pred: (Int) -> Boolean): List<Comp> {
        val h = pixels.size / w
        val lx = x0.coerceIn(0, w); val rx = x1.coerceIn(0, w)
        val ty = y0.coerceIn(0, h); val by = y1.coerceIn(0, h)
        val rw = rx - lx; val rh = by - ty
        if (rw <= 0 || rh <= 0) return emptyList()
        val visited = BooleanArray(rw * rh)
        val queue = IntArray(rw * rh)
        val out = ArrayList<Comp>()
        for (start in visited.indices) {
            if (visited[start]) continue
            val sx = start % rw; val sy = start / rw
            if (!pred(pixels[(ty + sy) * w + lx + sx])) continue
            var head = 0; var tail = 0
            queue[tail++] = start; visited[start] = true
            var area = 0; var minX = rw; var minY = rh; var maxX = -1; var maxY = -1
            while (head < tail) {
                val p = queue[head++]
                val x = p % rw; val y = p / rw
                area++
                if (x < minX) minX = x; if (x > maxX) maxX = x
                if (y < minY) minY = y; if (y > maxY) maxY = y
                if (x > 0) {
                    val q = p - 1; if (!visited[q] && pred(pixels[(ty + y) * w + lx + x - 1])) { visited[q] = true; queue[tail++] = q }
                }
                if (x + 1 < rw) {
                    val q = p + 1; if (!visited[q] && pred(pixels[(ty + y) * w + lx + x + 1])) { visited[q] = true; queue[tail++] = q }
                }
                if (y > 0) {
                    val q = p - rw; if (!visited[q] && pred(pixels[(ty + y - 1) * w + lx + x])) { visited[q] = true; queue[tail++] = q }
                }
                if (y + 1 < rh) {
                    val q = p + rw; if (!visited[q] && pred(pixels[(ty + y + 1) * w + lx + x])) { visited[q] = true; queue[tail++] = q }
                }
            }
            out += Comp(area, minX, minY, maxX, maxY)
        }
        return out
    }

    private fun colorRatio(pixels: IntArray, w: Int, x0: Int, y0: Int, x1: Int, y1: Int, pred: (Int) -> Boolean): Double {
        val h = pixels.size / w
        val lx = x0.coerceIn(0, w); val rx = x1.coerceIn(0, w)
        val ty = y0.coerceIn(0, h); val by = y1.coerceIn(0, h)
        if (rx <= lx || by <= ty) return 0.0
        var hit = 0; var total = 0
        for (y in ty until by) {
            val off = y * w
            for (x in lx until rx) {
                if (pred(pixels[off + x])) hit++
                total++
            }
        }
        return if (total == 0) 0.0 else hit.toDouble() / total
    }

    private fun red(c: Int) = (c shr 16) and 0xff
    private fun green(c: Int) = (c shr 8) and 0xff
    private fun blue(c: Int) = c and 0xff
    private fun isBlueBtn(p: Int) = red(p) < 90 && green(p) > 160 && blue(p) > 210
    private fun isOrange(p: Int) = red(p) > 210 && green(p) in 81..189 && blue(p) < 130
    private fun isWhite(p: Int) = red(p) > 235 && green(p) > 235 && blue(p) > 235
    private fun isRed(p: Int) = red(p) > 190 && green(p) < 100 && blue(p) < 100
    private fun isCloseRed(p: Int) = red(p) > 165 && red(p) - green(p) > 65 && red(p) - blue(p) > 45 && green(p) < 150
    private fun isPink(p: Int) = red(p) > 185 && green(p) in 66..184 && blue(p) in 121..229

    companion object {
        private fun unpack64x20(hex: String): BooleanArray {
            val out = BooleanArray(64 * 20)
            for (i in 0 until hex.length / 2) {
                val byteVal = hex.substring(i * 2, i * 2 + 2).toInt(16)
                for (bit in 0 until 8) {
                    val idx = i * 8 + bit
                    if (idx < out.size) out[idx] = ((byteVal shr (7 - bit)) and 1) == 1
                }
            }
            return out
        }

        private val WORD_MAIN_GO = unpack64x20("003fff80001ffe0000fffff0007fff8003fffffc03fffff00ffc3ffc0ff80ff81fc003f01ff003fe3fc001e03fe003fe7f8000003fe001fe7f0000003fc000ffff0001f87f8000ffff01fffc7f8000ffff01fffc7f8000ffff8007f87f8000ffff8007f83f8000ff7fc007f83fc001fe7fe007f83fe003fe3fe007f81fe003fe1ff007f807f80ff807fe1ff003fffff001ffff00007fff80007ff800001ffc00")
        private val WORD_REWARD = unpack64x20("0406003ffc600000047c3030006000066c022032106000077c03003f9c600007043c000000fc0006043c000000fc00060c60c00000fc0006fc7ff0004c6400066420c0044c6400060418c0004c0400068401c0044c04000600010001e00400060020c00040040000fffff83ffc840000fffff00400840006fffff0040084000603c60040608400070f83e041ff040006fc00304003180000600000000c180000")
        private val WORD_FORWARD = unpack64x20("0801c030008000000c010008108000060c03000410600007fffff8003ffc00070000000470e000060000000470e000060000007fe08000067f801005fff800067f80100831e0000660801030208000067080107c3df000067f80103c3ff8000660801000208000006080100430e000007f8010043ffc00067f8010043ffc00060080100c000000078080100e000000068080f031ffff00000381e0003ffc0000")
        private val WORD_CLAIM_PAIR = unpack64x20("01800000000000000383fffc0fffc00003c3fff03fffe0000fe00f000f0ffffe1e780f0007033ffe7c38fff00703000efc18c03007ff1c0effe0c03007ff1c0e6fc0fff007031c0e0000fff007031c387ff8c03007ff06387ff8fff007ff07f80038c030070303f00060c030070303f00060fff0070f03f01fc0fff00fff03f00fc030003fff07f803c070e000033e3e01c3c03c0003fc0f0043801c00030006")
        private val WORD_CLAIM_SINGLE = unpack64x20("0381fff8000000000f87fff81fffe0000f801f801ffff0061fc00e000f879fff7c70fff00e071ffff039fff80f870c07f03980380fff1c07ffc180380fff1e0e0001fff80e070e0e000180380e070e0efff9fff80fff03b80079fff80f8f03f8007180380e0703f801f180380e0701f011c1fff80fbf01f01f8000007fff03f80f8060401fc70ffe0381f1f000079e0f01c7803800071c070007000800070000")
        private val WORD_CONFIRM = unpack64x20("000008000001e00000000e000001e000ffe7fffc0001f800fffffffc0fffffff1e1f783c0fffffff1c00f7c00c00000f1c03f7c00c7fffcf7c07fffc00ffffc07ffffff0007fffc07fff87c00001e000fdffc7c000e1e000f1c3fff000e1e000f1c3c7c000e1fff0f1c387c003e1fff071c3fff003f1e0001fc3c7c007fde0001fc3c7c0071fe0001c03fffc0f0fffff1003fffc3c01ffff0003c000080007fe")
        private val WORD_EXPRESSION = unpack64x20("000000000000083047bc33fe0180083065ac32763ffc09fe27bc32523ffc0c3007bc7bfe01800dfe24207bfe1ffc2ffeffbc33fc01802a302c1033fc01806bff613030607ffe480047fc30707ffe4800f1b07bfe06c00986f1b0718c0e4c09823ffc718c1c4c09fe3ffc33fc3c7c09fe333830606c3009fe761c33fe0cb809fe700833fe0f9c09825c0030600f8e090207fc60600c00080e0000000000000000")
    }
}
