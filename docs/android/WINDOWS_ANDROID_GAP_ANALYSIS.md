# Windows v0.1.59 與 Android 移植差距

檢查依據：Windows `app/` 實際程式與 README；Android `android/` 原始碼及本分支建置結果。這張表描述程式碼目前做得到什麼，不把預計功能當成完成。

狀態用語：**已實作**＝程式碼具備該功能；**已建置**＝APK 中包含該程式；**已實機驗證**＝有 Xiaomi Pad 5 測試證據；**部分完成**＝只完成一部分；**尚未完成**＝尚未移植；**尚未測試**＝目前沒有證據；**受阻**＝缺少必要裝置／資訊而無法判定。

| Windows v0.1.59 原功能 | Windows 證據 | Android 對應功能 | 移植狀態 | 缺漏／目前限制 |
|---|---|---|---|---|
| 草莓奶油控制台、開始／停止、F8 暫停 | `share_app.py` 提供開始、停止；`portable_controller.py` 管理停止與暫停 | Compose 分頁有總覽、設定精靈、有限 Auto、帳號、Ninja、紀錄與進階診斷；有限流程頁有開始／暫停／停止回呼 | 部分完成 | Ninja 啟動由使用者按鈕明確觸發；尚無 Auto 控制頁與快捷停止機制。 |
| 瀏覽器偵測 | `browser_registry.py` 支援 Chrome、Brave、Firefox、Edge 視窗 | BrowserManager 以 PackageManager 查兩個固定 package | 部分完成 | Android 只列 Chrome `com.android.chrome` 和 Edge `com.microsoft.emmx`；沒有任意瀏覽器發現。 |
| 啟動及確認瀏覽器前景 | Windows 以 Win32 視窗、焦點和遊戲視窗比對 | Android 啟動按鈕送出 Activity；AccessibilityService 回報前景套件；Multi 手動切換等待套件確認／10 秒逾時 | 部分完成 | 無障礙服務未啟用時不能確認；尚無實機證據，亦不保證網站登入或遊戲載入狀態。 |
| 遊戲畫面欄位定位 | `fast_detector.py` 依持續垂直邊緣、寬度及歧義檢查定位 | `GameColumnDetector.kt` 改寫候選邊界規則；使用者手動按鈕觸發 | 部分完成 | 只回報候選邊界，沒有做後續場景識別；尚未在 Xiaomi Pad 5 校準或驗證。 |
| 一般模式場景／操作辨識 | `fast_detector.py`、`event_screens.py`、`shinchan_auto.py`；Windows 說明列 26 種畫面、77 組局部數值樣本 | Auto 已有白名單獎勵領取子流程；其餘 Auto 場景無辨識器 | 部分完成 | GO/AUTO、盲盒、搗蛋黃圈、骰子、事件視窗及完整付款防護尚未移植。 |
| 已知事件視窗 | Windows 有局部畫面參考樣本及已確認按鈕 ROI（操作區） | 已轉入 Ninja wheel-start／running 參考模板；其他 Auto 事件仍未移植 | 部分完成 | Ninja 模板沒有在平板驗證；其他事件不會觸控。 |
| 安全白名單、畫面穩定確認 | `portable_controller.py` 的 `ALLOWED`、`allowed_action`、同場景連續確認和目標重辨識 | Auto 領取及 Ninja 開始／領取均核對原版標籤、ROI、雙幀座標穩定與手動啟動 | 部分完成 | Auto 其他操作白名單、畫面變更後續辨識及例外分支尚未移植；未知畫面停止觸控。 |
| 未知畫面等待、位置／畫面改變後重新確認 | Windows Controller 暫停待確認、等待新影格並檢查目標變化 | Android Ninja 目前對非白名單畫面安全停止；切換／恢復時撤銷舊 token 並要求重新累積畫面 | 部分完成 | Auto 的布局變更、後繼場景與復原規則仍未移植。 |
| 付款／購買防護 | Windows 有付款畫面辨識、防護條件及受限允許動作 | Android 領取子流程只接受精確藍色領取字形、獎勵版面及非分享側 ROI；沒有完整通用付款場景辨識 | 尚未完成 | GO／盲盒／事件等自動化在付款防護移植前不可啟用。 |
| Ninja 專用流程 | `ninja_app.py`、`NinjaDetector`、`NinjaFlow`；只處理確認的轉盤啟動與藍色領取等狀態 | Android 有本機 Ninja 畫面模板、領取字形、兩幀確認、狀態鎖存、15/30/60 秒重試，以及使用者啟動／暫停／停止 | 部分完成 | 已有離線狀態機測試；Xiaomi Pad 5 畫面模板、座標與手勢尚未實測。未知畫面會停止。 |
| Multi 多工作站輪替 | `MultiController` 管理獨立瀏覽器視窗/session、前景切換、未知畫面及恢復 | Android 有 A/B 固定 Chrome／Edge 帳號顯示、手動啟動、前景套件確認與逾時回報 | 部分完成 | 尚未輪替 Auto／Ninja 任務；目前沒有帳號獨立持久化任務狀態或自動排程。Android 不支援同一 App 兩個背景視窗模型的等價控制。 |
| 動作結果確認與重試節流 | Windows 對畫面差異、同一目標重新出現及重試間隔作確認 | Auto 領取每次啟動最多一次；Ninja 開始保留 15／30／60 秒重試，獎勵畫面有重複領取鎖存 | 部分完成 | 尚未用平板驗證遊戲是否接受手勢；Auto 完整動作後確認尚未移植。 |
| MediaProjection 螢幕擷取 | Windows 以 GDI／PrintWindow 擷取指定視窗，不是 Android 投影 | Android 由使用者同意後以前景服務擷取整個顯示畫面；已加入尺寸／方向變更時重設 VirtualDisplay 與 ImageReader | 部分完成 | Xiaomi Pad 5 的預覽、撤銷、重建 session 與方向變更均尚未測試；遊戲手勢僅在 Chrome／Edge 前景時放行。 |
| 觸控／滑鼠輸入 | Windows 使用實際滑鼠與鍵盤，且控制器檢查焦點與 ROI | Android AccessibilityService 有 App 測試區單次滑動，另有只接受 Ninja 白名單 ROI 的手勢入口；需使用者先按開始 | 部分完成 | 平板尚未授權／實測；手勢回呼成功不等於遊戲狀態已改變。 |
| 執行紀錄 | Windows `RotatingFileHandler` 寫入本機 JSONL | Android 只在記憶體顯示最多 30 筆 | 部分完成 | App 關閉後消失；無 crash log、持久診斷或匯出功能。 |
| 離線自我檢查 | Windows 有 `--self-test`、UI smoke 和辨識規則檢查 | Android 有 NinjaFlow／MultiTestManager JVM 單元測試與 Gradle 建置 | 部分完成 | 尚無辨識器合成畫面測試，也沒有 Xiaomi Pad 5 測試。 |
| Android APK | Windows 原始碼及分享 ZIP 是既有版本 | 本分支建置 `0.5.0-session-guard-alpha`、包名 `com.amber.shinchanhelper` | 已建置 | SHA-256 與 v2 簽章已核對；Alpha 不等於 Auto／Multi／Ninja 全功能完成，無實機安裝證據。 |

## 移植完成比例的白話說法

- **平台骨架：部分完成。** App 能建立、部分 Android API 程式存在，APK 已建置。
- **可手動使用的工具：部分完成。** 瀏覽器啟動要求、使用者授權畫面預覽、App 內單次滑動測試和一次候選邊界觀察有 UI／程式連結；尚未在指定平板驗證。
- **Windows 遊戲功能：部分移植中。** 已移植 Auto 的單次獎勵領取子流程、Ninja 畫面比對／狀態機及手動瀏覽器切換確認；Auto 其他場景、完整付款防護、Multi 任務輪替尚未完成。
- **實機品質：尚未測試。** 目前沒有 Xiaomi Pad 5 的安裝、閃退、前景切換、預覽或手勢結果紀錄。

## 後續實作順序

1. 完成 Auto 的原版辨識、付款防護、目標白名單、畫面再確認與停止／暫停。
2. 以無私人截圖的合成像素影格，補上各辨識器測試及拒絕未知／付款畫面的測試。
3. 補上 A/B 瀏覽器獨立狀態與手動遊戲任務交接；再評估是否加入有限次數的輪替排程。
4. 完整核對 Ninja 每個狀態轉換及 Auto 動作後的畫面變化。
5. 建置可安裝 APK 後，才請使用者在 Xiaomi Pad 5 先做不觸控的安裝／擷取／前景確認；遊戲手勢測試另外逐次取得使用者明確授權。

以上是後續方案，不代表這些功能已經開發或測試。
