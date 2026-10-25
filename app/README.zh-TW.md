# 小新本機小幫手 v0.1.56 Windows 分享版

以目前 v0.1.56 本機版封裝，保留貓咪介面與遊戲操作邏輯。
目標系統為 Windows 10／11 x64（64 位元），不需要 Python、Codex 或 API Key。

## 朋友如何使用
1. 對 ZIP 按右鍵，選「全部解壓縮」，放在桌面或下載等可寫入資料夾。
2. 保留整個資料夾，尤其 _internal；不要只搬走 EXE，也不要直接在 ZIP 裡開啟。
3. 雙擊 ShinchanHelper.exe，確認標題 v0.1.56。已開著舊版時先停止並關閉舊版。
4. 使用自己的 Chrome、Brave、Firefox 或 Edge 登入遊戲，網頁縮放先設為 100%，視窗不要最小化。
5. 按「開始」後依畫面提示切回遊戲；按「停止」或 ESC 停止。

## 注意事項
- 不含朋友或原作者的登入資料、瀏覽器設定及操作紀錄。完整桌面截圖已轉為相同的局部辨識數值樣本。
- 保留原版貓咪圖片。操作會使用實際滑鼠，第一次請在旁觀察。
- 本機封裝及離線檢查不代表已在朋友電腦實測；不保證所有解析度、縮放與遊戲畫面均正常。
- 原版盲盒辨識 CPU 效能測試曾超過 200ms；此次不修改遊戲邏輯或效能門檻。
- EXE 未數位簽署，若 Windows 顯示安全提示，先核對檔案來源及提示，不要停用防毒。
- 個人紀錄在 %LOCALAPPDATA%\ShinchanHelper。分享本 ZIP 即可，不要另附個人紀錄。
- 不宣稱支援 32 位元 Windows 或原生 ARM。

## 離線檢查（不操作遊戲）
```powershell
.\ShinchanHelper.exe --self-test self-test.json
.\ShinchanHelper.exe --ui-smoke ui-smoke.json
```
會寫入指定報告；ok 為 true 表示該項檢查通過。
