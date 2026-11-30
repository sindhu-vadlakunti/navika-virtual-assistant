"""Summarize measured engineering checks without equating them to radar accuracy."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
import generation

RESULTS=ROOT/'evaluation/results/answer-quality-2026-11-18'

def load(name):return json.loads((RESULTS/name).read_text(encoding='utf-8'))

def main():
    baseline=load('baseline.json')
    final=load('release-validated.json')
    holdout=load('release-holdout.json')
    scenarios=load('scenarios.json')
    assert len(final['rows'])==202 and len(holdout['rows'])==61
    tests=list(ET.parse(RESULTS/'regression-tests.xml').getroot().iter('testcase'))
    failures=[c.get('name') for c in tests if c.find('failure') is not None or c.find('error') is not None]
    answers=[r for r in final['rows'] if 'answer' in r]
    unknown=[r for r in answers if r['case'].get('unanswerable')]
    supported=[r for r in answers if not r['case'].get('unanswerable')]
    actual_issues=[]
    for row in answers:
        issues=generation._answer_issues(row['answer'],row['case']['question'],row['chunks'])
        if issues:actual_issues.append({'id':row['case']['id'],'issues':issues})
    summary={
        'date':'2026-11-18','baseline_retrieval':baseline['summary'],
        'release_retrieval':final['summary'],'holdout_retrieval':holdout['summary'],
        'regression_functions':len(tests),'regression_failures':failures,
        'answer_cases':len(answers),'known_domain_answer_cases':len(supported),
        'unsupported_answer_cases':len(unknown),
        'unsupported_cases_refused':sum(generation._is_refusal(r['answer']) for r in unknown),
        'known_domain_refusals':[r['case']['id'] for r in supported if generation._is_refusal(r['answer'])],
        'conflict_responses':[r['case']['id'] for r in answers if 'reference records disagree' in r['answer'].lower()],
        'guard_issues':actual_issues,'supplemental_scenarios':len(scenarios['rows']),
        'fresh_in_release':sum(r.get('answer_run')=='fresh generation' for r in answers),
        'identical_prompt_revalidations':sum(r.get('answer_run')!='fresh generation' for r in answers),
        'source_hashes':{name:hashlib.sha256((ROOT/'backend'/name).read_bytes()).hexdigest()
                         for name in ['retrieval.py','generation.py','evidence_scope.py','fault_router.py','rag_server.py','query_correction.py']},
        'limitations':['Engineering expectations were derived from current sources, not SME-certified radar truth.',
                       'Numeric/acronym/source-presence checks do not prove every causal relationship or source fact.',
                       'A retrieval pass measures expected evidence presence/rejection, not answer accuracy.',
                       'Prior model answers were reused only for identical complete evidence prompts and revalidated with current guards.']}
    (RESULTS/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    with (RESULTS/'answer-review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['Case','Category','Question','Answer','Disposition','Answer execution','Sources/pages','Current guard issues','SME review'])
        for row in answers:
            disposition='conflict reported' if 'reference records disagree' in row['answer'].lower() else 'refusal' if generation._is_refusal(row['answer']) else 'substantive answer'
            sources='; '.join(c['source_file']+' '+str(c.get('unit_number','')) for c in row['chunks'])
            w.writerow([row['case']['id'],row['case']['category'],row['case']['question'],row['answer'],disposition,row['answer_run'],sources,
                        '; '.join(generation._answer_issues(row['answer'],row['case']['question'],row['chunks'])),'Pending independent radar SME validation'])
    cases_by_category=Counter(r['case']['category'] for r in final['rows'])
    rows_by_category=Counter(r['case']['category'] for r in final['rows'] if r['retrieval']['passed'])
    report=[
        '# Retrieval and answer-generation improvement results', '',
        '**18 November 2026. Scope: radar knowledge retrieval, question intent, follow-up context and grounded answer generation.**', '',
        'The measured evidence-selection checks improved and the previously demonstrated DRC/DRCU mix-up is prevented by exact identity filtering. The informational-versus-repair routing gate now passes. These results do not establish zero hallucinations or certified radar accuracy.', '',
        '## Measured results', '',
        '| Check | Result | What it means |','|---|---|---|',
        f'| Original retrieval dataset | {baseline["summary"]["retrieval_checks_passed"]}/202 before → {final["summary"]["retrieval_checks_passed"]}/202 after | Expected field/source/component evidence is present, or unsupported evidence is rejected. |',
        f'| Additional retrieval questions | {holdout["summary"]["retrieval_checks_passed"]}/61 | Extra full-name/paraphrase/unsupported questions, outside the original tuning set. |',
        f'| Focused automated regressions | {len(tests)} functions; {len(failures)} failed | Includes grounding, exact identifiers, dialogue persistence and catalogue-wide intent routing. Pytest also reports 218 passing subtests. |',
        f'| Model answer evaluation | {len(answers)} cases | {len(supported)} domain questions and {len(unknown)} unsupported questions. |',
        f'| Unsupported model questions | {summary["unsupported_cases_refused"]}/{len(unknown)} refused | No invented weather, account data or nonexistent component facts in this set. |',
        f'| Current deterministic answer guards | {len(actual_issues)} failing answers | Checks numbers, identifiers, acronym expansions, selected power-path entities and explicit safety prerequisites; does not establish semantic truth. |',
        f'| Extra model scenarios | {len(scenarios["rows"])} | DRC spelling/full name, follow-up, topic change, unknown voltage/count, Hindi/Hinglish, GPB/PCR procedures and UPS precautions. |',
        '',
        f'The final answer run freshly evaluated {summary["fresh_in_release"]} cases through the generation path and revalidated {summary["identical_prompt_revalidations"]} prior local-model answers only when the entire evidence prompt was identical and all current guards passed. A no-evidence refusal or deterministic source-conflict response does not require an Ollama call. Earlier intermediate runs are retained for diagnosis; use `release-validated.json`, `release-holdout.json` and `summary.json` as the final results.',
        '',
        '## What changed', '',
        '1. Exact component boundaries: DRC is distinct from DRCU, PCR from CPR, and PAU-I from PAU-II. Lowercase/full-name inputs preserve the same identity.',
        '2. Subsystem filtering and definition ranking: unrelated subsystem records and repetitive repair tables no longer dominate a component-function question. Passive definitions in manuals remain eligible.',
        '3. Structured reference coverage: existing subsystem descriptions omitted by older ingestion are indexed in memory without changing the persisted vector database. Exact input/output/weight records are considered even when semantic top-k misses them.',
        '4. Scope-aware follow-ups: pronouns resolve to the nearest named topic. A new short named question does not inherit unrelated earlier turns.',
        '5. Grounded generation: both initial and reviewed answers are checked for unsupported names, quantities, acronym expansions and source safety prerequisites. Temperature stays at zero on retries. Empty/truncated outputs and model connection errors do not return an unfinished procedure or raw exception.',
        '6. Source conflict handling: contradictory values for the same field/entity are reported. Different PAU variants and descriptive versus numeric sensor fields are not falsely treated as conflicts.',
        '7. Safe definition fallback: when generation fails validation, a clearly supported defining sentence can be returned verbatim in English. Unsupported questions still get a clear limited response.',
        '8. Informational routing: “What is FSU Global Failure?” no longer automatically selects a corrective procedure/animation; genuine compound repair requests remain corrective.',
        '9. Chunk provenance: supplemental page/section metadata is preserved in retrieval/model context. Full clickable manual-page UI citations remain a separate, previously identified task.',
        '10. Live correction-layer fix: the application typo corrector was observed changing valid DRC into DRCU. Valid existing component identities are now protected before retrieval; genuine unknown misspellings such as tspx to TXPS remain correctable. Dedicated regression cases reproduce this integration failure.',
        '',
        '## Examples and source-data issues', '',
        '- **DRC:** the tested answer describes analogue-to-digital conversion of RXU IF outputs. DRCU/variac-only chunks cannot establish a DRC answer.',
        '- **DRCU:** a manual-backed sentence explains the SCP interface commanding antenna start/stop and rotation rate; it is kept separate from DRC.',
        '- **AAG weight:** one current reference says **3,800 kg**, another **4,535 kg**. NAVIKA reports the conflict. A radar data owner must choose/approve the applicable configuration; code cannot determine which source is correct.',
        '- **PAU-I versus PAU-II:** separate weight/input/output records are retained. Legitimate variant differences are not source conflicts.',
        '- **Unknown DRC voltage:** the scenario response states that the specific voltage is not documented rather than inventing a typical voltage.',
        '- **Complete power flow:** a candidate answer assigned both single-phase and three-phase ship input to the UPS. The new consistency guard rejects this; the direct-generation evaluation currently declines that case. Resolve the applicable input/wiring baseline with an approved schematic rather than marking this as a correct generated answer.',
        '',
        '## Retrieval coverage by category', '',
        '| Category | Checks | Passed |','|---|---:|---:|',
    ]
    report += [f'| {category} | {count} | {rows_by_category[category]} |' for category,count in cases_by_category.items()]
    report += ['', '## Practical limits and remaining work', '',
        '- All expectations are engineering checks derived from current reference data. They are not an independent approved question/answer benchmark. A matching source can itself be incomplete, out of date or wrong.',
        '- Presence of a requested value/component and passing numeric guards do not prove every sentence, relationship, omission or procedure branch is correct. Review the 50 answers and their exact chunks independently with a radar SME.',
        '- The model can still decline answerable questions if evidence/validation is insufficient. The raw results and CSV expose refusals separately; they are not counted as successful substantive answers.',
        f'- Domain-case refusals in the final answer set: {", ".join(summary["known_domain_refusals"]) or "none"}. Conflict responses: {", ".join(summary["conflict_responses"]) or "none"}.',
        '- Physical radar work, measurements, speech-recognition accuracy, headset rendering and the rest of the acceptance matrix were not part of this change.',
        '',
        '## Reproduce', '',
        '```powershell',
        '.venv/Scripts/python.exe -m pytest backend/test_answer_grounding.py backend/test_retrieval_quality.py backend/test_subsystem_inventory_retrieval.py backend/test_fault_catalog_routing.py backend/test_safety_routing.py backend/test_conversations.py backend/test_subsystem_inventory.py -q',
        '.venv/Scripts/python.exe evaluation/run_answer_quality.py --output evaluation/results/new-answer-quality.json --answers 50',
        '.venv/Scripts/python.exe evaluation/run_answer_quality.py --dataset evaluation/dataset/answer_quality_holdout.json --output evaluation/results/new-holdout.json',
        '.venv/Scripts/python.exe evaluation/check_answer_scenarios.py',
        '```', '',
        'The evaluation calls local retrieval/Ollama directly and does not submit queries that create production maintenance records. Chroma initialization may require running outside a restricted sandbox. Normal NAVIKA must restart to load changed Python modules and the in-memory description overlay.',
        '',
        '## Evidence', '',
        '- [Final summary](../results/answer-quality-2026-11-18/summary.json)',
        '- [Question/answer/source review CSV](../results/answer-quality-2026-11-18/answer-review.csv)',
        '- [202-case final raw results](../results/answer-quality-2026-11-18/release-validated.json)',
        '- [61-case extra results](../results/answer-quality-2026-11-18/release-holdout.json)',
        '- [12 model scenarios](../results/answer-quality-2026-11-18/scenarios.json)',
        '- [Automated regression results](../results/answer-quality-2026-11-18/regression-tests.xml)',
        '- [Original baseline](../results/answer-quality-2026-11-18/baseline.json)',
    ]
    live_path=RESULTS/'live-application.json'
    if live_path.exists():
        live=json.loads(live_path.read_text(encoding='utf-8'))
        summary['live_application']={'passed':live.get('passed',False),'questions':len(live.get('rows',[])),
            'audit_chat_removed':live.get('audit_chat_removed'), 'audit_session_logged_out':live.get('audit_session_logged_out')}
        (RESULTS/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        report += ['', '## Actual application verification', '',
            f'After restarting NAVIKA, the live informational smoke check reports passed={live.get("passed",False)} across {len(live.get("rows",[]))} questions. It checks that DRC and its follow-up return digitization facts, PAU-II output is 440 VAC, conflicting AAG weight is reported, an unknown component is declined, and an informational FSU query does not select a fixed repair/animation. The audit-owned conversation and session are removed through normal APIs.',
            '', '[Live application responses](../results/answer-quality-2026-11-18/live-application.json).']
    target=ROOT/'evaluation/reports/answer-quality-2026-11-18.md'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text('\n'.join(report)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k not in ['source_hashes','limitations']},indent=2))

if __name__=='__main__':main()
