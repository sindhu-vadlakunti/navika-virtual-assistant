"""Authenticated informational smoke checks; remove only the audit-owned chat."""
import json
import os
from pathlib import Path
import time
import requests

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'evaluation/results/answer-quality-2026-11-18/live-application.json'
BASE='http://127.0.0.1:8030'

def main():
    session=requests.Session();session.headers['Origin']=BASE
    login=session.post(BASE+'/login',json={'username':'admin','password':os.environ['NAVIKA_AUDIT_PASSWORD'],'expected_role':'admin'},timeout=15).json()
    assert login.get('success'),login.get('message')
    session.headers['Authorization']='Bearer '+login['token']
    report={'scope':'Actual running NAVIKA HTTP answers; no maintenance queries or settings changes.','rows':[]}
    created=session.post(BASE+'/assistant/conversations',json={},timeout=15)
    created.raise_for_status();cid=created.json()['id']
    try:
        for question in ['What is the function of the Digital Receiver Card (DRC) in PCR?',
                         'What is its function?','What is the output power supply of PAU-II?',
                         'What is the weight of AAG?','What is the function of QZX-999 in PCR?',
                         'What is FSU Global Failure?']:
            started=time.monotonic()
            response=session.post(BASE+'/rag/query',json={'question':question,'conversation_id':cid},timeout=150)
            response.raise_for_status();body=response.json()
            report['rows'].append({'question':question,'seconds':round(time.monotonic()-started,2),'response':body})
            OUT.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
            print(question,body.get('answer','')[:180],flush=True)
        report['passed']=(all(r['response'].get('logbook_ser') is None for r in report['rows'])
            and 'DRCU' not in report['rows'][0]['response']['answer']
            and any(term in report['rows'][0]['response']['answer'].lower() for term in ['digitiz','analogue-to-digital','analog-to-digital'])
            and any(term in report['rows'][1]['response']['answer'].lower() for term in ['digitiz','analogue-to-digital','analog-to-digital'])
            and '440' in report['rows'][2]['response']['answer']
            and 'disagree' in report['rows'][3]['response']['answer']
            and not report['rows'][-1]['response'].get('is_fixed_fault')
            and not report['rows'][-1]['response'].get('animation_trigger'))
    finally:
        deleted=session.delete(BASE+'/assistant/conversations/'+cid,timeout=15)
        report['audit_chat_removed']=deleted.status_code==200
        logout=session.post(BASE+'/logout',json={},timeout=15)
        report['audit_session_logged_out']=logout.status_code==200
        OUT.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    assert report.get('passed'), 'Inspect live response evidence'
    print('Live smoke checks passed.',flush=True)

if __name__=='__main__':main()
