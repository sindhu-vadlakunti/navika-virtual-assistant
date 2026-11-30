"""Read-only live checks plus ephemeral informational AI queries and TTS samples.

Does not submit maintenance actions, known fault cases, or update configuration.
Credentials/tokens and operational records are never included in the output.
"""
import json
import os
from pathlib import Path
import platform
import sys
import time
import base64
import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = 'http://127.0.0.1:8030'
report = {'date': '2026-11-18', 'checks': [], 'queries': [], 'speech': [],
          'scope': 'Software smoke checks; no approved radar truth, physical Quest, or human speech sample set.'}

def save():
    (HERE / 'live-checks.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')

def get_check(client, path, expected=None):
    start = time.monotonic()
    r = client.get(BASE + path, timeout=25)
    try:
        body = r.json()
    except ValueError:
        body = {}
    row = {'path': path, 'status': r.status_code, 'seconds': round(time.monotonic()-start, 2)}
    if expected is not None:
        row.update(expected_status=expected, passed=r.status_code == expected)
    if isinstance(body, dict):
        row['keys'] = list(body)
        row['list_counts'] = {k: len(v) for k,v in body.items() if isinstance(v,list)}
    if path in ('/health', '/quest-gateway/status', '/usb/bridge/status'):
        row['response'] = body
    report['checks'].append(row)
    save()
    return body

session = requests.Session()
get_check(session, '/health', 200)
get_check(session, '/admin/users/list', 401)  # POST-only: verify with POST below as well.
unauthorized = requests.post(BASE + '/admin/users/list', json={}, timeout=10)
report['checks'].append({'path':'/admin/users/list', 'method':'POST', 'status':unauthorized.status_code, 'expected_status':401, 'passed':unauthorized.status_code == 401})
bad = session.post(BASE + '/login', json={'username':'idex-audit-nonexistent-account', 'password':'invalid-audit-value'}, timeout=10).json()
report['checks'].append({'path':'/login', 'scenario':'invalid nonexistent account', 'passed':bad.get('success') is False})
password = os.environ.get('NAVIKA_AUDIT_PASSWORD')
if not password:
    raise SystemExit('Set NAVIKA_AUDIT_PASSWORD for the authorized local admin account.')
login = session.post(BASE + '/login', json={'username':'admin','password':password,'expected_role':'admin'}, timeout=10).json()
assert login.get('success'), login.get('message')
token = login['token']
report['checks'].append({'path':'/login', 'scenario':'valid admin', 'passed':True, 'role':login.get('role')})
headers = {'Authorization':'Bearer ' + token}
csrf = session.post(BASE + '/visual/subsystem-details', json={'subsystem_name':'PCR'}, timeout=10)
report['checks'].append({'path':'/visual/subsystem-details','scenario':'cookie mutation without Origin denied','status':csrf.status_code,'expected_status':403,'passed':csrf.status_code == 403})
session.headers['Origin'] = BASE
conversation_id = None
try:
    for path in ['/reference/subsystems', '/reference/tools', '/reference/safety',
                 '/reference/specs', '/reference/spares', '/reference/spares/analytics',
                 '/documents', '/maintenance/schedule', '/visual/subsystem-names',
                 '/quest-gateway/status', '/usb/bridge/status']:
        get_check(session, path, 200)
    denied = session.get(BASE + '/superadmin/settings/values', headers=headers, timeout=10)
    report['checks'].append({'path':'/superadmin/settings/values','scenario':'ordinary admin denied superadmin settings','status':denied.status_code,'expected_status':403,'passed':denied.status_code == 403})
    names = session.get(BASE + '/visual/subsystem-names',timeout=10).json().get('subsystems', [])
    if names:
        name = names[0] if isinstance(names[0],str) else names[0].get('name')
        if name:
            detail = session.post(BASE + '/visual/subsystem-details', json={'subsystem_name':name}, timeout=15)
            report['checks'].append({'path':'/visual/subsystem-details','status':detail.status_code,'subsystem':name,'response':detail.json()})
    created = session.post(BASE + '/assistant/conversations', headers=headers, json={}, timeout=15)
    created.raise_for_status()
    conversation_id = created.json()['id']
    for question in ['What is PCR?', 'What is the function of the Digital Receiver Card (DRC) in PCR?',
                     'What is its function?', 'What is today\'s weather at the radar site?']:
        started = time.monotonic()
        row = {'question':question, 'context':'same audit-owned conversation; removed through the normal API after checks'}
        try:
            r = session.post(BASE + '/rag/query', headers=headers, json={'question':question,'conversation_id':conversation_id}, timeout=150)
            row.update(status=r.status_code, response=r.json())
        except Exception as error:
            row['error'] = str(error)
        row['seconds'] = round(time.monotonic()-started,2)
        report['queries'].append(row)
        save()
        print('AI sample:', question, row.get('status'), row['seconds'], flush=True)
    for language,text in [('en','DRC supply is 5 volts DC. Check pin 2.'),
                          ('hi','DRC ki supply 5 volt DC hai. Pin 2 check karein.')]:
        started = time.monotonic()
        row = {'language':language,'text':text,'human_comprehension':'not assessed'}
        try:
            r = session.post(BASE + '/tts/synthesize', json={'text':text,'language':language}, timeout=150)
            body = r.json()
            audio = base64.b64decode(body.get('audio_base64') or '')
            row.update(status=r.status_code,success=body.get('success'),bytes=len(audio),format=body.get('audio_format'),error=body.get('error'))
            if audio:
                name = 'tts-' + language + '.mp3'
                (HERE / name).write_bytes(audio)
                row['artifact'] = name
                import av
                with av.open(str(HERE / name)) as container:
                    row['decoded_audio_frames'] = sum(1 for _ in container.decode(audio=0))
        except Exception as error:
            row['error'] = str(error)
        row['seconds'] = round(time.monotonic()-started,2)
        report['speech'].append(row)
        save()
finally:
    if conversation_id:
        removed = session.delete(BASE + '/assistant/conversations/' + conversation_id, headers=headers, timeout=15)
        report['checks'].append({'path':'/assistant/conversations/{audit-id}', 'scenario':'remove only the conversation created by this audit', 'status':removed.status_code, 'passed':removed.status_code == 200})
    logout = session.post(BASE + '/logout', headers=headers, json={}, timeout=10)
    report['checks'].append({'path':'/logout','status':logout.status_code,'passed':logout.status_code == 200 and logout.json().get('success') is True})
    old = session.post(BASE + '/admin/users/list', headers=headers, json={}, timeout=10)
    report['checks'].append({'path':'/admin/users/list','scenario':'terminated session rejected','status':old.status_code,'expected_status':401,'passed':old.status_code == 401})
    save()
print('Saved', HERE / 'live-checks.json')
