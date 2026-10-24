# 小新本機小幫手 v0.1.50 Windows 分享版

適用 Windows 10／11 64 位元（x64）。不需要安裝 Python、Codex 或提供 API Key。
尚未在朋友電腦實測；不宣稱支援 Windows 32 位元或原生 ARM。

## 使用步驟
1. 將 ZIP「全部解壓縮」到桌面或下載資料夾。
2. 保留整個資料夾及 _internal，不要只搬走 EXE，也不要在 ZIP 裡直接執行。
3. 關閉舊版小幫手，使用 Chrome、Brave、Firefox 或 Edge 自行登入遊戲，網頁縮放先設 100%，遊戲視窗不要最小化。
4. 雙擊 ShinchanHelper.exe，確認視窗標題 v0.1.50，按「開始」後依介面提示切回遊戲。
5. 按「停止」或 ESC 停止。首次使用請在旁確認辨識及操作結果。

## 注意事項
- 分享整份 ZIP 即可，無須提供帳號、密碼或個人操作紀錄。
- 保留 v0.1.50 的遊戲邏輯；完整原始截圖已換成完全相同的局部辨識數值樣本。
- EXE 未數位簽署。若 Windows 阻擋，先確認檔案來源及提示內容，請勿停用防毒。
- 操作會使用滑鼠；不同螢幕縮放、電腦效能及遊戲畫面仍需實機確認。
- 原版測試曾出現盲盒辨識 CPU 時間超過 200ms，分享封裝沒有修改效能邏輯。
- 紀錄儲存於 %LOCALAPPDATA%\ShinchanHelper，請勿把個人紀錄另附給朋友。

## 離線檢查（不操作遊戲）
在此資料夾開啟終端機：
```powershell
.\ShinchanHelper.exe --self-test self-test.json
.\ShinchanHelper.exe --ui-smoke ui-smoke.json
```
報告 ok 為 true 代表該項檢查通過；不代表已驗證實際遊戲。
