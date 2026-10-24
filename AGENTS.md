# Repository Guidelines

## 專案位置與結構

本 Git 儲存庫尚未匯入程式，也沒有提交紀錄。既有程式位於 `C:\Users\qdew0\Documents\自動玩`；下列路徑均相對該目錄，不代表目前儲存庫已包含這些檔案。未經要求，不要搬移或複製整個專案。

- `repairs/v0.1.49/app/`：已驗證的版本原始碼與 `assets/` 辨識圖片。
- `portable_controller.py`：單一視窗操作與安全檢查；`multi_controller.py`：多瀏覽器協調。
- `fast_detector.py`、`event_screens.py`：畫面與活動辨識；`share_app.py`：桌面介面。
- `repairs/v0.1.49/tests/`：版本測試與 `fixtures/` 截圖；根目錄 `tests/`：沿用的回歸測試。
- `releases/`：版本化發行資料夾及 ZIP；保留歷史版本。

## 開發、測試與啟動

以下 PowerShell 範例使用既有 Python 環境，不需安裝套件：

```powershell
Set-Location 'C:\Users\qdew0\Documents\自動玩'
$pythonExe = "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
& $pythonExe -B repairs/v0.1.49/run_tests.py
& $pythonExe -B repairs/v0.1.49/run_tests.py test_promo49.py
& $pythonExe -B repairs/v0.1.49/app/share_app.py --ui-smoke repairs/v0.1.49/ui-smoke.json
```

依序執行完整測試、指定測試及不操作遊戲的介面檢查。測試會更新 JSON 報告；避免同時執行而互相覆蓋。先確認目標版本，再調整路徑。

本機啟動使用 `releases/ShinchanHelper-0.1.49-local/Start-ShinchanHelper.cmd`。發行包使用既有執行環境，並非獨立 EXE；打包後須逐檔核對來源及資產。

## 程式風格與命名

使用 Python，函式與變數採 `snake_case`、類別採 `PascalCase`。新模組使用四空白縮排；既有檔案沿用當地風格，不順手重排。未確認有統一格式化或 lint 設定，勿擅自新增工具或依賴。

## 測試要求

使用 `unittest`，檔名與方法以 `test_` 開頭。先以截圖或模擬桌面重現失敗，再修正必要邏輯，最後跑完整測試。涵蓋縮放、按鈕缺失、焦點切換及錯誤點位；不得只驗證點擊計數。離線測試不等於實機成功，回報須區分。

## 提交與 Pull Request

此儲存庫沒有可歸納的提交慣例。建議採簡短、單一目的訊息，例如 `fix: recognize promotion decline button`。PR 應列出需求、修改範圍、驗證命令與結果、未驗證事項；有 issue 時附連結，畫面變更附去識別化截圖。

## 安全與協作

保留原始截圖、紀錄及舊版；只在明確指定的版本修改。不得新增購買操作、盲目座標點擊或未授權的實際遊戲測試。不要提交帳號資料、私人桌面截圖或操作紀錄。面向 Amber 的說明使用繁體中文，先說結論，明列失敗與限制。
