"""Synthetic package identity, validation, recovery, isolation and HTTP authorization."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch
import pytest
from fastapi import FastAPI,Depends,Header,HTTPException
from fastapi.testclient import TestClient
from test_phase2_platform import installation
import test_phase2_platform as t
import content_registry as content
import import_store as store
import import_contract as contract
import import_api
import platform_recovery as recovery
from platform_metadata import Repository
import storage_resolver as storage
import storage_runtime
import sessions,auth,runtime_security,logbook,documents

class Crash(BaseException):pass
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')

@pytest.fixture
def imported(installation):
    t.fresh();t.restart()
    store.initialize()
    return installation

def delivery(source_id=None,package_id=None,name='Same source name',assets=None,unknown_date=False):
    source_id,package_id=source_id or t.uid(),package_id or t.uid()
    root=store.inbox()/package_id
    root.mkdir(parents=True)
    assets=assets or {'documents/manual.pdf':b'%PDF-1.4\nfixture','images/photo.png':PNG,'videos/clip.mp4':b'\0\0\0\x18ftypisom'+b'fixture','logs/records.json':b'{"ser":"701"}','reports/report.txt':b'Imported report'}
    files=[]
    mime={'.pdf':'application/pdf','.png':'image/png','.mp4':'video/mp4','.webm':'video/webm','.json':'application/json','.txt':'text/plain'}
    for i,(relative,data) in enumerate(assets.items()):
        file=root/relative;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(data)
        files.append({'asset_id':'asset-'+str(i),'path':relative,'category':relative.split('/')[0],'mime':mime[file.suffix],
                      'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'record_ids':['record-1']})
    manifest={'schema_version':1,'package_id':package_id,'source':{'ship_id':source_id,'ship_name':name,'installation_id':t.uid()},
              'created_at':'2020-02-01T00:00:00Z','exported_at':'2020-02-01T00:01:00Z',
              'selection':{'start':'2020-01-01','end':'2020-02-01','basis':'operational_date','timezone':'Asia/Kolkata','semantics':'start-inclusive/end-exclusive','unknown_dates':'preserve'},
              'records':[{'record_id':'record-1','origin_id':'701','revision':1,'category':'logs','operational_date':None if unknown_date else '2020-01-05',
                          'created_at':None,'updated_at':None,'source_timezone':None,'data':{'ser':'701','defect':'Synthetic imported log'}}],
              'files':files,'counts':{'files':len(files),'records':1,'bytes':sum(row['size'] for row in files)}}
    write_manifest(root,manifest)
    return root,manifest

def write_manifest(root,manifest):
    raw=json.dumps(manifest,ensure_ascii=False,indent=2).encode()
    (root/'manifest.json').write_bytes(raw)
    (root/'manifest.sha256').write_text(hashlib.sha256(raw).hexdigest(),encoding='ascii')

def snapshot_domains():
    keys=('users','documents','logbook','maintenance','stock','conversations','company_conversations','dataset','faults')
    return {key:content.tree_manifest(storage.resolve(key)) if storage.resolve(key).is_dir() else storage.resolve(key).read_bytes() if storage.resolve(key).is_file() else None for key in keys},content.tree_manifest(storage.persistent_root()/'defaults')

def test_identity_history_duplicates_and_isolation(imported):
    logbook.add_entry('captain',{'defect':'Local record'})
    before=snapshot_domains();ship=storage.state()['active_ship_id']
    root,one=delivery();first=store.receive(one['package_id'])
    assert first['status']=='published' and first['validation_result']['status']=='valid'
    assert store.receive(one['package_id'])['operation_id']==first['operation_id']
    _,two=delivery(source_id=one['source']['ship_id'])
    store.receive(two['package_id'])
    _,three=delivery(name=one['source']['ship_name']);store.receive(three['package_id'])
    assert len(store.sources())==2
    assert len(store.packages(one['source']['ship_id']))==2
    assert storage.state()['active_ship_id']==ship
    assert snapshot_domains()==before
    row,package,manifest=store.read_dataset(one['source']['ship_id'],one['package_id'])
    assert manifest['records'][0]['origin_id']=='701'
    assert len(manifest['files'])==5
    one['source']['ship_name']='Changed manifest'
    write_manifest(root,one)
    with pytest.raises(ValueError):store.receive(one['package_id'])
    assert store.package(ship,one['package_id'])['digest']==first['digest']

@pytest.mark.parametrize('bad',['missing','extra','corrupt','digest','mime','count','schema','file-size','total-size','duplicate-path','duplicate-asset'])
def test_package_validation_failures(imported,monkeypatch,bad):
    root,manifest=delivery()
    selected=manifest['files'][0]
    if bad=='missing':(root/selected['path']).unlink()
    elif bad=='extra':(root/'extra.txt').write_bytes(b'extra')
    elif bad=='corrupt':(root/selected['path']).write_bytes(b'corrupt')
    elif bad=='digest':(root/'manifest.sha256').write_text('0'*64)
    elif bad=='mime':selected['mime']='text/html';write_manifest(root,manifest)
    elif bad=='count':manifest['counts']['files']+=1;write_manifest(root,manifest)
    elif bad=='schema':manifest['schema_version']=99;write_manifest(root,manifest)
    elif bad=='file-size':monkeypatch.setenv('NAVIKA_IMPORT_MAX_FILE_BYTES','2')
    elif bad=='total-size':monkeypatch.setenv('NAVIKA_IMPORT_MAX_TOTAL_BYTES','2')
    elif bad=='duplicate-path':
        manifest['files'][1]['path']=selected['path'].upper();write_manifest(root,manifest)
    elif bad=='duplicate-asset':
        manifest['files'][1]['asset_id']=selected['asset_id'];write_manifest(root,manifest)
    with pytest.raises((ValueError,OSError)):store.receive(manifest['package_id'])
    assert store.receipts()[0]['status']=='rejected'
    assert not list(storage.resolve('imports').rglob('manual.pdf')) if storage.resolve('imports').exists() else True

@pytest.mark.parametrize('name',['../escape','C:/escape','//server/share','documents/a:stream','documents/NUL.txt','documents/trail. ','documents/../escape','documents/COM¹.txt','documents/storage_root.json','documents/back\\slash'])
def test_unsafe_paths(imported,name):
    root,manifest=delivery();manifest['files'][0]['path']=name;write_manifest(root,manifest)
    with pytest.raises(ValueError):store.receive(manifest['package_id'])

@pytest.mark.parametrize('bad',['reverse','invalid-date','naive-time','invalid-timezone','range-boundary'])
def test_date_validation(imported,bad):
    root,manifest=delivery()
    if bad=='reverse':manifest['selection']['end']='2019-01-01'
    elif bad=='invalid-date':manifest['records'][0]['operational_date']='2020-02-30'
    elif bad=='naive-time':manifest['created_at']='2020-02-01T00:00:00'
    elif bad=='invalid-timezone':manifest['selection']['timezone']='not/a-zone'
    elif bad=='range-boundary':manifest['records'][0]['operational_date']='2020-02-01'
    write_manifest(root,manifest)
    with pytest.raises(ValueError):store.receive(manifest['package_id'])

def test_unknown_dates_and_timestamp_ranges(imported):
    root,manifest=delivery(unknown_date=True)
    manifest['selection'].update(basis='created_at',start='2020-01-01T00:00:00+05:30',end='2020-02-01T00:00:00+05:30')
    write_manifest(root,manifest)
    store.receive(manifest['package_id'])
    loaded=store.read_dataset(manifest['source']['ship_id'],manifest['package_id'])[2]
    assert loaded['records'][0]['operational_date'] is None
    assert loaded['records'][0]['created_at'] is None

@pytest.mark.parametrize('stage',['import_intent','import_validation_file','import_validated','import_copy_chunk','import_file_copied','import_before_move','import_after_move','import_before_commit','import_after_commit'])
def test_publication_recovery_at_each_boundary(imported,stage):
    root,manifest=delivery()
    def stop(name):
        if name==stage:raise Crash()
    with patch.object(store,'checkpoint',stop),pytest.raises(Crash):store.receive(manifest['package_id'])
    store.recover_pending()
    assert store.packages()[0]['status']=='published'
    assert store.receipts()[0]['status']=='published'
    path,meta=store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')
    assert path.read_bytes()==b'%PDF-1.4\nfixture'

def test_unknown_partial_bytes_fail_closed(imported):
    root,manifest=delivery()
    def stop(name):
        if name=='import_copy_chunk':raise Crash()
    with patch.object(store,'checkpoint',stop),pytest.raises(Crash):store.receive(manifest['package_id'])
    part=next(storage.resolve('import_work').rglob('*.part'));part.write_bytes(b'unknown')
    store.recover_pending()
    assert store.packages()[0]['status']=='failed'
    assert part.read_bytes()==b'unknown'

def test_junction_and_hardlink_rejection(imported):
    import subprocess
    root,manifest=delivery()
    folder=root/'images';original=folder/'photo.png';held=root/'held-images';folder.rename(held)
    if os.name=='nt':
        command=subprocess.run(['cmd','/c','mklink','/J',str(folder),str(held)],capture_output=True)
        assert command.returncode==0
    else:folder.symlink_to(held,target_is_directory=True)
    with pytest.raises(ValueError):store.receive(manifest['package_id'])
    root2,two=delivery()
    file=root2/'documents/manual.pdf';file.unlink()
    os.link(root2/'reports/report.txt',file)
    with pytest.raises(ValueError):store.receive(two['package_id'])

def test_staging_root_cannot_be_external(imported,monkeypatch):
    monkeypatch.setenv('NAVIKA_IMPORT_STAGING_ROOT',str(imported[0]))
    with pytest.raises(ValueError):store.discovery()

def app():
    import conversation_api
    def signed(authorization:str=Header(default='')):
        session=sessions.get_session(authorization[7:]) if authorization.startswith('Bearer ') else None
        if not session:raise HTTPException(401)
        return session
    def company(session=Depends(signed)):
        if session['role']!='superadmin':raise HTTPException(403)
        return session
    server=FastAPI()
    server.include_router(import_api.create_router(signed,company))
    server.add_middleware(runtime_security.RuntimeSecurity)
    server.add_middleware(storage_runtime.StorageBoundary)
    return server

def test_http_authorization_and_range_playback(imported):
    root,manifest=delivery()
    store.receive(manifest['package_id'])
    auth.add_user('captain','tech',t.PASSWORD,'Tech')
    user,_=sessions.create_session('tech','user')
    company,_=sessions.create_session('company','superadmin')
    admin,_=sessions.create_session('captain','admin')
    base='/imports/sources/'+manifest['source']['ship_id']+'/packages/'+manifest['package_id']
    with TestClient(app()) as client:
        assert client.get(base).status_code==401
        for token in (user,admin):
            assert client.get(base,headers={'Authorization':'Bearer '+token}).status_code==200
            assert client.post('/imports/staging/'+manifest['package_id']+'/receive',headers={'Authorization':'Bearer '+token}).status_code==403
        result=client.get(base+'/assets/asset-2',headers={'Authorization':'Bearer '+user,'Range':'bytes=2-5'})
        assert result.status_code==206 and len(result.content)==4
        assert 'token' not in str(result.url)
        assert client.get('/imports/staging',headers={'Authorization':'Bearer '+company}).status_code==200
        assert client.get(base+'/assets/not-found',headers={'Authorization':'Bearer '+user}).status_code==404
        (store.dataset_root(storage.state()['active_ship_id'],manifest['source']['ship_id'],manifest['package_id'])/'videos/clip.mp4').unlink()
        assert client.get(base+'/assets/asset-2',headers={'Authorization':'Bearer '+user}).status_code==404

def test_reset_includes_imports_and_rollback_restores_metadata(imported):
    root,manifest=delivery();store.receive(manifest['package_id'])
    preview=recovery.reset_preview('company',t.PASSWORD)
    assert preview['payload']['imports']['packages']==1
    assert any(row['path'].startswith('imports/published') for row in preview['payload']['manifest'])
    recovery.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    with pytest.raises(ValueError):store.packages()
    recovery.rollback(preview['operation_id'],'company',t.PASSWORD);t.restart()
    assert store.packages()[0]['status']=='published'
    assert store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')[0].is_file()


@pytest.mark.parametrize('bad',['hash','reserved-category','asset-segment','oversized-records','nonfinite','self-source','file-limit','stored-limit','package-limit'])
def test_additional_contract_and_budget_boundaries(imported,monkeypatch,bad):
    root,manifest=delivery()
    if bad=='hash':manifest['files'][0]['sha256']='not-a-hash'
    elif bad=='reserved-category':manifest['records'][0]['category']='stock-mutations'
    elif bad=='asset-segment':manifest['files'][0]['asset_id']='..'
    elif bad=='oversized-records':monkeypatch.setenv('NAVIKA_IMPORT_MAX_RECORDS','1');manifest['records'].append(copy.deepcopy(manifest['records'][0]))
    elif bad=='nonfinite':manifest['records'][0]['data']['number']=float('inf')
    elif bad=='self-source':manifest['source']['ship_id']=storage.state()['active_ship_id']
    elif bad=='file-limit':monkeypatch.setenv('NAVIKA_IMPORT_MAX_FILES','1')
    elif bad=='stored-limit':monkeypatch.setenv('NAVIKA_IMPORT_MAX_STORED_BYTES','2')
    elif bad=='package-limit':
        store.receive(manifest['package_id'])
        root,manifest=delivery();monkeypatch.setenv('NAVIKA_IMPORT_MAX_PACKAGES','1')
    write_manifest(root,manifest)
    with pytest.raises(ValueError):store.receive(manifest['package_id'])

def test_large_file_copy_is_streamed_and_limits_respected(imported):
    payload=b'video-data'*200000
    payload=b'\0\0\0\x18ftypisom'+payload
    root,manifest=delivery(assets={'videos/large.mp4':payload})
    store.receive(manifest['package_id'])
    file,_=store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')
    assert file.stat().st_size==len(payload)

def test_manifest_data_is_not_copied_into_sqlite_journals(imported):
    root,manifest=delivery()
    manifest['records'][0]['data']['sensitive_note']='unique-imported-body-never-journal'
    write_manifest(root,manifest)
    store.receive(manifest['package_id'])
    assert 'unique-imported-body-never-journal' not in json.dumps(Repository().operations())

def test_restarted_interpreter_recovers_publication(imported):
    import subprocess,sys
    root,manifest=delivery()
    def crash(name):
        if name=='import_after_move':raise Crash()
    with patch.object(store,'checkpoint',crash),pytest.raises(Crash):store.receive(manifest['package_id'])
    code='import storage_resolver,import_store; storage_resolver.capture_startup_binding(); import_store.recover_pending()'
    subprocess.run([sys.executable,'-B','-c',code],env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)},check=True)
    assert store.packages()[0]['status']=='published'

def test_same_delivery_can_be_received_after_reset_on_new_local_ship(imported):
    root,manifest=delivery();store.receive(manifest['package_id'])
    original=root
    preview=recovery.reset_preview('company',t.PASSWORD)
    recovery.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    quarantine=storage.persistent_root()/'quarantine'/preview['operation_id']/'ship/imports/staging/inbox'/manifest['package_id']
    __import__('ship_registry').register('Next deployment',t.uid(),first_admin={'username':'captain','password':t.PASSWORD});t.restart()
    import shutil
    destination=store.inbox()/manifest['package_id'];destination.parent.mkdir(parents=True)
    shutil.copytree(quarantine,destination)
    assert store.receive(manifest['package_id'])['status']=='published'
    assert store.packages()[0]['local_ship_id']==storage.state()['active_ship_id']

def test_complete_private_work_can_publish_without_inbox(imported):
    root,manifest=delivery()
    def stop(stage):
        if stage=='import_before_move':raise Crash()
    with patch.object(store,'checkpoint',stop),pytest.raises(Crash):store.receive(manifest['package_id'])
    root.rename(root.with_name(root.name+'.held'))
    store.recover_pending()
    assert store.packages()[0]['status']=='published'

def test_integrity_cache_does_not_hide_changed_bytes(imported):
    root,manifest=delivery();store.receive(manifest['package_id'])
    file,_=store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')
    stat=file.stat()
    value=file.read_bytes()
    file.write_bytes(value[:-1]+b'X')
    os.utime(file,ns=(stat.st_atime_ns,stat.st_mtime_ns+100000000))
    with pytest.raises(ValueError):store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')

def test_documented_contract_example_is_valid():
    text=(Path(__file__).resolve().parents[1]/'docs/IMPORTED_PACKAGE_CONTRACT.md').read_text(encoding='utf-8')
    sample=json.loads(text.split('```json\n',1)[1].split('\n```',1)[0])
    contract.validate_manifest(sample)

def test_migration_rollback_quarantines_import_registry_without_blocking_legacy(installation):
    legacy=installation[0]
    registration,op,_=t.rehearsed(legacy)
    __import__('migration_service').activate(op['operation_id'],'company',t.PASSWORD,'ACTIVATE '+op['ship_id']);t.restart()
    root,manifest=delivery();store.receive(manifest['package_id'])
    recovery.rollback(op['operation_id'],'company',t.PASSWORD);t.restart()
    store.recover_pending()
    assert storage.state()['mode']=='legacy' and not storage.state()['maintenance']
    with Repository().connection() as db:
        assert db.execute('SELECT status FROM import_packages WHERE package_id=?',(manifest['package_id'],)).fetchone()[0]=='quarantined'
