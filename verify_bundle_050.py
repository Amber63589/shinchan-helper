"""Verify archive contents, relocated EXE startup and compiled recognition loader."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
import numpy as np

work = Path(__file__).resolve().parent
stage = Path((work / 'share-build-050/stage-path.txt').read_text(encoding='utf-8'))
archive_path = work / 'releases/ShinchanHelper-0.1.50-win64.zip'
relocated = Path(tempfile.mkdtemp(prefix='朋友 電腦-', dir=work / 'share-build-050'))
with zipfile.ZipFile(archive_path) as archive:
    assert archive.testzip() is None
    assert not any('codex-clipboard' in n or '/events41/' in n for n in archive.namelist())
    archive.extractall(relocated)
bundle = relocated / archive_path.stem
manifest = json.loads((bundle / 'build-manifest.json').read_text(encoding='utf-8'))
for entry in manifest['files']:
    data = (bundle / entry['path']).read_bytes()
    assert hashlib.sha256(data).hexdigest() == entry['sha256'], entry['path']
npz = bundle / '_internal/assets/event-references.npz'
assert npz.read_bytes() == (stage / 'assets/event-references.npz').read_bytes()
with np.load(npz, allow_pickle=False) as data:
    assert len(data.files) == 16
    assert all(data[k].shape == (3, 32, 64, 3) and data[k].dtype == np.int16 for k in data.files)
sys.path.insert(0, str(Path(r'C:\Users\qdew0\Documents\自動玩\.share-build\tooling')))
sys.path.insert(0, str(stage))
from PyInstaller.archive.readers import CArchiveReader
packed = CArchiveReader(str(bundle / 'ShinchanHelper.exe')).open_embedded_archive('PYZ.pyz')
namespace = {'__file__': str(bundle / '_internal/event_screens.py'), '__name__': 'bundle_event_screens'}
exec(packed.extract('event_screens'), namespace)
assert len(namespace['references']()) == 16
import event_screens
for name, refs in event_screens.references().items():
    assert all(np.array_equal(a, b) for a, b in zip(refs, namespace['references']()[name]))
env = os.environ.copy()
for key in ('PYTHONHOME', 'PYTHONPATH', 'TCL_LIBRARY', 'TK_LIBRARY'):
    env.pop(key, None)
env['PATH'] = str(Path(os.environ['SystemRoot']) / 'System32')
results = {}
for flag in ('--self-test', '--ui-smoke'):
    output = relocated / (flag[2:] + '.json')
    subprocess.run([str(bundle / 'ShinchanHelper.exe'), flag, str(output)], cwd=relocated, env=env, check=True, timeout=60)
    results[flag] = json.loads(output.read_text(encoding='utf-8'))
    assert results[flag]['ok']
report = {'ok': True, 'manifest_files_verified': len(manifest['files']),
          'reference_arrays_verified': 48, 'compiled_reference_loader_verified': True,
          'relocated_without_python_path': results,
          'zip_sha256': hashlib.sha256(archive_path.read_bytes()).hexdigest()}
(work / 'share-build-050/bundle-verification.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print('ZIP hashes, compiled references, relocated EXE self-test and UI smoke passed.')
