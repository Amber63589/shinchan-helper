# Android 移植路線與目前進度

目標：在不改 Windows `app/` 與 `releases/` 的前提下，將 Windows v0.1.59 功能逐步改寫為 Android 原生 App。未經 Xiaomi Pad 5 驗證的項目不標成已驗收。

## 已有基礎

- PackageManager 瀏覽器檢查與啟動要求。
- MediaProjection 使用者同意、前景服務與記憶體預覽。
- AccessibilityService 使用者啟用、App 測試區單次手勢與受限遊戲手勢入口。
- Game column 候選邊界觀察。
- Auto 單次獎勵領取子流程。
- Ninja 參考畫面、有限狀態流程與雙幀確認。
- Multi 手動 Chrome／Edge 前景切換。
- 本輪正式分頁介面和初次設定精靈。

以上不代表已在平板驗證。

## 尚缺功能

1. 把 Windows Auto 各個辨識器和控制流程逐項轉為 Kotlin，包含付款／購買安全拒絕、盲盒、搗蛋黃圈、骰子、GO/AUTO 及已確認事件。
2. 為每個識別器建立不含私人畫面的合成影格測試：正向識別、未知畫面拒絕、付費區拒絕、畫面變更後撤銷計畫。
3. 建立可獨立測試的前景手勢安全閘，送出前重新確認 MediaProjection、前景套件、解析度、目標 ROI 和辨識時效。
4. 完成 Ninja 分類器合成影格測試，再經使用者授權於 Xiaomi Pad 5 逐項驗證非遊戲設定及受限測試流程。
5. Multi 需維持帳號 A/B 分離狀態；每次前景切換都必須重抓畫面並清除另一帳號辨識結果。再實作有限而可停止的輪替排程及錯誤復原。
6. 完成紀錄持久化／匯出前的隱私設計（只存必要診斷，不存畫面、Cookie、帳密）。

## 建議開發順序

1. 對目前 Ninja 和領取分類器先補純像素合成測試，確認來源樣本解碼與座標映射。
2. 先將 Windows `portable_controller.py` 的白名單／安全閘與 `event_screens.py`、`fast_detector.py` 規則逐狀態移植；付款 guard 優先於新增可操作場景。
3. 每一個 Auto 場景均先有正向與拒絕樣本測試，再接到明確使用者啟動的流程。
4. Ninja 狀態機對照 Windows `ninja_flow.py` 逐分支測試。
5. Multi 先有 A/B 獨立狀態及切換後失效前一帳號畫面證據，再加入有明確停止方式的前景輪替。
6. 離線測試和 APK 建置穩定後，才進入 Xiaomi Pad 5 的系統權限、瀏覽器前景與使用者授權測試。

不使用固定座標替代辨識；未知或疑似付費畫面必須停止。
