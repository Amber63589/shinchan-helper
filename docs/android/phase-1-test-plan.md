# Android Phase 1 實機測試計畫

## 範圍與安全

目標為 Xiaomi Pad 5（Android 13、MIUI OS 1.0.6.0.TKXTWXM），Chrome 帳號 A、Edge 帳號 B。只驗證瀏覽器獨立啟動／狀態保留、系統畫面擷取授權、無障礙授權與本 App 測試區的一次手勢。不得開啟或操作實際遊戲。登入帳號由使用者親自在瀏覽器完成；本 App 不讀取任何登入資料。手勢僅在本 App 的「手勢測試區域」執行。

## 安裝前

1. Android Studio 開啟 repo 的 `android/`，完成 Gradle Sync 並建立 debug APK。
2. 平板開啟開發人員選項、USB 偵錯，連接時由使用者確認 RSA 提示。
3. 用 `adb devices` 確認平板顯示 `device`，再安裝 APK。
4. 啟動 App，記下顯示的型號、Android 版本、Chrome／Edge package 與安裝狀態。
5. 若系統要求通知權限，依使用者判斷決定；擷取服務會顯示持續通知。

## 測試步驟

每項記錄「通過／未通過／未測試」、實際觀察與時間。拒絕授權屬於有效的安全路徑測試，不等於功能授權通過。

| ID | 操作 | 通過條件 | 結果 |
|---|---|---|---|
| T01 | 查看 Chrome 安裝狀態與 package | 顯示實機 PackageManager 查詢結果 | 待實機 |
| T02 | 查看 Edge 安裝狀態與 package | 顯示實機 PackageManager 查詢結果 | 待實機 |
| T03 | 使用者自行開 Chrome 並登入帳號 A | Chrome 自己顯示登入完成；App 不接觸憑證 | 待使用者 |
| T04 | 使用者自行開 Edge 並登入帳號 B | Edge 自己顯示登入完成；App 不接觸憑證 | 待使用者 |
| T05 | 回 App 按「啟動 Chrome」 | Chrome 顯示於前景；若無障礙服務未開，前景欄可能無資料 | 待實機 |
| T06 | 回 App 按「啟動 Edge」 | Edge 顯示於前景 | 待實機 |
| T07 | 回 App 再按「啟動 Chrome」 | Chrome 回前景，完成 Chrome → Edge → Chrome | 待實機 |
| T08 | 按擷取測試並在 Android 系統對話框同意 | 顯示擷取中、解析度與非空即時預覽；通知可見 | 待實機 |
| T09 | 按停止，再次按擷取並重新同意 | 舊 session 清理，新 session 成功預覽 | 待實機 |
| T10 | 在系統擷取通知／隱私介面停止或拒絕新授權 | 狀態轉為停止／拒絕且預覽清空；可再次測試 | 待實機 |
| T11 | 手動開系統無障礙設定，啟用本 App 服務，再返回 | App 顯示已啟用；未啟用時手勢按鈕不可用 | 待使用者 |
| T12 | 在本 App 頁面按一次手勢測試 | 只在標記測試區派送一次，結果成功或明確失敗 | 待實機 |
| T13 | 開啟無障礙服務後手動按 Chrome → Edge → Chrome | package 事件更新前景欄且每次切換有紀錄；不進行畫面內容辨識 | 待實機 |

## ADB 輔助指令

```powershell
adb devices
adb install -r .\android\app\build\outputs\apk\debug\app-debug.apk
adb shell dumpsys package com.amber.shinchanhelper
adb logcat -c
adb logcat | Select-String -Pattern 'ShinchanHelper|MediaProjection|FATAL EXCEPTION'
```

移除測試 App（會刪除該 App 本機狀態）：

```powershell
adb uninstall com.amber.shinchanhelper
```

## 證據與隱私

不要提交登入畫面、遊戲畫面、Cookie、瀏覽器資料庫、平板完整截圖或含個人資料的 log。回報只需提供測項 ID、通過狀態、畫面中非私人狀態文字、解析度與錯誤訊息。若需截圖給開發者，先自行裁切並遮蔽帳號、通知與私人內容；未經另行同意，不保存或提交任何畫面擷取。
