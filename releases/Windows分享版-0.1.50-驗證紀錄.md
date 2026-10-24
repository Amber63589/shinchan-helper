# Windows 分享版 v0.1.50 驗證紀錄

日期：2026-09-29

## 完成內容
- 由既有 `ShinchanHelper-0.1.50-local` 建立 Windows x64 EXE 分享包；朋友不需要 Python 或 Codex。
- 分享檔：`ShinchanHelper-0.1.50-win64.zip`，34,004,051 bytes（約 32.4 MiB）。
- 保留遊戲辨識、座標及操作邏輯；僅在新增分享副本將完整事件截圖改為局部辨識數值 NPZ，調整其讀取方式。
- 16 種畫面、48 組樣本逐項 `np.array_equal` 通過。分享包沒有完整事件截圖、個人操作紀錄或瀏覽器設定。

## 修改檔案
- 原始專案：無。
- 新增分享副本內 `event_screens.py`：從內附 NPZ 載入相同辨識資料。

## 新增檔案
- `../build_share_050.py`：封裝腳本，沿用現有打包工具、不安裝新套件。
- `../verify_share_050.py`：對分享副本執行既有回歸測試。
- `../verify_bundle_050.py`：ZIP、樣本及移動路徑啟動檢查。
- `ShinchanHelper-0.1.50-win64/` 與同名 ZIP；內附使用說明、授權及檔案雜湊清單。
- `../share-build-050/`：建置來源副本、建置紀錄及驗證報告，不需分享給朋友。

## 保持未修改
- `C:\Users\qdew0\Documents\自動玩\repairs\v0.1.50/` 原始程式及測試資料。
- `C:\Users\qdew0\Documents\自動玩\releases\ShinchanHelper-0.1.50-local/` 與原 ZIP。
- 封裝前逐檔比對原 ZIP，封裝後再次確認來源檔案內容未變。

## 驗證結果
- 執行 `verify_share_050.py`：254 項，253 通過、1 失敗、0 錯誤；耗時 553.730 秒。
- 失敗項目：`test_current_blind_box_detection_stays_below_200ms_cpu`；CPU 中位數 0.4375 秒，高於 0.20 秒門檻。與原版既有紀錄相同，未修改效能邏輯或放寬門檻。
- 封裝 EXE 自我檢查 7/7、介面檢查 12/12 通過。
- ZIP CRC 檢查通過；解壓後 1,066 個清單檔案 SHA256 全數一致。
- 最終 NPZ 與建置副本完全相同，16 個鍵、每組 3 個 `(32,64,3)` int16 樣本均符合。
- 從 EXE 內 PYZ 讀取編譯後事件模組，以解壓後的實際 `_internal` 資產路徑載入，48 組樣本與建置來源一致。
- 解壓到另一個含中文及空格的目錄，移除 Python/Tcl 環境變數、PATH 僅留 Windows System32，再執行 EXE 自我檢查及介面檢查均通過。
- 檢查過程未擷取桌面、未向實際遊戲送出操作。

ZIP SHA256：
```text
9e7c1219ea8775f8080ba046b28231031dac3213abb6b9771e9f5f025b32e7af
```

## 發現但未處理的問題
- 上述既有盲盒辨識效能測試失敗，未擴大本次封裝需求修改遊戲邏輯。
- EXE 未數位簽署，Windows 可能顯示安全提示。

## 尚未確認事項
- 尚未在朋友電腦或乾淨 Windows 虛擬機實測。
- 目標為 Windows 10／11 x64；未逐一實測作業系統版本，不宣稱支援 32 位元或原生 ARM。
- 未操作實際遊戲，離線測試不代表所有螢幕縮放及遊戲畫面都能正常操作。
- EXE 既有 self-test 本身不呼叫事件辨識；編譯模組資產讀取已另行驗證，完整 EXE 遊戲流程仍待實機確認。

## Amber 下一步
1. 只傳送 `ShinchanHelper-0.1.50-win64.zip` 給朋友。
2. 朋友選擇「全部解壓縮」，保留 `_internal`，雙擊 `ShinchanHelper.exe`。
3. 自行登入遊戲，確認版本 v0.1.50，再按「開始」。按「停止」或 ESC 停止。
