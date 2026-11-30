"""Run existing tests against disposable storage, never operational NAVIKA data."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
scratch = Path(tempfile.mkdtemp(prefix='navika-idex-audit-'))
legacy = scratch / 'legacy'
(legacy / 'data').mkdir(parents=True)
for source in (ROOT / 'data').glob('*.json'):
    if source.name in {'users.json', 'logbook.json', 'site_settings.json',
                       'visual_transport.json', 'visual_guide_sessions.json',
                       'validation_sessions.json', 'company_conversations.json'}:
        continue
    shutil.copy2(source, legacy / 'data' / source.name)
shutil.copy2(ROOT / 'parts.json', legacy / 'parts.json')
for source in (ROOT / 'data' / 'Processed_Dataset').rglob('*.json'):
    target = legacy / 'data' / 'Processed_Dataset' / source.relative_to(ROOT / 'data' / 'Processed_Dataset')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
env = dict(os.environ, NAVIKA_LEGACY_ROOT=str(legacy),
           NAVIKA_DATA_ROOT=str(scratch / 'managed'),
           YOLO_CONFIG_DIR=str(scratch / 'ultralytics'),
           PYTHONIOENCODING='utf-8', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
excluded = {
    'test_runtime_tts_api.py': 'Imports production rag_server, claims a backend worker and loads AI models.',
    'test_visual_guide_identity.py': 'Imports production rag_server, claims a backend worker and loads AI models.',
    'test_visual_guide_resolution.py': 'Imports production rag_server, claims a backend worker and loads AI models.',
    'test_quest_cast_e2e.py': 'Requires a connected physical Quest and real recording workflow.',
}
files = sorted(p for p in (ROOT / 'backend').glob('test_*.py') if p.name not in excluded)
suffix = ''
if '--recheck' in sys.argv:
    selected = {'test_visual_guide_animation_safety.py', 'test_visual_guide_diagnostics.py',
                'test_visual_guide_service.py', 'test_fault_catalog_routing.py',
                'test_safety_routing.py'}
    files = [p for p in files if p.name in selected]
    suffix = '-rechecks'
if '--recovery-recheck' in sys.argv:
    files = [
        str(ROOT / 'backend' / 'test_phase2_platform.py') + '::test_bad_root_and_immutable_defaults',
        str(ROOT / 'backend' / 'test_phase2_platform.py') + '::test_approved_guide_audio_and_pictures_survive_new_deployment',
        str(ROOT / 'backend' / 'test_phase2_remediation.py') + '::test_company_conversations_survive_migration_reset_and_rollback',
        str(ROOT / 'backend' / 'test_phase2_remediation.py') + '::test_company_history_http_after_reset',
    ]
    suffix = '-recovery-rechecks'
command = [sys.executable, '-m', 'pytest', *map(str, files), '-q', '--tb=short',
           '--durations=15', '--junitxml=' + str(HERE / ('backend-tests' + suffix + '.xml'))]
manifest = {'scratch': str(scratch), 'excluded': excluded,
            'files': [str(p) for p in files], 'command': command,
            'note': 'Existing tests; mock and fixture coverage is not physical/SME acceptance.'}
(HERE / ('backend-test-run' + suffix + '.json')).write_text(json.dumps(manifest, indent=2), encoding='utf-8')
with (HERE / ('backend-tests' + suffix + '.log')).open('w', encoding='utf-8') as output:
    result = subprocess.run(command, cwd=ROOT / 'backend', env=env, stdout=output, stderr=subprocess.STDOUT)
print('Exit code:', result.returncode, flush=True)
print('Log:', HERE / ('backend-tests' + suffix + '.log'), flush=True)
print('Disposable storage:', scratch, flush=True)
raise SystemExit(result.returncode)
