"""Build a private-screenshot-free Windows bundle from the preserved 0.1.50 release."""
from pathlib import Path
import importlib.util
import json
import shutil
import sys
import tempfile
import zipfile
import numpy as np

PROJECT = Path(r'C:\Users\qdew0\Documents\自動玩')
WORK = Path(__file__).resolve().parent
BUILD = WORK / 'share-build-050'
BUILD.mkdir(exist_ok=True)
source = PROJECT / 'releases/ShinchanHelper-0.1.50-local/app'
original = {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob('*') if p.is_file()}
with zipfile.ZipFile(PROJECT / 'releases/ShinchanHelper-0.1.50-local.zip') as archive:
    for name, content in original.items():
        matches = [n for n in archive.namelist() if n.endswith('/app/' + name)]
        assert len(matches) == 1 and archive.read(matches[0]) == content, name
stage = Path(tempfile.mkdtemp(prefix='source-', dir=BUILD))
for p in source.glob('*.py'):
    shutil.copy2(p, stage / p.name)
(stage / 'assets').mkdir()
shutil.copy2(source / 'assets/shinchan-ui-clean.png', stage / 'assets/shinchan-ui-clean.png')
sys.path.insert(0, str(source))
import event_screens
refs = event_screens.references()
assert len(refs) == len(event_screens.SCREENS) == 16
np.savez_compressed(stage / 'assets/event-references.npz', **{k: np.stack(v) for k, v in refs.items()})
path = stage / 'event_screens.py'
code = path.read_text(encoding='utf-8')
start = code.index('@lru_cache(maxsize=1)')
end = code.index('\nclass EventDetector', start)
code = code[:start] + '''@lru_cache(maxsize=1)
def references():
 with np.load(Path(__file__).parent/'assets'/'event-references.npz', allow_pickle=False) as data:
  return {name: tuple(data[name]) for name in SCREENS if name in data}
''' + code[end:]
path.write_text(code, encoding='utf-8')
spec = importlib.util.spec_from_file_location('share_event_screens', path)
converted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(converted)
for name, samples in refs.items():
    for a, b in zip(samples, converted.references()[name]):
        assert np.array_equal(a, b), name
(stage / 'README.zh-TW.md').write_text('''# 小新本機小幫手 v0.1.50 Windows 分享版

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
- 紀錄儲存於 %LOCALAPPDATA%\\ShinchanHelper，請勿把個人紀錄另附給朋友。

## 離線檢查（不操作遊戲）
在此資料夾開啟終端機：
```powershell
.\\ShinchanHelper.exe --self-test self-test.json
.\\ShinchanHelper.exe --ui-smoke ui-smoke.json
```
報告 ok 為 true 代表該項檢查通過；不代表已驗證實際遊戲。
''', encoding='utf-8')
builder_code = (PROJECT / 'tools/build_share.py').read_text(encoding='utf-8')
old = 'str(ROOT / "assets" / "shinchan-ui-clean.png") + ";assets"'
assert builder_code.count(old) == 1
builder_code = builder_code.replace(old, 'str(ROOT / "assets") + ";assets"')
builder_path = BUILD / 'builder_050.py'
builder_path.write_text(builder_code, encoding='utf-8')
spec = importlib.util.spec_from_file_location('builder050', builder_path)
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
builder.ROOT = stage
builder.BUILD = BUILD
builder.RELEASES = WORK / 'releases'
builder.APP_VERSION = '0.1.50'
builder.RELEASE_NAME = 'ShinchanHelper-0.1.50-win64'
builder.SOURCE_FILES = tuple(p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file() and p.name != 'README.zh-TW.md')
tooling = PROJECT / '.share-build/tooling'
entries = json.loads((PROJECT / '.share-build/build-tools.json').read_text(encoding='utf-8'))['wheels']
for entry in entries:
    assert builder.sha256(PROJECT / '.share-build/wheels' / entry['filename']) == entry['sha256']
licenses = builder.prepare_licenses(tooling, entries)
notice = licenses / 'THIRD-PARTY-NOTICES.txt'
notice.write_text(notice.read_text(encoding='utf-8').replace('No third-party game graphics, account data, or browser profiles are included.', 'Game recognition reference arrays are included. No original desktop screenshots, account data, or browser profiles are included.'), encoding='utf-8')
(BUILD / 'stage-path.txt').write_text(str(stage), encoding='utf-8')
builder.build(tooling, licenses, entries)
assert original == {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob('*') if p.is_file()}
print('Original files unchanged; all 48 recognition arrays are identical.')
