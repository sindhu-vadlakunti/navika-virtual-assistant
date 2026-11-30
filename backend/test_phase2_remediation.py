"""Regression tests for all seven Phase 2 review findings; disposable stores only."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
import pytest
from test_phase2_platform import installation
import test_phase2_platform as t
import storage_resolver as s
import storage_runtime as rt
import platform_recovery as rec
import ship_registry as ships
import migration_service as mig
import content_registry as content
import auth, conversations, runtime_security as security
from platform_metadata import Repository

class Crash(BaseException): pass

def reset_done():
    op=t.fresh();t.restart()
    preview=rec.reset_preview('company',t.PASSWORD)
    rec.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation'])
    t.restart()
    return op,preview

@pytest.mark.parametrize('stage', ['rollback_intent','rollback_source_moved','rollback_before_transaction','rollback_after_transaction'])
def test_rollback_resumes_each_transaction_boundary(installation,stage):
    ship,op=reset_done()
    def interrupt(name):
        if name==stage:raise Crash()
    with patch.object(rec,'checkpoint',interrupt),pytest.raises(Crash):
        rec.rollback(op['operation_id'],'company',t.PASSWORD)
    ships.boot_verify()
    assert s.state()['active_ship_id']==ship['ship_id']
    assert not s.state()['maintenance']
    assert Repository().operation(op['operation_id'])['state']=='rolled_back'

@pytest.mark.parametrize('stage',['rollback_directory','rollback_copy_chunk','rollback_file'])
def test_backup_restore_partial_resume(installation,stage):
    ship,op=reset_done()
    source=s.persistent_root()/'quarantine'/op['operation_id']/'ship'
    source.rename(source.with_name('held'))
    def interrupt(name):
        if name==stage:raise Crash()
    with patch.object(rec,'checkpoint',interrupt),pytest.raises(Crash):
        rec.rollback(op['operation_id'],'company',t.PASSWORD)
    ships.boot_verify()
    content.verify_tree(s.ship_root(ship['ship_id']),op['payload']['manifest'])
    assert Repository().operation(op['operation_id'])['state']=='rolled_back'

def test_unknown_partial_restore_bytes_fail_closed(installation):
    ship,op=reset_done()
    source=s.persistent_root()/'quarantine'/op['operation_id']/'ship'
    source.rename(source.with_name('held'))
    def interrupt(name):
        if name=='rollback_file':raise Crash()
    with patch.object(rec,'checkpoint',interrupt),pytest.raises(Crash):
        rec.rollback(op['operation_id'],'company',t.PASSWORD)
    unexpected=s.ship_root(ship['ship_id'])/'unknown.txt'
    unexpected.write_bytes(b'preserve')
    with pytest.raises(ValueError): ships.boot_verify()
    assert unexpected.read_bytes()==b'preserve'
    assert s.state()['maintenance']

@pytest.mark.parametrize('stage',['boot_before_transaction','boot_after_transaction'])
def test_boot_finalization_atomic(installation,stage):
    op=t.fresh()
    def interrupt(name):
        if name==stage:raise Crash()
    with patch.object(rec,'checkpoint',interrupt),pytest.raises(Crash): ships.boot_verify()
    current=Repository().operation(op['operation_id'])
    with Repository().connection() as db: status=db.execute('SELECT status FROM ships').fetchone()[0]
    if current['state']=='complete':
        assert status=='ready' and not s.state()['maintenance']
    ships.boot_verify()
    assert Repository().operation(op['operation_id'])['state']=='complete'
    assert not s.state()['maintenance']

def test_old_split_commit_state_recovered(installation):
    op=t.fresh()
    Repository().update_operation(op['operation_id'],state='complete',step='restart_verified')
    ships.boot_verify()
    with Repository().connection() as db: assert db.execute('SELECT status FROM ships').fetchone()[0]=='ready'
    assert not s.state()['maintenance']

@pytest.mark.parametrize('damage',['missing-root','missing-file','changed-file','extra-file','backup-corrupt','source-present'])
def test_reset_artifacts_required_before_completion(installation,damage):
    op=t.fresh();t.restart()
    preview=rec.reset_preview('company',t.PASSWORD)
    rec.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation'])
    root=s.persistent_root()/'quarantine'/preview['operation_id']/'ship'
    first=next(path for path in content.walk(root))
    if damage=='missing-root':root.rename(root.with_name('held'))
    elif damage=='missing-file':first.rename(first.with_name('held'))
    elif damage=='changed-file':first.write_bytes(b'corrupt')
    elif damage=='extra-file':(root/'unexpected').write_bytes(b'extra')
    elif damage=='backup-corrupt':
        backup=s.persistent_root()/'backups'/preview['operation_id']/'ship/files'/preview['payload']['manifest'][0]['path']
        backup.write_bytes(b'bad')
    elif damage=='source-present':s.ship_root(op['ship_id']).mkdir()
    with pytest.raises(ValueError):ships.boot_verify()
    assert Repository().operation(preview['operation_id'])['state']=='awaiting_restart'
    assert s.state()['maintenance']

def test_revocation_survives_rollback_and_legacy_file_unchanged(installation):
    legacy=installation[0];t.legacy_fixture(legacy)
    token,_=security.issue_device('headset','tech')
    original=(legacy/'backend/.devices.json').read_bytes()
    reg=ships.register('Vessel',t.uid(),usernames=['captain','tech'],prepare=True)
    plan=mig.preview(reg['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    op=mig.rehearse(reg['operation_id'],plan['inventory_id'],decisions,t.uid())
    mig.activate(op['operation_id'],'company',t.PASSWORD,'ACTIVATE '+op['ship_id']);t.restart()
    security.revoke_device('headset')
    rec.rollback(op['operation_id'],'company',t.PASSWORD);t.restart()
    assert security.device_session(token) is None
    renewed,_=security.issue_device('headset','tech')
    assert security.device_session(renewed)
    assert (legacy/'backend/.devices.json').read_bytes()==original

def test_company_conversations_survive_migration_reset_and_rollback(installation):
    legacy=installation[0];t.legacy_fixture(legacy)
    company_chat=conversations.create('company')
    reg=ships.register('Vessel',t.uid(),usernames=['captain','tech'],prepare=True)
    plan=mig.preview(reg['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    op=mig.rehearse(reg['operation_id'],plan['inventory_id'],decisions,t.uid())
    assert 'company' not in op['payload']['orphan_owners']
    mig.activate(op['operation_id'],'company',t.PASSWORD,'ACTIVATE '+op['ship_id']);t.restart()
    assert conversations.get(company_chat['id'],'company')
    assert not Repository().membership('company',op['ship_id'])
    assert all(row['user_id']!='company' for row in json.loads(s.resolve('conversations').read_text())['conversations'])
    new=conversations.create('company')
    rec.rollback(op['operation_id'],'company',t.PASSWORD);t.restart()
    assert conversations.get(new['id'],'company')
    # Fresh rehearsal preserves the already authoritative company history.
    with rt.quiesce(): pass
    plan=mig.preview(reg['operation_id'])
    decisions={row['path']:'revision' for row in plan['files'] if row['classification'] is None}
    newer=mig.rehearse(reg['operation_id'],plan['inventory_id'],decisions,t.uid())
    mig.activate(newer['operation_id'],'company',t.PASSWORD,'ACTIVATE '+op['ship_id']);t.restart()
    reset=rec.reset_preview('company',t.PASSWORD)
    rec.execute_reset(reset['operation_id'],'company',t.PASSWORD,reset['payload']['confirmation']);t.restart()
    assert conversations.get(new['id'],'company')
    assert conversations.get(company_chat['id'],'company')

def test_nested_windows_root_refused_before_acl(installation,monkeypatch):
    ship=t.fresh();t.restart()
    outer=s.persistent_root()
    nested=s.ship_root(ship['ship_id'])/'reports/inner'
    monkeypatch.setenv('NAVIKA_DATA_ROOT',str(nested).swapcase() if os.name=='nt' else str(nested))
    with patch('file_safety.restrict_file') as acl,pytest.raises(ValueError):Repository().initialize()
    acl.assert_not_called()
    assert not nested.exists()
    monkeypatch.setenv('NAVIKA_DATA_ROOT',str(outer))
    marker=s.ensure_root()
    child=outer/'somewhere'
    child.mkdir()
    (child/'storage_root.json').write_text(json.dumps({**marker,'installation_id':t.uid()}))
    with patch('file_safety.restrict_file') as acl,pytest.raises(ValueError):Repository().initialize()
    acl.assert_not_called()

@pytest.mark.parametrize('tool',['import_ietm_media.py','dedupe_gallery_images.py'])
def test_gallery_tools_managed_refusal(installation,tool):
    t.fresh();t.restart()
    script=Path(__file__).resolve().parents[1]/'scripts'/tool
    before=content.tree_manifest(installation[0])
    result=subprocess.run([sys.executable,'-B',str(script),'--apply'],capture_output=True,text=True)
    assert result.returncode!=0
    assert 'disabled in managed mode' in result.stderr
    assert content.tree_manifest(installation[0])==before
    result=subprocess.run([sys.executable,'-B',str(script),'--dry-run'],capture_output=True,text=True)
    assert 'disabled in managed mode' not in result.stderr
    assert content.tree_manifest(installation[0])==before


@pytest.mark.parametrize('tool',['import_ietm_media.py','dedupe_gallery_images.py'])
def test_gallery_legacy_behavior_and_readonly_dryrun(installation,monkeypatch,tool):
    spec=importlib.util.spec_from_file_location('gallery_fixture_'+tool.replace('.','_'),Path(__file__).resolve().parents[1]/'scripts'/tool)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    legacy=installation[0]
    monkeypatch.setattr(module,'PROJECT_ROOT',legacy)
    folder=legacy/'data/gallery';folder.mkdir(parents=True)
    if tool=='import_ietm_media.py':
        source=legacy/'source.png';source.write_bytes(b'fixture')
        target=folder/'new'
        module.copy_if_new(source,target,True,{})
        assert not target.exists()
        module.copy_if_new(source,target,False,{})
        assert (target/'source.png').read_bytes()==b'fixture'
    else:
        (folder/'Page1_Img1.png').write_bytes(b'fixture');(folder/'Page2_Img1.png').write_bytes(b'fixture')
        monkeypatch.setattr(module,'QUARANTINE_ROOT',legacy/'data/quarantine')
        before=content.tree_manifest(legacy)
        module.dedupe_within_folders([folder],True)
        assert before==content.tree_manifest(legacy)
        module.dedupe_within_folders([folder],False)
        assert len(list(folder.glob('*.png')))==1
        assert len(list((legacy/'data/quarantine').rglob('*.png')))==1

def test_company_history_http_after_reset(installation):
    from fastapi import FastAPI,Depends,Header,HTTPException
    from fastapi.testclient import TestClient
    import conversation_api,sessions
    op=t.fresh();t.restart()
    chat=conversations.create('company')
    preview=rec.reset_preview('company',t.PASSWORD)
    rec.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    def signed_in(authorization:str=Header(default='')):
        session=sessions.get_session(authorization[7:]) if authorization.startswith('Bearer ') else None
        if not session:raise HTTPException(401)
        return session
    def admin(session=Depends(signed_in)):
        if session['role'] not in ('admin','superadmin'):raise HTTPException(403)
        return session
    app=FastAPI()
    app.include_router(conversation_api.create_router(signed_in,admin))
    app.add_middleware(security.RuntimeSecurity)
    app.add_middleware(rt.StorageBoundary)
    token,_=sessions.create_session('company','superadmin')
    with TestClient(app) as client:
        response=client.get('/assistant/conversations',headers={'Authorization':'Bearer '+token})
        assert response.status_code==200 and response.json()['conversations'][0]['id']==chat['id']
        assert client.get('/assistant/conversations').status_code in (401,503)

def test_old_reset_finalization_state_recovered(installation):
    _,op=reset_done()
    with Repository().transaction() as db:
        db.execute("DELETE FROM platform_values WHERE key='finalized_generation'")
        db.execute('UPDATE installation SET maintenance=1')
    ships.boot_verify()
    assert not s.state()['maintenance']

def test_completed_generation_does_not_clear_explicit_maintenance(installation):
    reset_done()
    Repository().set_maintenance(True)
    ships.boot_verify()
    assert s.state()['maintenance']
