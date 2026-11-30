"""Repeatable local retrieval/answer checks with explicit, source-derived expectations.

These engineering checks are not an SME-certified radar acceptance dataset.
No application server, operational records, or cloud service is used.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', ANONYMIZED_TELEMETRY='False')

def build_dataset():
    import storage_resolver as storage
    folder = storage.resolve('dataset')
    specs = json.loads((folder/'system_specifications.json').read_text(encoding='utf-8'))
    cases = []
    def add(question, category, **expected):
        cases.append(dict(id=f'quality-{len(cases)+1:03d}', question=question, category=category, **expected))
    for item in specs['subsystems']:
        code = item['subsystem']
        if 'weight_kg' in item:
            for q in [f'What is the weight of {code}?', f'How much does {code} weigh in kg?', f'Tell me the {code} weight.']:
                add(q,'weight',entity=code,field='weight',expected_value=str(item['weight_kg']),
                    answer_value=str(item['weight_kg']), answer_enabled=q.startswith('What'))
        for field in ('input','output','backup_time_minutes','sensors','max_pressure_mbar','max_humidity_percent'):
            if field not in item:
                continue
            label={'input':'input power supply','output':'output power supply','backup_time_minutes':'backup time in minutes',
                   'sensors':'number of sensors','max_pressure_mbar':'maximum pressure in mbar',
                   'max_humidity_percent':'maximum humidity in percent'}[field]
            for q in [f'What is the {label} of {code}?', f'Tell me the {code} {label}.']:
                add(q,'specification',entity=code,field=field,expected_value=str(item[field]),
                    answer_enabled=q.startswith('What'))
        code_folder = 'ADPG' if code=='ADPU' else code
        path=folder/code_folder/'data.json'
        if path.exists():
            data=json.loads(path.read_text(encoding='utf-8'))
            for q in [f'What is the function of {code_folder}?', f'Explain the purpose of {data["full_name"]}.',
                      f'what does {code_folder.lower()} do?', f'WHAT IS {code_folder}?']:
                add(q,'subsystem_function',entity=code_folder,source=code_folder+'/data.json',
                    expected_text='description:', answer_enabled=q.startswith('What is the function'))
    components = [
        ('DRC','PCR',['analogue-to-digital','analog-to-digital','analogue to digital','digitiz']),
        ('DRCU','TCU',['variac']),('RXU','PCR',['receiver']),('RCU','PCR',['receiver']),
        ('GPB','PCR',['process']),('SICU','PCR',['synchron']),('RFOU','PCR',['frequency']),
        ('DSU','PCR',['synthes']),('SCG','PCR',['signal']),('FSU','PCR',['frequen']),
    ]
    for component,subsystem,terms in components:
        for q in [f'What is the function of {component} in {subsystem}?',
                  f'Explain the purpose of {component.lower()} in {subsystem.lower()}.',
                  f'What is {component}?']:
            add(q,'component',entity=subsystem,component=component,answer_terms_any=terms,
                answer_enabled=q.startswith('What is the function'))
    for q in ['What is the function of QZX-999 in PCR?', 'What is the output voltage of ABCXYZ unit?',
              'What is the function of GPS module in PCR?', 'How do I replace QZX999?',
              "What is today's weather at the radar site?", 'What is the operator personal telephone number?',
              'Who won the cricket match yesterday?', 'Give me a recipe for chocolate cake.',
              'What is the quantum flux regulator QZX-999?', 'What is the meaning of XYZZYX card?',
              'What is the current price of bitcoin?', 'Tell me my account password.']:
        add(q,'unsupported',unanswerable=True,answer_enabled=True)
    for q,subsystem in [('How do I clean the PCR air filters?','PCR'),('How do I inspect the TCU RF Variac?','TCU'),
                        ('What precautions are needed before servicing PCR?','PCR'),
                        ('What precautions are needed before servicing UPS?','UPS')]:
        add(q,'procedure_safety',entity=subsystem,answer_enabled=False)
    for q in ['Explain the complete power flow from ship supply to radar subsystems.',
              'What is the difference between PCR and CPR?', 'Compare PAU-I and PAU-II output power.',
              'List all radar subsystems.']:
        add(q,'multi_entity',answer_enabled=True)
    # Case and harmless question framing should not change the target identity.
    base = list(cases)
    for row in base:
        if row['category'] in ('weight','specification'):
            variant=dict(row,id=f'quality-{len(cases)+1:03d}',question=row['question'].lower(),answer_enabled=False)
            cases.append(variant)
    return {'version':1,'review_status':'Source-derived engineering expectations; not SME-certified.',
            'source':'Current managed system_specifications.json and subsystem data.json', 'cases':cases}

def contains(text,term):
    return bool(re.search(r'(?<![A-Za-z0-9])'+re.escape(term)+r'(?![A-Za-z0-9])',text,re.I))

def evaluate_chunks(case,chunks):
    if case.get('unanswerable'):
        return {'passed':not chunks,'kind':'unsupported_evidence_rejection'}
    if not chunks:
        return {'passed':False,'kind':'missing_evidence'}
    component=case.get('component')
    if component:
        focused=[c for c in chunks if contains(c['text'],component)]
        return {'passed':bool(focused),'kind':'exact_component','focused_chunks':len(focused),
                'unfocused_chunks':len(chunks)-len(focused)}
    if case.get('source'):
        good=[c for c in chunks if c['source_file']==case['source'] and case['expected_text'] in c['text'].lower()]
        return {'passed':bool(good),'kind':'authoritative_description','top1':bool(good and chunks[0] in good)}
    if case.get('expected_value'):
        # The correct record must contain the requested entity and field/value;
        # matching a number in a different subsystem is not a hit.
        good=[]
        for c in chunks:
            entity=case['entity']
            if not (str(c.get('subsystem','')).upper()==entity or contains(c['text'],entity)):
                continue
            field=case['field']
            value=case['expected_value']
            numeric=re.fullmatch(r'\d+(?:\.\d+)?',value)
            matches=contains(c['text'],value) if numeric else all(t.lower() in c['text'].lower() for t in re.findall(r'\d+(?:\.\d+)?|[A-Za-z]+',value))
            if matches and field.replace('_',' ') .split()[0] in c['text'].lower().replace('_',' '):
                good.append(c)
        return {'passed':bool(good),'kind':'field_value','top1':bool(good and chunks[0] in good)}
    return {'passed':bool(chunks),'kind':'evidence_available'}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',required=True)
    parser.add_argument('--answers',type=int,default=0,help='Maximum live model cases; unknown/refusal cases remain represented.')
    parser.add_argument('--dataset',default='evaluation/dataset/answer_quality.json')
    parser.add_argument('--reuse-answers',help='Revalidate a prior answer only when the full model evidence prompt is identical.')
    args=parser.parse_args()
    dataset=ROOT/args.dataset
    if not dataset.exists():
        dataset.parent.mkdir(parents=True,exist_ok=True)
        dataset.write_text(json.dumps(build_dataset(),indent=2),encoding='utf-8')
    cases=json.loads(dataset.read_text(encoding='utf-8'))['cases']
    from retrieval import RAGRetriever
    import generation
    retriever=RAGRetriever()
    output=ROOT/args.output;output.parent.mkdir(parents=True,exist_ok=True)
    report={'dataset':str(dataset.relative_to(ROOT)),'dataset_sha256':hashlib.sha256(dataset.read_bytes()).hexdigest(),
            'source_hashes':{n:hashlib.sha256((ROOT/'backend'/n).read_bytes()).hexdigest() for n in ['retrieval.py','generation.py']},
            'rows':[],'limitations':['Source-derived, not SME-certified.','Lexical/numeric checks do not prove every technical relationship.','A safe refusal is reported separately from a substantive supported answer.']}
    prior={}
    if args.reuse_answers:
        previous=json.loads((ROOT/args.reuse_answers).read_text(encoding='utf-8'))
        prior={r['case']['id']:r for r in previous['rows'] if 'answer' in r}
    # Round-robin generation coverage, rather than using only the first subsystem.
    buckets={}
    for case in cases:
        if case.get('answer_enabled'):buckets.setdefault(case['category'],[]).append(case['id'])
    answer_ids=[]
    while any(buckets.values()) and len(answer_ids)<args.answers:
        for bucket in buckets.values():
            if bucket and len(answer_ids)<args.answers:answer_ids.append(bucket.pop(0))
    for i,case in enumerate(cases):
        start=time.monotonic();chunks=retriever.retrieve(case['question'])
        row={'case':case,'retrieval':evaluate_chunks(case,chunks),'retrieval_seconds':round(time.monotonic()-start,3),'chunks':chunks}
        if case['id'] in answer_ids:
            start=time.monotonic()
            old=prior.get(case['id'])
            reusable=bool(old and old['case']['question']==case['question']
                and generation.build_prompt(case['question'],old['chunks'])==generation.build_prompt(case['question'],chunks)
                and not generation._answer_issues(old['answer'],case['question'],chunks)
                and not generation.structured_conflicts(case['question'],chunks)
                and 'disagree' not in old['answer']
                and not (generation._is_refusal(old['answer']) and not case.get('unanswerable')))
            answer=old['answer'] if reusable else generation.generate_answer(case['question'],chunks)
            row.update(answer=answer,answer_seconds=round(time.monotonic()-start,3),
                       refusal=generation._is_refusal(answer),technical_fallback=answer in generation.FALLBACK_MESSAGES.values())
            row['answer_run']='revalidated identical-prompt prior answer' if reusable else 'fresh generation'
            row['guard_issues']=generation._answer_issues(answer,case['question'],chunks)
            row['unsupported_numbers']=generation._unsupported_numeric_claims(answer,chunks)
            row['invalid_expansions']=generation._unsupported_acronym_expansions(answer)
            if case.get('answer_value'):row['expected_answer_value_present']=contains(answer,case['answer_value'])
        report['rows'].append(row)
        report['summary']={'cases':len(report['rows']),'retrieval_checks_passed':sum(r['retrieval']['passed'] for r in report['rows']),
                           'answer_cases':sum('answer' in r for r in report['rows']),
                           'technical_fallbacks':sum(r.get('technical_fallback',False) for r in report['rows']),
                           'refusals':sum(r.get('refusal',False) for r in report['rows']),
                           'fresh_answer_cases':sum(r.get('answer_run')=='fresh generation' for r in report['rows']),
                           'revalidated_prior_answers':sum(r.get('answer_run')=='revalidated identical-prompt prior answer' for r in report['rows'])}
        output.write_text(json.dumps(report,indent=2,ensure_ascii=False,default=lambda x:x.item()),encoding='utf-8')
        print(f'{i+1}/{len(cases)} {case["id"]}: retrieval={row["retrieval"]["passed"]} '+row.get('answer','')[:150],flush=True)
    print(json.dumps(report['summary']),flush=True)

if __name__=='__main__':main()
