"""Run existing UI fixture tests; mutations are intercepted by each selected test."""
import json
import os
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
env = dict(os.environ, NAVIKA_PREVIEW_URL='http://127.0.0.1:8030',
           NAVIKA_BROWSER='msedge', NAVIKA_QA_DIR=str(HERE / 'screenshots'),
           NAVIKA_SHOTS=str(HERE / 'screenshots'))
(HERE / 'screenshots').mkdir(exist_ok=True)
scripts = ['test_assistant_answer.cjs', 'test_command_center.cjs',
           'test_documents_page.cjs', 'test_logbook_page.cjs',
           'test_maintenance_page.cjs', 'test_screen_cast_page.cjs']
results = []
for name in scripts:
    start = time.monotonic()
    try:
        result = subprocess.run(['node', str(ROOT / 'scripts' / name)], cwd=ROOT,
                                env=env, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=150)
        output = result.stdout + result.stderr
        code = result.returncode
    except subprocess.TimeoutExpired as error:
        output = 'TIMEOUT after 150 seconds\n' + str(error.stdout or '') + str(error.stderr or '')
        code = 124
    (HERE / (name + '.log')).write_text(output, encoding='utf-8')
    row = {'script': name, 'exit_code': code, 'seconds': round(time.monotonic()-start, 2),
           'evidence': 'UI fixture assertions; does not establish live API or headset acceptance.'}
    results.append(row)
    (HERE / 'browser-tests.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print(json.dumps(row), flush=True)
