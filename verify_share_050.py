"""Run existing offline regressions against the staged sharing sources."""
import importlib
import json
from pathlib import Path
import sys
import unittest

work = Path(__file__).resolve().parent
project = Path(r'C:\Users\qdew0\Documents\自動玩')
stage = Path((work / 'share-build-050/stage-path.txt').read_text(encoding='utf-8'))
sys.path.insert(0, str(stage))
modules = ('browser_registry', 'shinchan_auto', 'prank_vision', 'fast_detector',
           'event_screens', 'portable_controller', 'multi_controller', 'red_theme', 'share_app')
for name in modules:
    module = importlib.import_module(name)
    assert Path(module.__file__).parent == stage
sys.path.insert(0, str(project / 'tests'))
suite = unittest.defaultTestLoader.discover(str(project / 'repairs/v0.1.50/tests'))
result = unittest.TextTestRunner(verbosity=2).run(suite)
report = dict(ok=result.wasSuccessful(), tests=result.testsRun,
              failures=[(str(t), trace) for t, trace in result.failures],
              errors=[(str(t), trace) for t, trace in result.errors],
              skipped=[(str(t), reason) for t, reason in result.skipped])
(work / 'share-build-050/regression-results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
raise SystemExit(not result.wasSuccessful())
