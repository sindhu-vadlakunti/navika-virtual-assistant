"""Validate historical row handling using only a disposable Logbook."""
import faulthandler
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / 'backend'))
import logbook

faulthandler.dump_traceback_later(45, exit=True)
valid = {'defect':'AUDIT synthetic connector fault', 'date_occurred':'2026-01-15',
         'cause':'Synthetic cause', 'action_taken':'Synthetic action', 'undertaken_by':'audit-fixture'}
rows = [valid, dict(valid), {'defect':'bad date','date_occurred':'not-a-date'},
        {'date_occurred':'2026-01-15'}, 'not a row']
with tempfile.TemporaryDirectory(prefix='navika-idex-import-') as folder:
    with patch.object(logbook, 'LOGBOOK_FILE', Path(folder) / 'logbook.json'):
        success, message, result = logbook.import_historical_defects(rows)
        saved = logbook.list_entries()
    output = {'success':success,'message':message,'added_count':len(result['added']),
              'skipped':result['skipped'], 'duplicate_input_rows':2,
              'duplicate_records_added':sum(e['defect'] == valid['defect'] for e in saved),
              'records':saved, 'finding':'Duplicate identical rows are accepted without a duplicate warning; invalid date/missing defect/non-dict are reported.'}
    (HERE / 'bulk-import-probe.json').write_text(json.dumps(output,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in output.items() if k!='records'},indent=2),flush=True)
faulthandler.cancel_dump_traceback_later()
