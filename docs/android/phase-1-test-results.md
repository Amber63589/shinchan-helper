# Android Phase 1 測試結果

## 建置環境

- 日期：2026-11-14
- 開發機作業系統：Windows（repo 執行環境）
- JDK：Temurin 17.0.21（建置時指定）
- Android SDK：SDK Platform 35、Build Tools 35.0.0；Gradle Plugin 另安裝 Build Tools 34.0.0
- Gradle：8.9（外部下載的 Gradle 發行版；repo 未附 wrapper）
- Android Studio：已啟動；本次以命令列完成建置

## 早期離線建置（0.2.0-observation；已由下方 0.3.0 Alpha 取代）

- Gradle Sync：命令列 Gradle 建置成功（Gradle 8.9，ASCII 暫存副本）
- Debug APK：已產生；`android/app/build/outputs/apk/debug/app-debug.apk`（9,512,430 bytes）
- APK 套件／版本：`com.amber.shinchanhelper` / `0.2.0-observation`（versionCode 2）
- APK SHA-256：`7ECE092AB284785930D4B6FFFB1002C6E581BBD4A56615EBACAF75ED06C4B281`
- APK 簽章：`apksigner verify` 通過（v2；1 signer）
- 編譯：`assembleDebug` 成功（BUILD SUCCESSFUL；35 tasks）；Lint 未執行
- 靜態檢查：三個 Android XML 均可解析；Manifest 含 MediaProjection 前景服務權限／型別及 AccessibilityService 宣告；無障礙 XML 宣告 `canPerformGestures=true`；必要 package 與測試區標記存在；Android 新增目錄未包含圖片檔。
- Kotlin 編譯：通過。新增的候選遊戲欄位邊界辨識器只做手動觸發觀察，不送出遊戲手勢。建置使用 ASCII 暫存路徑副本，再將 APK 複製回 repository；暫存 APK 與交付 APK 雜湊相同。

## Android 原版移植增量

| 項目 | 結果 | 備註 |
|---|---|---|
| 原版遊戲欄位邊界規則 | 已完成第一個觀察版增量 | 僅報告候選邊界，不等於遊戲辨識，不會操作遊戲；尚未用 Xiaomi Pad 5 實測 |
| 原版遊戲場景與控制項辨識 | 未移植 | 需逐項改寫 Kotlin 辨識器並以測試影格驗證 |
| 原版一般模式／Ninja／Multi 控制流程 | 未移植 | Android 尚無遊戲自動化功能 |

## Xiaomi Pad 5 實機項目

| 測項 | 結果 | 備註 |
|---|---|---|
| T01–T13 | 未測試 | APK 已產生；尚未連接 Xiaomi Pad 5，需使用者安裝、登入及逐項操作 |

## 已知限制

- 尚未進行 Xiaomi Pad 5 實機驗證；離線建置成功不代表裝置功能已通過。
- 本 APK 是 Android 移植觀察版，不是可自動遊玩的版本。
- 瀏覽器 package 以標準 Android Chrome／Microsoft Edge ID 作候選，但需由實機 PackageManager 結果確認。
- 前景 App 事件需先由使用者啟用本 App AccessibilityService。
- T13 僅記錄前景 package 變化，不辨識遊戲或網頁畫面內容。
- MIUI 背景服務限制、MediaProjection 實機畫面與無障礙手勢行為尚未驗證。

## Android 完整移植增量（2026-11-14）

- 版本：`0.3.0-automation-alpha`（versionCode 3），包名 `com.amber.shinchanhelper`
- APK：`android/app/build/outputs/apk/debug/app-debug.apk`，9,577,104 bytes
- SHA-256：`0C5A8C20F17040B499715DBAF6C20DA014C1A7DC5F039C9708B035A040FF8E26`
- 建置：Gradle 8.9 `:app:testDebugUnitTest :app:assembleDebug` 成功；測試結果 7/7 通過；APK v2 簽章驗證通過（1 signer）；AAPT 顯示 minSdk 26、targetSdk 35。
- 本機環境警告：Android SDK 工具讀到較新 SDK XML schema 時顯示相容性警告，但本次建置與簽章檢查均成功。

### 已驗證的離線功能

| 項目 | 結果 | 測試證據／範圍 |
|---|---|---|
| Ninja 兩幀與重試流程 | PASS | `NinjaFlowTest`：需兩張穩定畫面；開始未消失時依 15／30／60 秒規則重試；狀態轉換清除重試期限。 |
| Ninja 過期動作與未知畫面 | PASS | `NinjaFlowTest`：暫停撤銷舊 token；未知畫面不產生操作計畫。 |
| Ninja 領取防重複 | PASS | `NinjaFlowTest`：WAIT_NEXT 期間同一領取目標不重複送出。 |
| Auto 領取雙幀與單次鎖 | PASS | `AutoClaimFlowTest`：同一藍色領取目標兩幀穩定才建立計畫；送出後不會重複建立計畫。 |
| Auto 非領取畫面／過期計畫 | PASS | `AutoClaimFlowTest`：其他場景及暫停前舊計畫不會授權觸控。 |
| Chrome／Edge 手動切換確認 | PASS | `MultiTestManagerTest`：只在預期 package 成為前景時回報成功。 |
| Multi 啟動失敗／逾時 | PASS | `MultiTestManagerTest`：啟動錯誤與 10 秒前景確認逾時都回報失敗。 |
| Ninja／Auto 領取畫面辨識器 | NOT TESTED | 模板資料已轉成 Android 私有 app assets；尚無自動合成影格單元測試或 Xiaomi Pad 5 實際畫面測試。 |
| 觸控及遊戲接受結果 | NOT TESTED | 未操作實際遊戲；沒有裝置連線。Accessibility 回呼也不能代替遊戲狀態改變證據。 |

### 功能完整度與實機項目

- Auto：已移植單次獎勵領取子流程，使用原版藍色按鈕字形／版面判斷及兩幀確認；GO、盲盒、搗蛋黃圈、骰子、其他事件及完整付款防護仍 **NOT IMPLEMENTED**。辨識畫面與觸控未實測。
- Ninja：程式已接上原版 wheel-start／ninja-running 參考圖、領取字形與版面檢查、連續畫面確認、狀態鎖存、使用者開始／暫停／停止和受限 Accessibility 手勢。實機辨識與觸控仍 **NOT TESTED**，不可視為可可靠實際遊玩。
- Multi：程式有人工 Chrome／Edge 啟動切換與前景 package 確認；自動任務輪替、帳號獨立執行設定與登入狀態確認仍 **NOT IMPLEMENTED**。
- Auto：GO/AUTO、盲盒、搗蛋黃圈、骰子、事件白名單與付款防護仍 **NOT IMPLEMENTED**。
- Xiaomi Pad 5 安裝、啟動、Android 13 MediaProjection、方向變更、無障礙授權、Ninja 手勢：**NOT TESTED**。開發機未發現可用的 ADB 裝置；不要將離線建置結果當成平板驗收。

## SDK 授權紀錄

- 使用者明確同意 Google Android SDK 授權條款後執行授權接受流程。
- SDK 工具回報 8 項授權中有 1 項未接受；本機 SDK licenses 目錄留下 7 個授權紀錄，其中包含本次建置不需要的元件授權紀錄。未安裝相應的額外 SDK 元件。
- 嘗試清理非必要授權紀錄時，操作遭系統自動審查拒絕；因此保留這些本機紀錄，未再嘗試刪除。

## 正式操作介面增量（2026-11-14）

- 版本：`0.4.0-userflow-alpha`（versionCode 4），包名 `com.amber.shinchanhelper`。
- APK：`android/app/build/outputs/apk/debug/app-debug.apk`（9,609,868 bytes）。
- SHA-256：`37149974983D738B5E11A08DB3BD579B3C41A281CA1DDBACC1D2EBC7E2A7A028`。
- Gradle：`:app:testDebugUnitTest :app:assembleDebug` 成功；Auto 2、Multi 2、Ninja 3 測試全數通過；APK v2 簽章驗證通過。
- 介面：總覽、初次設定、Auto、雙帳號、Ninja、操作紀錄、設定／進階診斷。一般操作不再呈現單頁堆疊工程控制台。
- 限制：Ninja／Auto 辨識器沒有合成影格驗證；沒有 Xiaomi Pad 5 連線，未實機測試登入、權限、瀏覽器前景或手勢。完整 Auto、付款防護和 Multi 任務輪替仍未完成。

## 瀏覽器帳號工作階段隔離（2026-11-14）

- 版本：`0.5.0-session-guard-alpha`（versionCode 5），套件 ID `com.amber.shinchanhelper`。
- 新增 `BrowserSessionGuard`：啟動 Auto／Ninja 時綁定當前已支援瀏覽器；流程觀察及手勢派送 callback 前均要求同一 package。切換至另一個瀏覽器、系統 App 或服務中斷時停止；停止清除綁定，暫停保留綁定供同一帳號繼續。
- 新增 2 項測試：Chrome 綁定拒絕 Edge／非瀏覽器；未支援 package／空值不能建立工作階段。
- Gradle `:app:testDebugUnitTest :app:assembleDebug`：BUILD SUCCESSFUL；Auto 2 + Multi 4 + Ninja 3 = **9/9 通過**。
- APK 大小 9,609,864 bytes；SHA-256 `14F9A9C94A6539F079A76BBE553EFF3F3D003BF4D261DF297605FD9EC86CDF1C`；v2 簽章驗證通過。
- 小米平板無 ADB 連線；本項目前只經離線單元測試，尚未實機測試。
