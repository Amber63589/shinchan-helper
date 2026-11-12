# 小新小幫手

目前版本：**v0.1.59**（2026-11-10，草莓奶油控制室介面）

此儲存庫保留最新可用的 Helper 原始碼副本和 Windows x64 分享包。辨識參考以 26 種畫面、77 組局部數值樣本保存，不包含原始桌面截圖。

## 內容

- `app/`：分享用 Python 原始碼及必要資產。
- `releases/ShinchanHelper-0.1.59-win64/`：Windows x64 新版執行資料夾，執行 `ShinchanHelper.exe`。
- `releases/ShinchanHelper-0.1.59-win64.zip`：新版分享 ZIP，解壓後執行 `ShinchanHelper.exe`。
- `releases/ShinchanHelper-0.1.57-win64.zip`：保留舊版分享包。
- `releases/ShinchanHelper-0.1.56-win64-20261025.zip`：保留的舊版分享包。

新版使用原生 Tkinter 草莓奶油風格控制面板，顯示真實的四瀏覽器狀態、操作次數與效能資料；遊戲辨識與控制流程沿用原本版本。

`app/` 工作原始碼包含小新、小白、阿呆與風間的多工位控制室，以及四種瀏覽器的實際控制器快照。v0.1.59 更新控制室介面，並保留 v0.1.58 加入的禮包放棄確認辨識；本機原始碼與發行執行檔以同一版號封裝。

要預覽工作原始碼版，在 PowerShell 執行：

```powershell
Set-Location "C:\Users\qdew0\Documents\ChatGPT\小新自動玩\app"
& "$env:USERPROFILE\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" .\share_app.py
```

## 隱私與驗證

- 原始截圖、測試截圖、登入資料、瀏覽器資料、操作紀錄、建置暫存及重複解壓資料夾不在此儲存庫。
- 新版分享包 SHA256：`f47bfdd9ebfa411bd4a4375eb07776d5def113f8d23d46e350faaa047d3af6bd`
- 原始碼 UI smoke、Python 語法檢查及 ZIP CRC 通過；封裝 EXE 的離線自我檢查／UI smoke 被 Windows 應用程式控制原則以 WinError 4551 封鎖，詳見 build-manifest.json。
- 沒有操作實際遊戲，也沒有在其他電腦實測。
