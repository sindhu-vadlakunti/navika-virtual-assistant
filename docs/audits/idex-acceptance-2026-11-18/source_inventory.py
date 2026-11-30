"""Read current reference/configuration data without importing the application server."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
import parts_catalog
import visual_guide_service as guides
import storage_resolver as storage
import maintenance_schedule
import subsystem_walkthrough

faults = guides._load_faults()
report = {'pdf_sha256':hashlib.sha256((ROOT / 'iDEX Radar Assistant Trials and Acceptance Criteria.pdf').read_bytes()).hexdigest(),
          'python':sys.version, 'windows':platform.platform(), 'storage_mode':storage.state()['mode'],
          'faults':len(faults), 'catalog':parts_catalog.catalog_summary(),
          'catalog_path':str(parts_catalog.CATALOG_FILE), 'generated_catalog_active':parts_catalog.GENERATED_CATALOG_FILE.exists(),
          'guides':[], 'mapping_counts':{}, 'maintenance_tasks':len(maintenance_schedule._task_catalogue()),
          'recurrence_types':list(maintenance_schedule.FREQUENCY_LABELS),
          'adb_on_path':shutil.which('adb'), 'bundled_adb_exists':(ROOT / 'Tools/quest-gateway/bin/adb.exe').is_file(),
          'model_files':[{'path':str(p.relative_to(ROOT)),'bytes':p.stat().st_size} for p in (ROOT/'3D ASR 3D Models').glob('*.glb')]}
counts = Counter()
for fault in faults:
    guide = guides.get_guide(fault['fault_id'])
    if guide:
        steps = []
        for step in guide['steps']:
            counts[step.get('catalog_match','none')] += 1
            steps.append({k:step.get(k) for k in ('step_number','machine','part','catalog_match','component_id','component_source','guide_mode','animation_id')})
        report['guides'].append({'fault_id':fault['fault_id'],'subsystem':fault.get('subsystem'),'steps':steps})
report['guides_count'] = len(report['guides'])
report['mapping_counts'] = dict(counts)
report['guide_steps'] = sum(counts.values())
(HERE/'source-inventory.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k not in ('guides','model_files')},indent=2))
