"""Phase 2 exercises only generated disposable installations; never start models or ADB."""
import hashlib
import json
import os
import subprocess
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
import auth
import content_registry as content
import conversations
import migration_service as migration
import platform_api
import platform_recovery as recovery
from platform_metadata import Repository
import runtime_security
import sessions
import ship_registry as ships
import storage_resolver as storage
import storage_runtime
from file_safety import atomic_json

PASSWORD = 'Disposable-test-password-2036'
def uid(): return str(uuid.uuid4())

@pytest.fixture
def installation(tmp_path, monkeypatch):
    legacy, managed = tmp_path / 'legacy', tmp_path / 'managed'
    legacy.mkdir()
    monkeypatch.setenv('NAVIKA_LEGACY_ROOT', str(legacy))
    monkeypatch.setenv('NAVIKA_DATA_ROOT', str(managed))
    monkeypatch.setattr(storage, '_process_generation', None)
    monkeypatch.setattr(storage_runtime, '_hooks', {})
    sessions._sessions.clear()
    auth._failed_attempts.clear()
    auth.provision_superadmin('company', PASSWORD)
    (legacy / 'Logo').mkdir()
    (legacy / 'Logo' / 'NavikaLogo.png').write_bytes(b'approved fixture logo')
    yield legacy, managed
    sessions._sessions.clear()

def fresh(name='Same display name', key=None):
    plan = content.inventory()
    content.initialize_references(plan['inventory_id'], {})
    return ships.register(name, key or uid(), first_admin={'username':'captain', 'password':PASSWORD})

def test_registration_inventory_keeps_shared_defaults_and_protected_paths_out(installation):
    legacy, managed = installation
    dataset = legacy / 'data' / 'Processed_Dataset'
    default_image = dataset / '3d asr images' / '3d asr images' / 'images' / 'Default_images' / 'default.png'
    user_image = dataset / '3d asr images' / '3d asr images' / 'images' / 'Added_images' / 'user.png'
    for path in (default_image, user_image):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'png fixture')
    shared_dataset = managed / 'company' / 'revisions' / 'data' / 'Processed_Dataset'
    shared_image = shared_dataset / default_image.relative_to(dataset)
    shared_image.parent.mkdir(parents=True, exist_ok=True)
    shared_image.write_bytes(default_image.read_bytes())
    (dataset / 'tools_reference.json').write_text(json.dumps({'tools':[{'id':'T1'}]}), encoding='utf-8')
    (shared_dataset / 'tools_reference.json').write_bytes((dataset / 'tools_reference.json').read_bytes())
    catalog = legacy / 'data' / 'spare_parts_catalog.json'
    catalog.write_text(json.dumps({'total_items_count':2}), encoding='utf-8')
    shared_catalog = managed / 'company' / 'revisions' / 'data' / catalog.name
    shared_catalog.parent.mkdir(parents=True, exist_ok=True); shared_catalog.write_bytes(catalog.read_bytes())
    default_docs = managed / 'company' / 'revisions' / 'documents' / 'index.json'
    default_docs.parent.mkdir(parents=True, exist_ok=True)
    default_docs.write_text(json.dumps({'schema_version':1,'files':[{'filename':'default.pdf'}]}), encoding='utf-8')
    default_video = legacy / 'media' / 'procedure_videos' / 'default.mp4'
    default_video.parent.mkdir(parents=True, exist_ok=True); default_video.write_bytes(b'default video')
    shared_video = managed / 'company' / 'revisions' / 'media' / 'procedure_videos' / default_video.name
    shared_video.parent.mkdir(parents=True, exist_ok=True); shared_video.write_bytes(default_video.read_bytes())
    video_meta = managed / 'company' / 'revisions' / 'data' / 'default_video_library.json'
    video_meta.parent.mkdir(parents=True, exist_ok=True); video_meta.write_text(json.dumps({'videos':{'default':{}}}), encoding='utf-8')
    local_video = legacy / 'media' / 'procedure_videos' / 'local.mp4'; local_video.write_bytes(b'local video')
    upload_root = legacy / 'media' / 'uploaded_documents'; upload_root.mkdir(parents=True)
    (upload_root / 'default.pdf').write_bytes(b'default document')
    (upload_root / 'user.pdf').write_bytes(b'user document')
    atomic_json(legacy / 'data' / 'users.json', {'users':[{'username':'captain','role':'admin','password':'hash'}]})
    secret = legacy / 'backend' / '.superadmin.json'; secret.parent.mkdir(parents=True, exist_ok=True); secret.write_bytes(b'protected')
    (legacy / 'data' / '.backups').mkdir(parents=True, exist_ok=True)
    (legacy / 'data' / '.backups' / 'old.json').write_bytes(b'backup')
    (legacy / 'media' / 'tts_cache').mkdir(parents=True, exist_ok=True)
    (legacy / 'media' / 'tts_cache' / 'audio.mp3').write_bytes(b'cache')
    (legacy / 'data' / 'vector_db').mkdir(parents=True, exist_ok=True)
    (legacy / 'data' / 'vector_db' / 'index.sqlite3').write_bytes(b'vector')

    plan = content.inventory()
    paths = {row['path'] for row in plan['files']}
    assert paths == {'data/users.json', 'data/Processed_Dataset/3d asr images/3d asr images/images/Added_images/user.png',
                     'media/procedure_videos/local.mp4', 'media/uploaded_documents/user.pdf'}
    assert not any(path == 'backend/.superadmin.json' or path.startswith(('data/.backups/', 'data/vector_db/', 'media/tts_cache/')) for path in paths)
    assert plan['dry_run']['shared_defaults'] == {'tools':1,'spares':2,'images':1,'documents':2,'videos':1,'processed_dataset_files':2}
    assert plan['dry_run']['actions']['source_files_deleted'] == 0
    assert plan['dry_run']['actions']['shared_default_files_copied'] == 0


def test_empty_reference_approval_and_registration_do_not_copy_defaults_into_ship(installation):
    legacy, managed = installation
    storage.ensure_root(managed)
    Repository().initialize()
    source = legacy / 'data' / 'Processed_Dataset' / 'tools_reference.json'
    source.parent.mkdir(parents=True, exist_ok=True); source.write_text(json.dumps({'tools':[{'id':'T1'}]}), encoding='utf-8')
    storage.ensure_root(managed)
    shared = managed / 'company' / 'revisions' / 'data' / 'Processed_Dataset' / source.name
    shared.parent.mkdir(parents=True, exist_ok=True); shared.write_bytes(source.read_bytes())
    before = content.sha(source)
    plan = content.inventory()
    assert plan['files'] == []
    content.initialize_references(plan['inventory_id'], {})
    operation = ships.register('Shared defaults ship', uid(), first_admin={'username':'captain','password':PASSWORD})
    restart()
    assert Repository().operation(operation['operation_id'])['state'] == 'complete'
    ship_dataset = storage.ship_root(operation['ship_id']) / 'images' / 'Processed_Dataset'
    assert not (ship_dataset / 'tools_reference.json').exists()
    assert content.sha(source) == before
    assert content.sha(shared) == before

def restart():
    storage.capture_startup_binding()
    ships.boot_verify()

def legacy_fixture(legacy):
    storage.ensure_root(storage.persistent_root())
    auth.add_user('fixture', 'captain', PASSWORD, 'Captain', 'admin')
    auth.add_user('fixture', 'tech', PASSWORD, 'Technician', 'user', ['logbook.write'])
    auth.add_user('fixture', 'unapproved', PASSWORD, 'Unapproved', 'user')
    data = legacy / 'data'
    samples = {
        'logbook.json': {'entries':[{'ser':701,'date_occurred':'2020-02-03','video':'/static/logbook_videos/a.mp4'}], 'next_ser':702,'deleted_maintenance':[]},
        'spares_stock.json':{'tracking_started':'2020-02-03','stock':{'p':7},'movements':[{'id':'old','delta':-2}], 'logbook_applied':{'701':{'p':2}}},
        'maintenance_schedule.json':{'initialized':True,'baseline_date':'2020-02-03','tasks':{'x':{'history':[{'date':'2020-01-01'}]}}},
        'documents.json':{'files':[{'id':14,'url':'/static/uploaded_documents/manual.pdf'}], 'next_id':15},
        'conversations.json':{'schema_version':1,'conversations':[{'id':'chat','user_id':'tech','messages':[],'created_at':'2020-02-03','updated_at':'2020-02-03'}, {'id':'orphan','user_id':'deleted-name','messages':[],'updated_at':'2019-01-01'}]},
        'video_library.json':{'videos':{hashlib.sha256(b'lesson.mp4').hexdigest()[:32]:{'name':'Lesson'}},'tags':{},'folders':{}}
    }
    for name,value in samples.items(): atomic_json(data/name,value)
    for name,value in {'media/logbook_videos/a.mp4':b'video','media/uploaded_documents/manual.pdf':b'pdf','media/procedure_videos/lesson.mp4':b'mp4','data/Processed_Dataset/safety_precautions.json':b'{"sections":[]}'}.items():
        path=legacy/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(value)
    # These fixture catalogues are shared Platform references, already outside
    # the ship inventory. Keep their source bytes in the fixture legacy root.
    shared = storage.persistent_root() / 'company' / 'revisions' / 'data' / 'Processed_Dataset'
    for path in (legacy / 'data' / 'Processed_Dataset').rglob('*.json'):
        target = shared / path.relative_to(legacy / 'data' / 'Processed_Dataset')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.read_bytes())
    return samples

def rehearsed(legacy):
    samples=legacy_fixture(legacy)
    registration=ships.register('Vessel', uid(), usernames=['captain','tech'], prepare=True)
    with storage_runtime.quiesce(): pass
    plan=migration.preview(registration['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    op=migration.rehearse(registration['operation_id'],plan['inventory_id'],decisions,uid())
    return registration,op,samples

def test_imports_create_no_storage(installation):
    legacy,root=installation
    before=content.tree_manifest(legacy)
    subprocess.run([sys.executable,'-B','-c','import auth,storage_resolver,platform_api,sessions'],check=True,env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)},cwd=legacy)
    assert not root.exists()
    assert before==content.tree_manifest(legacy)

def test_fresh_duplicate_restart_identity_and_all_paths(installation):
    key=uid()
    op=fresh(key=key)
    assert op['state']=='awaiting_restart'
    same=ships.register('Same display name',key,first_admin={'username':'captain','password':PASSWORD})
    assert same['ship_id']==op['ship_id']
    assert same['operation_id']==op['operation_id']
    with pytest.raises(ValueError): ships.register('Other',uid(),first_admin={'username':'other','password':PASSWORD})
    restart()
    assert Repository().operation(op['operation_id'])['state']=='complete'
    assert Repository().state()['active_ship_id']==op['ship_id']
    for key,(scope,_,_) in storage.SPECS.items():
        assert storage.resolve(key).is_relative_to(storage.ship_root(op['ship_id']) if scope=='ship' else installation[1]/'company')
    assert auth.verify_login('captain',PASSWORD,'admin').success
    assert auth.verify_login('company',PASSWORD,'admin').success

@pytest.mark.parametrize('failure', [PermissionError('denied'), OSError(28,'disk full')])
def test_registration_retry_reuses_identity_after_storage_failure(installation, failure):
    plan=content.inventory()
    content.initialize_references(plan['inventory_id'],{})
    key=uid()
    with patch.object(ships,'seed_references',side_effect=failure), pytest.raises(OSError):
        ships.register('Vessel',key,first_admin={'username':'captain','password':PASSWORD})
    failed=next(op for op in Repository().operations() if op['kind']=='registration')
    assert failed['state']=='incomplete'
    done=ships.register('Vessel',key,first_admin={'username':'captain','password':PASSWORD})
    assert done['ship_id']==failed['ship_id']
    restart()

def test_concurrent_registration_one_winner(installation):
    plan=content.inventory()
    content.initialize_references(plan['inventory_id'],{})
    def run(_):
        try: return ships.register('Same',uid(),first_admin={'username':'captain','password':PASSWORD})
        except ValueError: return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,range(2)))
    assert sum(result is not None for result in results)==1
    with Repository().connection() as db: assert db.execute('SELECT count(*) FROM ships').fetchone()[0]==1

def test_membership_scope_revocation_and_last_admin(installation):
    fresh(); restart()
    assert auth.add_user('captain','tech',PASSWORD,'Tech')[0]
    token,_=sessions.create_session('tech','user')
    device,_=runtime_security.issue_device('fixture-device','tech')
    assert runtime_security.device_session(device)
    ships.set_membership('tech',False)
    assert sessions.get_session(token) is None
    assert runtime_security.device_session(device) is None
    with pytest.raises(ValueError): sessions.create_session('tech','user')
    with pytest.raises(ValueError): ships.set_membership('captain',False)
    ships.set_membership('tech',True)
    assert auth.update_user_account('captain','tech','Tech','user',[])[0]
    assert Repository().membership('tech',storage.state()['active_ship_id'])
    assert auth.add_user('captain','other',PASSWORD,'Other')[0]
    wrong=storage.identity('other','user')
    wrong['ship_id']=uid()
    assert not storage.validate_session({'username':'other','role':'user',**wrong})

def test_account_journal_recovers_commit_and_username_reuse(installation):
    fresh(); restart()
    assert auth.add_user('captain','tech',PASSWORD,'Tech')[0]
    old=conversations.create('tech')
    with patch.object(ships,'_finish_accounts',side_effect=OSError('metadata denied')), pytest.raises(OSError):
        auth.delete_user('captain','tech')
    ships.recover_accounts()
    assert auth.add_user('captain','tech',PASSWORD,'New Tech')[0]
    assert conversations.list_for_user('tech')==[]
    with pytest.raises(KeyError): conversations.get(old['id'],'tech')

@pytest.mark.parametrize('name',['../bad','C:bad','/root','folder/../bad','folder.','NUL','a:stream','a\\..\\b'])
def test_path_normalization(installation,name):
    with pytest.raises(ValueError): storage.relative(name)

def test_bad_root_and_immutable_defaults(installation,monkeypatch):
    legacy,root=installation
    source=legacy/'Logo'/'NavikaLogo.png'
    approved={'approval_id':content.digest([{'path':'Logo/NavikaLogo.png','classification':'published'}]),
              'files':[{'path':'Logo/NavikaLogo.png','classification':'published','size':source.stat().st_size,'sha256':content.sha(source)}]}
    version=content.publish(approved,legacy)
    file=root/'defaults/published'/version/'files'/'Logo'/'NavikaLogo.png'
    before=file.read_bytes()
    with pytest.raises(ValueError): atomic_json(file,{'overwrite':True})
    assert file.read_bytes()==before
    with pytest.raises(ValueError): (storage.path('logbook').parent.parent.parent/'outside').write_text('bad')
    monkeypatch.setenv('NAVIKA_DATA_ROOT',str(installation[0]/'data/nested'))
    with pytest.raises(ValueError): storage.persistent_root()

def test_junction_rejected(installation):
    legacy,root=installation
    target=legacy/'outside'; target.mkdir()
    root.mkdir()
    junction=root/'company'
    if os.name=='nt':
        result=subprocess.run(['cmd','/c','mklink','/J',str(junction),str(target)],capture_output=True)
        assert result.returncode==0
    else: junction.symlink_to(target,target_is_directory=True)
    with pytest.raises(ValueError): Repository().initialize()
    assert list(target.iterdir())==[]

def test_migration_preserves_bytes_counts_links_and_ownership(installation):
    legacy,root=installation
    registration,op,samples=rehearsed(legacy)
    original=content.tree_manifest(legacy)
    assert op['state']=='rehearsed'
    assert original==content.tree_manifest(legacy)
    activated=migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id'])
    assert activated['state']=='awaiting_restart'
    restart()
    for name,key in [('logbook.json','logbook'),('spares_stock.json','stock'),('maintenance_schedule.json','maintenance'),('documents.json','documents'),('video_library.json','video_index')]:
        assert json.loads(storage.resolve(key).read_text())==samples[name]
    assert conversations.get('chat','tech')['account_id']==Repository().account('tech')['account_id']
    with pytest.raises(ValueError): sessions.create_session('unapproved','user')
    assert storage.resolve('document_files').joinpath('manual.pdf').read_bytes()==b'pdf'
    assert storage.resolve('videos').joinpath('lesson.mp4').read_bytes()==b'mp4'
    assert original==content.tree_manifest(legacy)
    backup=root/'backups'/op['operation_id']/'legacy'
    content.verify_tree(backup/'files',json.loads((backup/'manifest.json').read_text())['files'])

def test_migration_failure_and_rollback(installation):
    legacy,root=installation
    registration,op,_=rehearsed(legacy)
    original=content.tree_manifest(legacy)
    with patch.object(content,'publish',side_effect=OSError('full')),pytest.raises(OSError):
        migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id'])
    assert storage.state()['mode']=='legacy'
    assert original==content.tree_manifest(legacy)
    retry=migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id'])
    assert retry['state']=='awaiting_restart'
    restart()
    recovery.rollback(op['operation_id'],'company',PASSWORD)
    restart()
    assert storage.state()['mode']=='legacy'
    assert original==content.tree_manifest(legacy)
    assert Repository().operation(op['operation_id'])['state']=='rolled_back'

def test_corrupt_json_blocks_rehearsal(installation):
    legacy,_=installation
    legacy_fixture(legacy)
    (legacy/'data/spares_stock.json').write_text('{broken')
    op=ships.register('Vessel',uid(),usernames=['captain'],prepare=True)
    with storage_runtime.quiesce(): pass
    with pytest.raises(ValueError): migration.preview(op['operation_id'])
    assert (legacy/'data/spares_stock.json').read_text()=='{broken'

def test_reset_confirmation_backup_failure_restart_and_reregistration(installation):
    op=fresh(); restart()
    company=storage.resolve('company_credential').read_bytes()
    defaults=content.verify_defaults()
    token,_=sessions.create_session('captain','admin')
    capture=storage.resolve('recordings')/'recording.mp4'; capture.write_bytes(b'capture')
    preview=recovery.reset_preview('company',PASSWORD)
    assert preview['state']=='preview'
    with pytest.raises(ValueError): recovery.execute_reset(preview['operation_id'],'company',PASSWORD,'wrong')
    with patch.object(recovery,'backup_directory',side_effect=OSError('no space')),pytest.raises(OSError):
        recovery.execute_reset(preview['operation_id'],'company',PASSWORD,preview['payload']['confirmation'])
    assert capture.exists()
    reset=recovery.execute_reset(preview['operation_id'],'company',PASSWORD,preview['payload']['confirmation'])
    assert reset['state']=='awaiting_restart'
    assert not storage.ship_root(op['ship_id']).exists()
    assert sessions.get_session(token) is None
    with pytest.raises(ValueError): storage.resolve('logbook',writing=True)
    restart()
    assert storage.state()['active_ship_id'] is None
    assert storage.resolve('company_credential').read_bytes()==company
    assert content.verify_defaults()==defaults
    assert auth.verify_login('company',PASSWORD,'admin').success
    new=ships.register('Same display name',uid(),first_admin={'username':'captain','password':PASSWORD})
    assert new['ship_id']!=op['ship_id']
    restart()
    assert not (storage.resolve('recordings')/'recording.mp4').exists()

def test_reset_interrupted_after_quarantine_and_rollback(installation):
    op=fresh(); restart()
    preview=recovery.reset_preview('company',PASSWORD)
    original=content.tree_manifest(storage.ship_root(op['ship_id']))
    real_verify=content.verify_tree
    def interrupt(root,manifest):
        if 'quarantine' in Path(root).parts: raise OSError('interrupted')
        return real_verify(root,manifest)
    with patch.object(content,'verify_tree',side_effect=interrupt),pytest.raises(OSError):
        recovery.execute_reset(preview['operation_id'],'company',PASSWORD,preview['payload']['confirmation'])
    assert not storage.ship_root(op['ship_id']).exists()
    recovery.rollback(preview['operation_id'],'company',PASSWORD)
    restart()
    assert original==content.tree_manifest(storage.ship_root(op['ship_id']))
    assert Repository().operation(preview['operation_id'])['state']=='rolled_back'

def test_reset_expired_preview_and_unauthorized_company(installation):
    fresh(); restart()
    with pytest.raises(ValueError): recovery.reset_preview('captain',PASSWORD)
    op=recovery.reset_preview('company',PASSWORD)
    payload={**op['payload'],'expires_at':'2000-01-01T00:00:00+00:00'}
    Repository().update_operation(op['operation_id'],payload=payload)
    with pytest.raises(ValueError): recovery.execute_reset(op['operation_id'],'company',PASSWORD,payload['confirmation'])
    recovery.cancel_preview(op['operation_id'])
    assert not storage.state()['maintenance']
    with pytest.raises(ValueError): recovery.execute_reset(op['operation_id'],'company',PASSWORD,payload['confirmation'])

def test_cached_worker_and_media_range(installation):
    fresh(); restart()
    worker=storage_runtime.background(lambda: atomic_json(storage.path('logbook'),{'entries':[]}))
    directory=storage.resolve('videos')
    (directory/'sample.mp4').write_bytes(b'0123456789')
    (storage.resolve('image_base')/'Processed_Dataset/example.png').write_bytes(b'png')
    app=FastAPI()
    app.add_middleware(storage_runtime.StorageBoundary)
    app.mount('/static/procedure-videos',storage_runtime.ScopedStaticFiles('videos'))
    app.mount('/static/Processed_Dataset',storage_runtime.ScopedStaticFiles(processed=True))
    with TestClient(app) as client:
        response=client.get('/static/procedure-videos/sample.mp4',headers={'Range':'bytes=2-5'})
        assert response.status_code==206 and response.content==b'2345'
        assert client.get('/static/Processed_Dataset/example.png').content==b'png'
    op=recovery.reset_preview('company',PASSWORD)
    recovery.execute_reset(op['operation_id'],'company',PASSWORD,op['payload']['confirmation'])
    with pytest.raises(ValueError): worker()
    assert not storage.ship_root(op['ship_id']).exists()

def test_platform_http_role_boundary(installation):
    def company_dependency():
        if role[0]!='superadmin': raise HTTPException(403,'Company authority required')
        return {'username':'company','role':role[0]}
    role=['user']
    app=FastAPI()
    app.include_router(platform_api.create_router(company_dependency))
    with TestClient(app) as client:
        for candidate in ('user','admin','device'):
            role[0]=candidate
            assert client.post('/platform/registrations',json={'display_name':'Bad','request_key':uid()}).status_code==403
            assert client.post('/platform/reset/preview',json={'password':PASSWORD}).status_code==403
        role[0]='superadmin'
        assert client.get('/platform/status').status_code==200
        assert client.post('/platform/maintenance').status_code==200


def test_fresh_process_restart_verifies_journal(installation):
    storage.capture_startup_binding()
    op=fresh()
    code="import ship_registry; from platform_metadata import Repository; ship_registry.boot_verify(); assert Repository().state()['maintenance']==0"
    subprocess.run([sys.executable,'-B','-c',code],check=True,env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)},cwd=installation[0])
    assert Repository().operation(op['operation_id'])['state']=='complete'
    with pytest.raises(ValueError): storage.assert_epoch()

def test_process_lock_rejects_second_worker(installation):
    code="import storage_runtime,sys; storage_runtime.claim_worker(); print('LOCKED',flush=True); sys.stdin.readline()"
    env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)}
    first=subprocess.Popen([sys.executable,'-B','-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
    try:
        assert first.stdout.readline().strip()=='LOCKED'
        second=subprocess.run([sys.executable,'-B','-c','import storage_runtime; storage_runtime.claim_worker()'],capture_output=True,text=True,env=env)
        assert second.returncode!=0
        assert 'Another NAVIKA backend owns' in second.stderr
    finally:
        first.communicate(input='\n',timeout=10)
    released=subprocess.run([sys.executable,'-B','-c','import storage_runtime; storage_runtime.claim_worker()'],capture_output=True,text=True,env=env)
    assert released.returncode==0

def test_status_available_before_restart(installation):
    storage.capture_startup_binding()
    op=fresh()
    app=FastAPI()
    app.include_router(platform_api.create_router(lambda:{'username':'company','role':'superadmin'}))
    with TestClient(app) as client:
        result=client.get('/platform/status')
        assert result.status_code==200
        assert result.json()['restart_required']
        assert result.json()['installation']['active_ship_id']==op['ship_id']

def test_same_registration_key_concurrently_allocates_once(installation):
    plan=content.inventory()
    content.initialize_references(plan['inventory_id'],{})
    key=uid()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:ships.register('Same',key,first_admin={'username':'captain','password':PASSWORD}),range(2)))
    assert results[0]['ship_id']==results[1]['ship_id']
    assert Repository().state()['generation']==1

def test_account_crash_after_json_before_step_journal(installation):
    fresh(); restart()
    original=atomic_json
    def interrupted(*args,**kwargs):
        original(*args,**kwargs)
        if str(args[0]).endswith('users.json'): raise OSError('crashed after durable JSON')
    with patch('auth.atomic_json',side_effect=interrupted),pytest.raises(OSError):
        auth.add_user('captain','tech',PASSWORD,'Tech')
    assert storage.state()['maintenance']
    ships.recover_accounts()
    assert not storage.state()['maintenance']
    assert Repository().membership('tech',storage.state()['active_ship_id'])

def test_migration_retains_existing_persistent_device_secret(installation):
    legacy_fixture(installation[0])
    token,_=runtime_security.issue_device('headset','tech')
    old=json.loads(storage.resolve('devices').read_text())['devices']
    reg=ships.register('Vessel',uid(),usernames=['captain','tech'],prepare=True)
    with storage_runtime.quiesce(): pass
    plan=migration.preview(reg['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    op=migration.rehearse(reg['operation_id'],plan['inventory_id'],decisions,uid())
    migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id'])
    restart()
    new=json.loads(storage.resolve('devices').read_text())['devices']
    assert set(new)==set(old)
    assert runtime_security.device_session(token)['ship_id']==op['ship_id']
    ships.set_membership('tech',False)
    assert runtime_security.device_session(token) is None

def test_reset_failure_after_metadata_commit_can_resume(installation):
    fresh(); restart()
    op=recovery.reset_preview('company',PASSWORD)
    real=content.verify_defaults
    calls=[0]
    def fail_after_commit():
        calls[0]+=1
        if calls[0]==2: raise OSError('verification interrupted')
        return real()
    with patch.object(content,'verify_defaults',side_effect=fail_after_commit),pytest.raises(OSError):
        recovery.execute_reset(op['operation_id'],'company',PASSWORD,op['payload']['confirmation'])
    assert storage.state()['active_ship_id'] is None
    assert recovery.execute_reset(op['operation_id'],'company',PASSWORD,op['payload']['confirmation'])['state']=='awaiting_restart'
    restart()
    assert Repository().operation(op['operation_id'])['state']=='complete'

def test_reset_cannot_rollback_over_another_ship(installation):
    fresh(); restart()
    op=recovery.reset_preview('company',PASSWORD)
    recovery.execute_reset(op['operation_id'],'company',PASSWORD,op['payload']['confirmation'])
    restart()
    new=ships.register('Other',uid(),first_admin={'username':'new-captain','password':PASSWORD})
    restart()
    with pytest.raises(ValueError): recovery.rollback(op['operation_id'],'company',PASSWORD)
    assert storage.state()['active_ship_id']==new['ship_id']

def test_maintenance_audit_does_not_stale_migration_inventory(installation):
    import audit_log
    legacy_fixture(installation[0])
    audit_log.append('company','before')
    reg=ships.register('Vessel',uid(),usernames=['captain','tech'],prepare=True)
    with storage_runtime.quiesce(): pass
    before=content.inventory()
    audit_log.append('company','during-maintenance')
    after=content.inventory()
    assert before==after
    assert any(row['action']=='during-maintenance' for row in audit_log.read())

def test_managed_real_services_store_files_without_touching_defaults(installation):
    import documents, logbook, reference_videos, reference_content_store
    fresh(); restart()
    baseline=content.tree_manifest(installation[1]/'defaults/published')
    success,_,item=documents.add_document('captain','Manual','manual.pdf',b'%PDF-fixture')
    assert success
    assert storage.resolve('documents').exists()
    assert item['url'].startswith('/static/uploaded_documents/')
    assert logbook.add_entry('captain',{'defect':'Fixture'})[0]
    assert storage.resolve('logbook').exists()
    reference_videos.refresh_index()
    video=reference_videos.add_video('Lesson','',[],'.mp4',lambda path:path.write_bytes(b'fixture'),{'username':'captain','role':'admin'})
    assert (storage.resolve('videos')).is_dir()
    reference_content_store.write('safety',{'sections':[]})
    assert json.loads(storage.resolve('dataset').joinpath('safety_precautions.json').read_text())=={'sections':[]}
    assert baseline==content.tree_manifest(installation[1]/'defaults/published')

def test_schema_version_fails_closed(installation):
    Repository().initialize()
    with Repository().transaction() as db: db.execute('PRAGMA user_version=999')
    from platform_metadata import MetadataError
    with pytest.raises(MetadataError): Repository().initialize()

def test_managed_http_authentication_and_protected_media(installation):
    import ast
    import documents
    from fastapi import Header
    from typing import Optional
    fresh(); restart()
    auth.add_user('captain','tech',PASSWORD,'Tech')
    _,_,doc=documents.add_document('captain','Manual','fixture.pdf',b'0123456789')
    app=FastAPI(dependencies=[Depends(runtime_security.authorize_request)])
    tree=ast.parse(Path(__file__).with_name('rag_server.py').read_text(encoding='utf-8'))
    ns={**globals(), 'app':app,'Header':Header,'Optional':Optional}
    names={'get_current_session','require_superadmin','require_admin_role'}
    exec(compile(ast.Module(body=[node for node in tree.body if getattr(node,'name',None) in names],type_ignores=[]),'rag_server.py','exec'),ns)
    app.include_router(platform_api.create_router(ns['require_superadmin']))
    app.include_router(runtime_security.create_router(ns['require_admin_role'],ns['get_current_session']))
    app.mount('/static/uploaded_documents',storage_runtime.ScopedStaticFiles('document_files'))
    app.add_middleware(runtime_security.RuntimeSecurity)
    app.add_middleware(storage_runtime.StorageBoundary)
    tech,_=sessions.create_session('tech','user')
    admin,_=sessions.create_session('captain','admin')
    company,_=sessions.create_session('company','superadmin')
    with TestClient(app) as client:
        assert client.get(doc['url']).status_code==401
        assert client.get(doc['url'],headers={'Authorization':'Bearer '+tech,'Range':'bytes=2-5'}).content==b'2345'
        for token in (tech,admin):
            assert client.get('/platform/status',headers={'Authorization':'Bearer '+token}).status_code==403
        device=client.post('/security/devices',headers={'Authorization':'Bearer '+tech},json={'device_id':'any-user-headset'}).json()['token']
        assert runtime_security.device_session(device)
        assert client.get('/platform/status',headers={'Authorization':'Bearer '+device}).status_code==403
        assert client.post('/platform/reset/preview',headers={'Authorization':'Bearer '+admin},json={'password':PASSWORD}).status_code==403
        assert client.get('/platform/status',headers={'Authorization':'Bearer '+company}).status_code==200
        ships.set_membership('tech',False)
        assert client.get(doc['url'],headers={'Authorization':'Bearer '+tech}).status_code==401

def test_recording_flush_precedes_reset_writer_stop():
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock,call
    tree=ast.parse(Path(__file__).with_name('rag_server.py').read_text(encoding='utf-8'))
    function=next(node for node in tree.body if getattr(node,'name',None)=='_quiesce_ship_runtime')
    gateway=SimpleNamespace(stop=Mock(),_request=Mock(side_effect=[
        {'navika_cast':{'recording':{'active':True}}},{'ok':True},
        {'navika_cast':{'recording':{'active':False}}},None]))
    ns={'quest_gateway':gateway,'storage':storage}
    exec(compile(ast.Module(body=[function],type_ignores=[]),'rag_server.py','exec'),ns)
    ns['_quiesce_ship_runtime']()
    assert gateway._request.call_args_list[1]==call('POST','/v1/recording/stop',timeout=10)
    gateway.stop.assert_called_once()
    gateway.stop.reset_mock()
    gateway._request=Mock(side_effect=[{'navika_cast':{'recording':{'active':True}}},None])
    with pytest.raises(ValueError): ns['_quiesce_ship_runtime']()
    gateway.stop.assert_not_called()

def test_rollback_reopens_prepared_registration_and_blocks_later_reset(installation):
    import audit_log
    audit_log.append('company','before-metadata')
    _,op,_=rehearsed(installation[0])
    migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id']); restart()
    audit_log.append('company','after-activation')
    recovery.rollback(op['operation_id'],'company',PASSWORD); restart()
    audit_log.append('company','after-rollback')
    reg=Repository().operation(op['payload']['plan']['registration_id'])
    assert reg['state']=='incomplete'
    with storage_runtime.quiesce(): pass
    plan=migration.preview(reg['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    newer=migration.rehearse(reg['operation_id'],plan['inventory_id'],decisions,uid())
    migration.activate(newer['operation_id'],'company',PASSWORD,'ACTIVATE '+newer['ship_id']); restart()
    reset=recovery.reset_preview('company',PASSWORD)
    recovery.execute_reset(reset['operation_id'],'company',PASSWORD,reset['payload']['confirmation']); restart()
    assert {'before-metadata','after-activation','after-rollback'}.issubset({row['action'] for row in audit_log.read()})
    with pytest.raises(ValueError): recovery.rollback(newer['operation_id'],'company',PASSWORD)

def test_backups_cannot_be_reused_for_unrelated_bytes(installation):
    op=fresh(); restart()
    root=storage.ship_root(op['ship_id'])
    identifier=uid()
    recovery.backup_directory(root,identifier)
    (root/'reports/later.txt').write_bytes(b'new')
    with pytest.raises(ValueError): recovery.backup_directory(root,identifier)
    assert (root/'reports/later.txt').read_bytes()==b'new'

def test_journal_contains_no_credential_values(installation):
    fresh(); restart()
    auth.add_user('captain','tech',PASSWORD,'Tech')
    serialized=json.dumps(Repository().operations())
    assert PASSWORD not in serialized
    assert auth._load_users()[0]['password'] not in serialized

@pytest.mark.parametrize('suffix',['data. ','media.','backend '])
def test_windows_root_aliases_rejected(installation,monkeypatch,suffix):
    monkeypatch.setenv('NAVIKA_DATA_ROOT',str(installation[0]/suffix))
    with pytest.raises(ValueError): storage.persistent_root()

def test_existing_foreign_company_credential_never_adopted_or_overwritten(installation):
    Repository().initialize()
    target=installation[1]/'company/credentials/superadmin.json'
    atomic_json(target,{'username':'other-company','password':auth._hash_password(PASSWORD)},private=True)
    before=target.read_bytes()
    with pytest.raises(ValueError): ships.register('Wrong root',uid(),first_admin={'username':'captain','password':PASSWORD})
    assert target.read_bytes()==before
    assert auth.verify_login('company',PASSWORD,'admin').success
    assert Repository().state()['mode']=='legacy'

def test_unrecognized_root_is_not_adopted(installation):
    root=installation[1]
    root.mkdir()
    foreign=root/'unrelated.txt'
    foreign.write_bytes(b'preserve exactly')
    with patch('file_safety.restrict_file') as restrict:
        with pytest.raises(ValueError): Repository().initialize()
        restrict.assert_not_called()
    assert foreign.read_bytes()==b'preserve exactly'
    assert not (root/'company').exists()

def test_root_marker_and_metadata_identity_must_match(installation):
    fresh(); restart()
    marker=installation[1]/'storage_root.json'
    value=json.loads(marker.read_text())
    value['installation_id']=uid()
    marker.write_text(json.dumps(value))
    with pytest.raises(ValueError): ships.boot_verify()

def test_approved_guide_audio_and_pictures_survive_new_deployment(installation):
    import visual_guide_audio
    import reference_gallery
    legacy=installation[0]
    legacy_fixture(legacy)
    instruction='Guide step'
    atomic_json(legacy/'data/visual_guide_audio_manifest.json',{'entries':{'fixture:1:en':{
        'audio_file':'media/tts_cache/approved-guide.mp3',
        'instruction_sha256':hashlib.sha256(instruction.encode()).hexdigest()}}})
    cache=legacy/'media/tts_cache'
    cache.mkdir(parents=True)
    (cache/'approved-guide.mp3').write_bytes(b'ID3fixture')
    (cache/'transient.mp3').write_bytes(b'generated')
    picture='data/Processed_Dataset/3d asr images/3d asr images/images/Guide_images/manual.png'
    image=legacy/picture
    image.parent.mkdir(parents=True)
    image.write_bytes(b'fixture')
    reg=ships.register('Vessel',uid(),usernames=['captain','tech'],prepare=True)
    plan=migration.preview(reg['operation_id'])
    assert not any(row['path'].startswith('media/tts_cache/') for row in plan['files'])
    cache_hashes={path.name:content.sha(path) for path in cache.iterdir()}
    assert picture in {row['path'] for row in plan['files']}
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    op=migration.rehearse(reg['operation_id'],plan['inventory_id'],decisions,uid())
    migration.activate(op['operation_id'],'company',PASSWORD,'ACTIVATE '+op['ship_id']); restart()
    assert not visual_guide_audio.get_step_audio_payload('fixture',1,instruction)['audio_available']
    assert reference_gallery._build_index()[0][0]['category']=='Guide_images'
    assert {path.name:content.sha(path) for path in cache.iterdir()}==cache_hashes
    reset=recovery.reset_preview('company',PASSWORD)
    recovery.execute_reset(reset['operation_id'],'company',PASSWORD,reset['payload']['confirmation']); restart()
    ships.register('New deployment',uid(),first_admin={'username':'captain','password':PASSWORD}); restart()
    assert not visual_guide_audio.get_step_audio_payload('fixture',1,instruction)['audio_available']
    assert not (storage.resolve('tts_cache')/'transient.mp3').exists()
    assert (storage.resolve('image_base')/picture.removeprefix('data/')).exists()
