# Shinchan Helper Android

Android 原生移植專案，套件 ID：`com.amber.shinchanhelper`。目前產物版本為 **0.5.0-session-guard-alpha (versionCode 5)**，提供總覽、設定精靈、Auto、雙帳號、Ninja、紀錄與進階診斷分頁；尚非 Auto／Multi／Ninja 完整移植版。新增了 Auto 單次領取子流程、Ninja 專用畫面辨識／狀態機與手動啟動的白名單手勢；Auto 其他流程與 Multi 遊戲任務輪替仍未完成，亦未在 Xiaomi Pad 5 實測。

## 下載 APK

可從 repo 根目錄 `releases/ShinchanHelper-Android-0.5.0-session-guard-alpha-debug.apk` 下載目前 Alpha 安裝檔。SHA-256：`14F9A9C94A6539F079A76BBE553EFF3F3D003BF4D261DF297605FD9EC86CDF1C`。這是 debug APK；尚未在 Xiaomi Pad 5 實測，功能限制請先讀「原版功能移植狀態」。

## 開發環境

- Android Studio（可用內建 JDK 與 Android SDK Manager）
- Android SDK Platform 35、Build Tools（由 Android Studio 安裝）
- Gradle 8.9 相容版本與 Android Gradle Plugin 8.7.3
- Android Studio 開啟此 `android/` 資料夾，等待 Gradle Sync，再執行 `app` 組態。

本機若只使用命令列，需先安裝 JDK 17、Android SDK Platform 35 與 Gradle 8.9，並設定 `JAVA_HOME`、`ANDROID_HOME`。本 repo 不含 Gradle Wrapper；Android Studio 會在首次 Sync 時下載所需 Gradle 發行版。

## 建置 APK

在 Android Studio 執行：`Build > Build APK(s)`。成功後 APK 預期位於：

`android/app/build/outputs/apk/debug/app-debug.apk`

或在工具齊備後從 repo 根目錄執行：

```powershell
Set-Location .\android
gradle assembleDebug
```

## Xiaomi Pad 5 安裝

先在平板啟用開發人員選項及 USB 偵錯，連接電腦並在平板確認 RSA 授權。確認連線後：

```powershell
adb devices
adb install -r .\android\app\build\outputs\apk\debug\app-debug.apk
```

使用 Android Studio 的 Run 按鈕也可安裝 debug APK。PackageManager 目前列出 Chrome `com.android.chrome` 與 Edge `com.microsoft.emmx` 作為候選，App 會在執行時檢查實際安裝狀態並顯示套件 ID。

## 隱私與安全界線

- 不讀取 Cookie、密碼、帳號資料或瀏覽器私人資料。
- MediaProjection 每次都由 Android 系統授權對話框明確授權，畫面只在 RAM 預覽，不寫檔。
- 擷取使用 `mediaProjection` Foreground Service 與持續通知；系統撤銷／使用者停止時釋放 VirtualDisplay、ImageReader、Surface 與 projection。
- AccessibilityService 必須由使用者到系統設定自行啟用。現階段只有本 App 開啟且「手勢測試區域」可見時，按鈕才派送一次短滑動；不對遊戲操作。
- Auto／Ninja 都不會在使用者按下對應開始按鈕前觸控。Auto 目前只辨識一次獎勵領取；Ninja 只允許開始／領取畫面。兩者都要求目標連續兩幀一致、MediaProjection 有效、無障礙服務連線且 Chrome／Edge 位於前景。未知畫面、服務中斷、暫停或停止時撤銷觸控許可。
- Auto 尚未完整移植，目前只具備單次獎勵領取子流程；不建立背景瀏覽器操作或無限 Multi 輪替。Multi 目前只提供手動切換及前景結果確認。
- 測試紀錄留在記憶體，離開程序即消失。

## 原版功能移植狀態

- 已移植但未實機驗證：Auto 單次獎勵領取；Ninja 開始／進行中模板、領取按鈕字形與版面規則、狀態鎖存及 15/30/60 秒重試；Chrome／Edge 手動切換前景確認。
- 尚未移植：Auto 其他一般場景（GO/AUTO、盲盒、搗蛋黃圈、骰子、事件處理）、完整付款防護、Multi 任務排程／帳號獨立執行狀態。
- 移植範圍和順序記錄於 [`../docs/android/porting-roadmap.md`](../docs/android/porting-roadmap.md)。
- Windows v0.1.59 對應表與限制記錄於 [`../docs/android/WINDOWS_ANDROID_GAP_ANALYSIS.md`](../docs/android/WINDOWS_ANDROID_GAP_ANALYSIS.md)。
- Windows `app/` 與 `releases/` 不作為 Android 執行程式，也不會被修改。

## 測試文件

請依 [`../docs/android/phase-1-test-plan.md`](../docs/android/phase-1-test-plan.md) 操作，並將實機結果填入 [`../docs/android/phase-1-test-results.md`](../docs/android/phase-1-test-results.md)。建置機器上的離線檢查不代表已完成 Xiaomi Pad 5 實機驗證。
