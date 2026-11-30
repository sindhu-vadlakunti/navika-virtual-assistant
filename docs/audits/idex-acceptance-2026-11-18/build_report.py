"""Build the 44-case acceptance review and a filterable workbook from audit evidence."""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
load = lambda name: json.loads((HERE / name).read_text(encoding='utf-8'))
cases = load('test-cases.json')
assessments = {row['id']:row for row in load('assessments.json')}
assert len(cases) == len(assessments) == 44
assert {r['id'] for r in cases} == set(range(1,45))

# Reconcile findings discovered after the initial per-case review.
assessments[44].update(status='GAP',
    verified='Release gate executed and failed: 92 fault-catalogue failure events plus two safety-routing failures remain in the corrected fixture. Direct production-catalogue reproduction classifies informational FSU/TXPS questions as corrective and returns maintenance/animation identity.',
    remaining='Do not accept TC-44. Correct leading informational versus corrective intent, preserve genuine compound repair requests, and rerun the complete catalogue/alias/safety gate. These failures are independent of the separate DRC/DRCU generated-answer defect.',
    evidence=['backend-tests-rechecks.xml','backend-tests-rechecks.log','routing-reproduction.json'])
assessments[20]['remaining'] = 'The deterministic release gate currently fails (92 catalogue failure events and two safety-routing failures). Correct that routing defect and execute approved known/unknown fault trials. Camera validation remains a declared marker/pen POC; do not claim radar-trained production recognition. Formal POC scope approval and representative camera cases were not supplied.'
assessments[42].update(status='GAP',
    verified='An isolated real import function accepted valid rows and reported invalid date, missing description and non-record rows. Two identical valid input rows were both imported, with no duplicate warning. The Logbook UI fixture suite passes.',
    remaining='Duplicate detection/reporting is not implemented in this bulk-import path. Agree whether identical records are duplicates or legitimate repeated events, then implement the approved warning/rejection/idempotency rule. Also witness actual template/header mapping at the HTTP upload boundary; the direct-function check does not certify the whole upload path.',
    evidence=['bulk-import-probe.json','test_logbook_page.cjs.log','../../../backend/logbook.py'])
def append_once(ident, key, note):
    if note not in assessments[ident][key]:
        assessments[ident][key] += note
append_once(31, 'remaining', ' Four targeted storage/history checks reproduce in a fresh fixture: unsafe-root expectation, approved guide-image preservation, company history after migration/rollback and company history after reset. These are unresolved regression/contract discrepancies; this audit did not demonstrate live operational data loss.')
append_once(17, 'verified', ' All 20 visual-guide test functions in the corrected fixture pass; the initial missing-catalogue fixture failures are superseded.')
assessments[39]['remaining'] = 'Several privileged-control tests cannot exercise their intended assertions because old AST fixtures omit current runtime/request dependencies and return setup errors or HTTP 500. Repair those fixtures and rerun authorized/unauthorized actions with identity/time/outcome evidence. Live ordinary-admin denial is confirmed. Append-mode logging is not tamper-proof; stronger immutability is only required if the approved design demands it.'
append_once(2, 'remaining', ' Two legacy home media URLs also return 404, although the current home screen remains visible through other assets.')
append_once(27, 'remaining', ' Company-history preservation checks also fail in isolated recovery rechecks; resolve that discrepancy before claiming complete archival recovery.')
(HERE/'assessments.json').write_text(json.dumps(list(assessments.values()),indent=2,ensure_ascii=False),encoding='utf-8')
for row in cases:
    row['module'] = row['module'].replace('Cybersecurit y','Cybersecurity').replace('Documentati on','Documentation')
    row['title'] = ' '.join(row['title'].split())
    row.update(assessments[row['id']])

def parse_suite(name):
    tree = ET.parse(HERE / name).getroot()
    functions = list(tree.iter('testcase'))
    result = {'artifact':name,'reported_suite':[x.attrib for x in tree.iter('testsuite')],
              'function_nodes':len(functions),'failure_events':0,'failed_functions':0,
              'suites':{},'failures':[]}
    grouped = defaultdict(lambda:{'functions':0,'failed_functions':0,'failure_events':0})
    for case in functions:
        group = case.get('classname','').split('.')[0]
        nodes = [*case.findall('failure'), *case.findall('error')]
        grouped[group]['functions'] += 1
        grouped[group]['failed_functions'] += bool(nodes)
        grouped[group]['failure_events'] += len(nodes)
        for error in nodes:
            result['failures'].append({'suite':group,'function':case.get('name'),
                'message':error.get('message',''),'trace':error.text or ''})
    result['suites'] = dict(grouped)
    result['failure_events'] = len(result['failures'])
    result['failed_functions'] = sum(v['failed_functions'] for v in grouped.values())
    return result

tests = {key:parse_suite(file) for key,file in [
    ('full','backend-tests.xml'),('corrected_routing_visual','backend-tests-rechecks.xml'),
    ('isolated_recovery','backend-tests-recovery-rechecks.xml')]}
(HERE/'test-results-summary.json').write_text(json.dumps(tests,indent=2),encoding='utf-8')
ui = load('browser-tests.json')
live = load('live-checks.json')
inventory = load('source-inventory.json')

findings = [
 ('P1','F01','TC-8,20,22,44','Informational questions invoke corrective routing',
  '92 catalogue and two safety-routing failure events in the corrected run; live-catalogue FSU/TXPS reproduction returns corrective mode and an animation identity.',
  'Fix the leading-intent/compound-intent distinction and rerun every catalogue name/alias and safety case.','routing-reproduction.json'),
 ('P1','F02','TC-8,9,10,11,20,22','Generated answer confuses DRC and DRCU',
  'The real DRC/PCR function question returned DRCU, SCP and Master/Slave Variac maintenance content. The corpus independently locates DRCU variac faults under TCU.',
  'Apply exact component/subsystem evidence constraints and unsupported-claim checks; validate independent approved DRC/DRCU questions and follow-ups.','live-checks.json'),
 ('P1','F03','TC-4,10','Answer citations do not open the exact source page',
  'work_answer.evidence_sources drops unit/page and source URL; the browser renders name labels. Some canonical answers have no sources at all.',
  'Carry document/revision/page/section and an authorized URL to the UI. Make citations actionable and verify approved answer/source pairs.','../../../backend/work_answer.py'),
 ('P1','F04','TC-2,12,19,21,26,38,43','Headset deployment blocked by missing ADB',
  'Gateway diagnostic_code=adb_bundle_missing; bundled adb.exe and an ADB PATH executable are absent; connected=false.',
  'Supply the approved offline Platform Tools bundle; connect the delivered Quest and run state, rendering, synchronization, cast and recording trials.','live-checks.json'),
 ('P1','F05','TC-17,18,19,22','Per-step visual coverage needs reconciliation',
  'Of 1,211 current guide steps, 718 resolve only to a machine, 301 to a machine/part, and 192 to a full action. This is server mapping, not measured headset rendering.',
  'Review each approved storyboard step. Map required parts/actions to actual APK assets and explicitly approve subsystem-only/text/proxy cases.','source-inventory.json'),
 ('P1','F06','TC-24','No complete measurement-input/stale-data workflow found',
  'Static specifications and narrative measurement fields exist; an authorized feed/import path with acquisition time, point identity and stale/disconnected state was not found.',
  'Define the authorized input and implement timestamp/unit/component/stale-state validation; no unapproved live probing.','../../../backend/subsystem_detail_service.py'),
 ('P1','F07','TC-28,29','Whole-application offline update and rollback not demonstrated',
  'Content/storage backup and APK installation are present. A versioned workstation/server update/rollback process was not evidenced. Reingestion reloads the router but does not visibly rebuild the retriever snapshot.',
  'Define signed-off offline knowledge and application release processes; verify applied content in retrieval and roll back a complete application version with records intact.','../../../backend/rag_server.py'),
 ('P1','F08','TC-27,30,31,32','Four storage/history regression discrepancies reproduce',
  'Fresh isolated rechecks fail unsafe-root expectations, approved guide-picture preservation, company history across migration/rollback, and company history after reset.',
  'Investigate implementation versus current intended contracts; repair either the behavior or demonstrably obsolete expectations and rerun. No live data-loss claim is made.','backend-tests-recovery-rechecks.log'),
 ('P1','F09','TC-6,7,14,20,22,23,37','Approved trial baselines and conditional scope approvals missing',
  'No approved speech corpus, question/answer/source set, command list, manual revision register or full acceptance thresholds were supplied. TC-14 and TC-28 contain explicit scope-approval conditions.',
  'Obtain SME-approved samples, expected results, witnesses and written scope approvals before formal scoring.','test-cases.json'),
 ('P2','F10','TC-42','Bulk import silently accepts repeated identical rows',
  'Two identical valid rows were both added. Three malformed rows were correctly skipped/reported.',
  'Agree a duplicate policy, expose duplicate feedback/idempotency, and test the actual spreadsheet upload and header mapping.','bulk-import-probe.json'),
 ('P2','F11','TC-3,39,40,41','Old test fixtures cannot validate several current routes',
  'AST fixture namespaces omit Request/runtime_security/threading dependencies; the Documents fixture does not model the current combined-library request. Corrected visual fixture checks pass.',
  'Repair test harness dependencies and data contracts, then rerun. Do not present these failures as confirmed production authorization or Documents-page failures.','backend-tests.log'),
 ('P2','F12','TC-2,4,23,32,34','Readiness, traceability and audit completeness need finishing',
  '/health remains ok while gateway is in error; two old media URLs return 404; manual revision/interval traceability is incomplete; several failure paths lack structured audit outcomes.',
  'Add composite readiness reporting, remove/repair obsolete asset requests, reconcile manual/task revisions and prove an agreed audit event matrix.','live-ui.json'),
]

def cell(value):
    return str(value).replace('|',' / ').replace('\n',' ')

lines = [
 '# NAVIKA UI and AI acceptance review',
 '',
 '**Assessment date:** 18 November 2026 (Asia/Kolkata). **Source:** `iDEX Radar Assistant Trials and Acceptance Criteria.pdf`, 9 pages, 44 cases.',
 '',
 '**Decision: do not claim complete UI/AI acceptance yet.** The portal and several local services work, but the fault-routing gate fails, a live answer confused components, source-page citations are incomplete, and the deployed headset path is blocked. Several criteria require approved data, external delivery records or physical Unity/radar trials.',
 '',
 'This is an engineering review of the supplied checkout and running instance, not contractual acceptance or an SME technical sign-off. “SOFTWARE VERIFIED” means the listed checks passed; it does not waive the remaining witness/baseline requirements. “GAP” is an observed defect or a missing required workflow. “PARTIAL” has implementation evidence but incomplete behavior/evidence. “TRIAL REQUIRED” and “EXTERNAL” are not claims that a feature is absent. “BLOCKED” identifies an integration trial this deployment cannot currently complete.',
 '',
 '## What was actually tested',
 '',
 '- Extracted and reconciled every TC-1 through TC-44, preserving the PDF page, steps, data and expected result in the workbook/JSON.',
 '- Ran 47 existing backend test files against disposable storage. Pytest reported **640 passed, 136 failed, 157 subtests passed** in about 12 minutes. The XML has 676 top-level testcase nodes; 136 failure events span 40 functions. Subtest accounting means these are not 136 distinct product defects.',
 '- Corrected an audit-fixture omission of root `parts.json`, then reran routing and visual suites: **94 failure events, 41 passed, 326 subtests passed**. All **20 visual-guide test functions passed** in this corrected run; the remaining 94 events are **92 catalogue-routing and two safety-routing failures**.',
 '- Reran four storage/history failures alone in a fresh fixture: **4 failed**. These require investigation and are not explained by test-order effects.',
 f'- Ran six existing browser fixture suites: **{sum(x["exit_code"]==0 for x in ui)} passed, {sum(x["exit_code"]!=0 for x in ui)} failed**. The Documents fixture timed out; the actual authenticated Documents page loads all 22 files.',
 '- Real headless Edge: sign-in, Home, Documents, Tools, Safety, Spares, Maintenance and logout work with no page JavaScript errors. Two old home-media requests return 404. Desktop screenshots were inspected; fixture Home checks also exercised 390–1920 px layouts.',
 '- Live API: valid/invalid authentication, 401/403 boundaries, same-origin protection and logout revocation; reference lists, schedule, subsystem detail and gateway diagnostics.',
 '- Four real informational AI requests in an audit-owned conversation, including a follow-up and unknown weather request; that conversation was removed using the normal API. No maintenance/fault query was submitted to create a test operational draft.',
 '- Real English/Hindi TTS returned non-empty, decodable MP3; human comprehension was not scored. Both saved phrases are synthetic speech-test text and are not approved electrical specifications.',
 '- Checked every one of the 22 document links; all respond, and all 21 PDFs have valid PDF headers. This does not establish complete readability, technical approval or revision applicability.',
 '- Ran an isolated valid/invalid/duplicate historical-import probe. Operational records, stock, settings and model/data content were preserved.',
 '',
 'Four existing files were excluded from the broad run: three import the production server, claim its worker and load AI models; one is the physical Quest cast E2E suite. See [run manifest](backend-test-run.json). No physical microphone-user corpus, headset movement/hand tracking, radar measurements, LAN/security architecture trial or printed/commercial handover was performed. Internet disconnection was not imposed on the user’s machine; local paths/offline settings are evidence, not a witnessed air-gap test.',
 '',
 '## Priority findings and closure actions',
 '',
 '| Priority / ID | Cases | Finding | Evidence / required closure |',
 '|---|---|---|---|',
]
for priority,ident,ids,title,evidence,action,artifact in findings:
    lines.append(f'| {priority} {ident} | {ids} | {cell(title)} | {cell(evidence)} **Close:** {cell(action)} [Evidence]({artifact}) |')
lines += [
 '',
 '## Current delivered configuration and limits',
 '',
 '| Item | Observed |', '|---|---|',
 '| Host | Windows 11; Python 3.13.4; NVIDIA GeForce RTX 5060 Ti, 16,311 MiB; driver 610.88 |',
 '| Backend | Loopback `127.0.0.1:8030`; /health ok; 12,381 chunks; 203 faults |',
 '| Models | Local Ollama radar model available; English/Hindi speech output works in the smoke check |',
 '| References | 11 subsystem entries; 22 documents; 215 spares; 38 recurring maintenance tasks |',
 '| Active visual catalogue | Legacy parts.json: 10 machines, 149 parts, 146 actions; generated component catalogue inactive |',
 '| Guide coverage | 203 guides, 1,211 steps: 192 full / 301 machine_part / 718 machine_only |',
 '| Headset path | Gateway running but state=error, adb_bundle_missing, connected=false |',
 '',
 'The guide match counts describe what the server can identify. They do not prove an installed Unity mesh, cue, animation or physical radar alignment. Subsystem-only instructions can be intentional; decide their acceptability against the approved storyboard.',
 '',
 '## Module-by-module case matrix',
 '',
 '| Module | Cases | Observed assessment counts |', '|---|---|---|',
]
groups = defaultdict(list)
for case in cases:
    groups[case['module']].append(case)
for module,rows in groups.items():
    counts = ', '.join(f'{k}: {v}' for k,v in Counter(r['status'] for r in rows).items())
    lines.append(f'| {module} | {", ".join("TC-"+str(r["id"]) for r in rows)} | {counts} |')
for module,rows in groups.items():
    lines += ['', '### ' + module, '']
    for row in rows:
        lines += [f'#### TC-{row["id"]}: {row["title"]}', '',
                  f'**{row["status"]} — {row["priority"]}.** PDF page {row["page"]}. Owner: {row["owner"]}.', '',
                  '**PDF expected result:** ' + ' '.join(row['expected_result'].split()), '',
                  '**Validated:** ' + row['verified'], '',
                  '**Not yet achieved / evidence still needed:** ' + row['remaining'], '',
                  '**Evidence:** ' + ', '.join(f'[{Path(p).name}]({p})' for p in row['evidence']) + '.', '']
lines += [
 '## Approval and specification clarifications', '',
 '- TC-14 permits the user-relative placement criterion to replace persistent physical anchoring **only if formally approved**. This review does not infer that approval.',
 '- TC-28 replaces private-cloud synchronization with offline/local updates **only after contractual scope approval**.',
 '- TC-20 explicitly distinguishes known text faults from approved camera POC validation. Marker/pen POC results cannot be labelled radar-trained CV.',
 '- TC-28 refers application update/rollback to TC-35, but TC-35 is warranty; TC-29 is the actual application-version-management case. Resolve this reference in the approved ATP.',
 '- The PDF supplies expected behavior but no complete numerical speech/latency/accuracy/casting thresholds. No percentage acceptance score has been invented.',
 '',
 '## Recommended work order', '',
 '1. Resolve the deterministic intent-routing failures and DRC/DRCU evidence confusion; rerun the catalogue/safety gate and an SME-reviewed component question suite.',
 '2. Add actionable revision/page citations and reconcile the source baseline, manuals, task intervals and approved component storyboard.',
 '3. Restore offline ADB deployment and run the shared Unity/headset synchronization, interaction, cast and record/replay trials.',
 '4. Investigate the four isolated storage/history discrepancies; repair obsolete test fixtures and establish a green reproducible software gate.',
 '5. Complete the measurement input/stale-state workflow, versioned application update/rollback and agreed import-duplicate/audit behavior.',
 '6. Execute approved human speech, maintenance, physical MR and integrated trials, then assemble version-matched delivery/training and contractual evidence.',
 '',
 '## Evidence index', '',
 '- [Filterable Excel matrix](acceptance-matrix.xlsx) — all 44 cases, original steps/data/results, ownership, assessment and actions; separate findings and test sheets.',
 '- [CSV matrix](acceptance-matrix.csv) and [machine-readable matrix](acceptance-matrix.json).',
 '- [Test failure review](test-failure-review.md) and [structured test results](test-results-summary.json).',
 '- [Live API/AI/TTS results](live-checks.json), [real browser results](live-ui.json), [fixture UI results](browser-tests.json), [screenshots](screenshots/).',
 '- [Source/mapping inventory](source-inventory.json), [document link checks](document-file-checks.json), [routing reproduction](routing-reproduction.json), [bulk-import probe](bulk-import-probe.json).',
 '- [Exact extracted PDF cases](test-cases.json) and [full extracted text](acceptance-criteria-extracted.txt).',
 '',
 f'Acceptance PDF SHA-256: `{inventory["pdf_sha256"]}`. Application source was reviewed, not changed to make tests pass. The earlier launcher/environment/password repair belongs to the preceding support task.',
]
(HERE/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
(HERE/'acceptance-matrix.json').write_text(json.dumps(cases,indent=2,ensure_ascii=False),encoding='utf-8')

columns = [('id','TC'),('page','PDF page'),('module','Module'),('title','Test case'),('status','Assessment'),
           ('priority','Priority'),('owner','Owner'),('verified','Validated'),('remaining','Gap / remaining evidence'),
           ('expected_result','PDF expected result'),('steps','PDF test steps'),('test_data','PDF test data'),('evidence','Evidence')]
def row_values(row):
    return ['; '.join(row[k]) if isinstance(row[k],list) else row[k] for k,_ in columns]
with (HERE/'acceptance-matrix.csv').open('w',encoding='utf-8-sig',newline='') as output:
    writer=csv.writer(output);writer.writerow([label for _,label in columns]);writer.writerows(row_values(row) for row in cases)

book=Workbook();sheet=book.active;sheet.title='44-case matrix'
sheet.append([label for _,label in columns])
for row in cases:sheet.append(row_values(row))
find=book.create_sheet('Priority findings');find.append(['Priority','ID','Cases','Finding','Observed evidence','Closure action','Artifact'])
for row in findings:find.append(row)
test=book.create_sheet('Test results');test.append(['Run','Suite','Functions','Failed functions','Failure events','Interpretation'])
for run,data in tests.items():
    for suite,counts in data['suites'].items():
        interpretation=''
        if suite.startswith('test_visual_guide') and run=='full':interpretation='Missing-catalogue fixture failures superseded by corrected recheck.'
        if suite in ('test_fault_catalog_routing','test_safety_routing'):interpretation='Intent-routing defects persist in corrected recheck.'
        test.append([run,suite,counts['functions'],counts['failed_functions'],counts['failure_events'],interpretation])
for ws in book:
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
    for c in ws[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='163B65');c.alignment=Alignment(wrap_text=True,vertical='top')
    ws.row_dimensions[1].height=32
    for r in ws.iter_rows(min_row=2):
        ws.row_dimensions[r[0].row].height=140 if ws==sheet else 85
        for c in r:c.alignment=Alignment(wrap_text=True,vertical='top')
    widths = [7,10,28,36,22,10,36,80,95,75,75,65,65] if ws==sheet else ([10,9,24,40,80,85,55] if ws==find else [30,44,12,18,18,85])
    for i,width in enumerate(widths,1):ws.column_dimensions[get_column_letter(i)].width=width
for index,row in enumerate(cases,2):
    color={'GAP':'FDE2DF','BLOCKED':'FDE2DF','PARTIAL':'FFF2CC','TRIAL REQUIRED':'E5EEF7','EXTERNAL':'E7E6E6','SOFTWARE VERIFIED':'D9EAD3'}[row['status']]
    sheet.cell(index,5).fill=PatternFill('solid',fgColor=color)
book.save(HERE/'acceptance-matrix.xlsx')

review=['# Backend and browser test failure review','','## Interpretation','','The initial run is preserved in full. Missing fixture data and obsolete test harnesses are not counted as confirmed live product failures. Corrected targeted rechecks are recorded separately; no source fixes were made.','','| Run | Function nodes | Failed functions | Failure events |','|---|---:|---:|---:|']
for run,data in tests.items():review.append(f'| {run} | {data["function_nodes"]} | {data["failed_functions"]} | {data["failure_events"]} |')
review += ['', 'The initial pytest summary reports 640 passed, 136 failed and 157 subtests passed. A unittest function can emit many failure nodes, so these numbers are not distinct product defects. The XML suite test-count includes subtest accounting; use the per-suite/function/event table for interpretation.', '',
           '## Triage', '',
           '- **Confirmed deterministic routing defect:** 92 catalogue-routing failure events plus two safety-routing failures persist in the corrected fixture and direct current-catalogue reproduction. Informational fault names are treated as work/repair intent.',
           '- **Corrected audit fixture:** root parts.json was omitted from the initial disposable legacy root. After adding it, all 20 visual-guide safety/diagnostics/service functions pass. Do not treat the initial 15 visual failure events as live mapping defects.',
           '- **Obsolete AST harnesses:** Request/runtime_security/threading and other current dependencies are absent from several extracted-route namespaces. NameError setup failures and several HTTP 500s therefore cannot establish production authorization failures. The real signed-in/unauthorized/logout boundaries were separately verified.',
           '- **Documents browser fixture:** its mocked /documents response does not populate the current combined-library path. Live authenticated page and all document links pass. Repair the fixture contract.',
           '- **Recovery/contract discrepancies:** all four targeted root/image/history checks fail independently. Investigate intended behavior versus current expectations. This review does not assert live data loss or a remotely exploitable path from those failures.',
           '- **TTS cache test:** compares two ScopedPath wrapper objects; live EN/HI synthesis succeeds. Check resolved cache paths/semantic equality before attributing this to audio-cache behavior.',
           '', '## Per-suite results', '', '| Run | Suite | Functions | Failed functions | Failure events |', '|---|---|---:|---:|---:|']
for run,data in tests.items():
    for suite,counts in data['suites'].items():review.append(f'| {run} | {suite} | {counts["functions"]} | {counts["failed_functions"]} | {counts["failure_events"]} |')
review += ['', '## Failing functions and representative messages', '']
for run,data in tests.items():
    review += ['### '+run, '']
    grouped=defaultdict(list)
    for failure in data['failures']:grouped[(failure['suite'],failure['function'])].append(failure)
    for (suite,function),failures in grouped.items():
        message=re.sub(r'\s+',' ',failures[0]['message'])[:380]
        review += [f'- `{suite}::{function}` — {len(failures)} event(s). {message}']
    review += ['']
(HERE/'test-failure-review.md').write_text('\n'.join(review)+'\n',encoding='utf-8')
print('Wrote report, 44-case JSON/CSV/XLSX matrix, findings and test-failure review.')
print('Assessment counts:',dict(Counter(r['status'] for r in cases)))
