"""Show a synthetic planning example without NX or a model client."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root/'tests'))
from test_box import fixture
from box_indexed import recognize
from planner import cutting_settings
from program import verify_milling_profile

if __name__ == '__main__':
    plan = recognize(*fixture())
    cutting_settings(plan)
    verify_milling_profile(plan)
    print(json.dumps(dict(synthetic=True, paths_generated=False, stock=plan['stock'],
                          steps=[dict(name=s['name'], tool_mm=s['diameter'], axis=s['vec'])
                                 for s in plan['steps']]), indent=2, ensure_ascii=False))
