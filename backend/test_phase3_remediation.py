"""Final five-finding regressions: real files/SQLite/HTTP in disposable installations."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from test_imports import imported, delivery, write_manifest, app, Crash
from test_phase2_platform import installation
import test_phase2_platform as t
import import_contract as contract
import import_store as store
import storage_resolver as storage
import platform_recovery as recovery
from platform_metadata import Repository
import sessions


@pytest.mark.parametrize('area',['inbox-partial','inbox-ready','work','published','quarantine','backup'])
def test_payload_markers_do_not_block_initialization_or_worker_start(imported,area):
    ship=storage.state()['active_ship_id'];identifier=t.uid()
    locations={
        'inbox-partial':store.inbox()/(identifier+'.partial'),
        'inbox-ready':store.inbox()/identifier,
        'work':storage.resolve('import_work')/identifier/'dataset',
        'published':store.dataset_root(ship,t.uid(),identifier),
        'quarantine':storage.persistent_root()/'quarantine'/identifier/'ship/imports/staging/inbox'/identifier,
        'backup':storage.persistent_root()/'backups'/identifier/'ship/files/imports/staging/work'/identifier,
    }
    folder=locations[area];folder.mkdir(parents=True)
    marker=folder/'storage_root.json';marker.write_bytes(b'{ unfinished payload')
    Repository().initialize()
    subprocess.run([sys.executable,'-B','-c','import storage_runtime,ship_registry; storage_runtime.claim_worker(); ship_registry.boot_verify()'],
                   env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)},check=True,capture_output=True)
    assert marker.read_bytes()==b'{ unfinished payload'
    assert all(row['candidate_id']!=identifier+'.partial' for row in store.discovery())


@pytest.mark.parametrize('filename',['storage_root.json','platform.sqlite3','backend.lock'])
def test_completed_control_filenames_remain_forbidden(imported,filename):
    root,manifest=delivery()
    manifest['files'][0]['path']='documents/'+filename
    write_manifest(root,manifest)
    with pytest.raises(ValueError,match='Reserved platform filename'):store.receive(manifest['package_id'])
    assert store.receipts()[0]['status']=='rejected'


@pytest.mark.parametrize('filename',['storage_root.json','platform.sqlite3','backend.lock'])
def test_unlisted_control_file_is_rejected_only_at_intake(imported,filename):
    root,manifest=delivery();(root/filename).write_bytes(b'{ unapproved payload')
    Repository().initialize()
    with pytest.raises(ValueError,match='unexpected package files'):store.receive(manifest['package_id'])
    assert store.receipts()[0]['status']=='rejected'
    assert (root/filename).read_bytes()==b'{ unapproved payload'


@pytest.mark.parametrize('inside_payload',[False,True])
def test_real_nested_roots_still_rejected(imported,monkeypatch,inside_payload):
    outer=storage.persistent_root()
    if inside_payload:
        nested=store.inbox()/(t.uid()+'.partial')/'other-installation'
        monkeypatch.setenv('NAVIKA_DATA_ROOT',str(nested).swapcase() if os.name=='nt' else str(nested))
        with patch('file_safety.restrict_file') as acl,pytest.raises(ValueError):Repository().initialize()
        acl.assert_not_called();assert not nested.exists()
    else:
        nested=outer/'other-installation';nested.mkdir()
        identity=json.loads((outer/'storage_root.json').read_text());identity['installation_id']=t.uid()
        (nested/'storage_root.json').write_text(json.dumps(identity))
        with patch('file_safety.restrict_file') as acl,pytest.raises(ValueError):Repository().initialize()
        acl.assert_not_called()


def test_payload_junction_is_not_exempted(imported):
    source=imported[0]/'outside';source.mkdir()
    link=store.inbox()/(t.uid()+'.partial');link.parent.mkdir(parents=True)
    if os.name=='nt':
        result=subprocess.run(['cmd','/c','mklink','/J',str(link),str(source)],capture_output=True)
        assert result.returncode==0
    else:link.symlink_to(source,target_is_directory=True)
    with pytest.raises(ValueError,match='reparse'):Repository().initialize()


def test_nested_marker_case_alias_remains_protected(imported):
    nested=storage.persistent_root()/'other';nested.mkdir()
    marker=json.loads((storage.persistent_root()/'storage_root.json').read_text());marker['installation_id']=t.uid()
    (nested/('STORAGE_ROOT.JSON' if os.name=='nt' else 'storage_root.json')).write_text(json.dumps(marker))
    with pytest.raises(ValueError,match='another NAVIKA'):Repository().initialize()


@pytest.mark.parametrize('method,extra',[('GET',{}),('HEAD',{}),('GET',{'Range':'bytes=0-3'})])
def test_restored_mtime_same_identity_corruption_denied_over_http(imported,method,extra):
    root,manifest=delivery(assets={'documents/manual.pdf':b'%PDF-1.4\noriginal'})
    store.receive(manifest['package_id'])
    token,_=sessions.create_session('captain','admin')
    url='/imports/sources/'+manifest['source']['ship_id']+'/packages/'+manifest['package_id']+'/assets/asset-0'
    headers={'Authorization':'Bearer '+token,**extra}
    with TestClient(app()) as client:
        assert client.request(method,url,headers=headers).status_code==(206 if extra else 200)
        file,_=store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')
        before=file.stat();original=file.read_bytes()
        file.write_bytes(original[:-1]+b'X');os.utime(file,ns=(before.st_atime_ns,before.st_mtime_ns))
        after=file.stat()
        assert (after.st_size,after.st_mtime_ns,after.st_ino)==(before.st_size,before.st_mtime_ns,before.st_ino)
        if os.name=='nt':assert before.st_ctime_ns==after.st_ctime_ns
        with pytest.raises(ValueError,match='integrity'):store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')
        response=client.request(method,url,headers=headers)
        assert response.status_code==409 and response.content!=original[:-1]+b'X'


def interrupted(stage):
    data=b'\0\0\0\x18ftypisom'+b'x'*(3*1024*1024)
    root,manifest=delivery(assets={'videos/clip.mp4':data})
    video_part=hashlib.sha256(b'videos/clip.mp4').hexdigest()+'.part'
    def stop(name):
        if name!=stage:return
        if stage=='import_copy_chunk':
            partial=next(iter(storage.resolve('import_work').rglob(video_part)),None)
            if partial is None or partial.stat().st_size>=len(data):return
        raise Crash()
    with patch.object(store,'checkpoint',stop),pytest.raises(Crash):store.receive(manifest['package_id'])
    row=store.packages()[0]
    if stage!='import_copy_chunk':root.rename(root.with_name(root.name+'.held'))
    return manifest,row


def reset_and_rollback():
    preview=recovery.reset_preview('company',t.PASSWORD)
    recovery.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    recovery.rollback(preview['operation_id'],'company',t.PASSWORD);t.restart()
    return preview


@pytest.mark.parametrize('stage',['import_copy_chunk','import_before_move','import_after_move'])
@pytest.mark.parametrize('resume_mode',['explicit','startup'])
def test_pending_import_survives_reset_rollback(imported,stage,resume_mode):
    manifest,row=interrupted(stage)
    old_generation=storage.state()['generation']
    reset_and_rollback()
    restored=store.packages()[0];op=Repository().operation(row['operation_id'])
    assert restored['status']=='publishing' and restored['operation_id']==row['operation_id']
    assert op['state'] in ('import_copying','import_publishing')
    assert op['payload']['generation']==storage.state()['generation']>old_generation
    assert op['recovery_status']=='rollback_verified'
    if resume_mode=='explicit':store.resume(op['operation_id'])
    else:
        subprocess.run([sys.executable,'-B','-c','import storage_resolver,ship_registry,import_store; storage_resolver.capture_startup_binding(); ship_registry.boot_verify(); import_store.recover_pending()'],
                       env={**os.environ,'PYTHONPATH':str(Path(__file__).parent)},check=True,capture_output=True)
    store.resume(op['operation_id'])
    assert len(store.packages())==1 and store.packages()[0]['status']=='published'
    published=store.dataset_root(storage.state()['active_ship_id'],manifest['source']['ship_id'],manifest['package_id'])
    assert len([file for file in published.rglob('*') if file.is_file()])==3
    assert store.asset(manifest['source']['ship_id'],manifest['package_id'],'asset-0')[0].stat().st_size==manifest['files'][0]['size']


@pytest.mark.parametrize('damage',['partial','dataset'])
def test_rollback_does_not_rebind_unknown_import_bytes(imported,damage):
    manifest,row=interrupted('import_copy_chunk' if damage=='partial' else 'import_before_move')
    work=storage.resolve('import_work')/row['operation_id']
    file=next(work.rglob('*.part')) if damage=='partial' else work/'dataset/videos/clip.mp4'
    file.write_bytes(b'unknown')
    preview=recovery.reset_preview('company',t.PASSWORD)
    recovery.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    generation=storage.state()['generation']
    with pytest.raises(ValueError):recovery.rollback(preview['operation_id'],'company',t.PASSWORD)
    assert storage.state()['generation']==generation and storage.state()['maintenance']
    op=Repository().operation(row['operation_id'])
    assert op['state']=='quarantined' and op['payload']['generation']<generation
    assert file.read_bytes()==b'unknown'


def test_unrelated_stale_operation_is_not_rebound(imported):
    manifest,good=interrupted('import_before_move')
    _,stale=interrupted('import_before_move')
    op=Repository().operation(stale['operation_id']);op['payload']['generation']-=1
    Repository().update_operation(op['operation_id'],payload=op['payload'])
    reset_and_rollback()
    assert Repository().operation(stale['operation_id'])['payload']['generation']==op['payload']['generation']
    with pytest.raises(ValueError,match='older storage generation'):store.resume(stale['operation_id'])
    store.resume(good['operation_id'])
    assert store.package(storage.state()['active_ship_id'],manifest['package_id'])['status']=='published'


def test_old_snapshot_with_pending_imports_cannot_silently_strand_them(imported):
    interrupted('import_before_move')
    snapshot=Repository().logical_snapshot();snapshot.pop('pending_import_operations')
    before=Repository().state()
    with pytest.raises(__import__('platform_metadata').MetadataError,match='lacks pending import journals'):
        Repository().restore_logical(snapshot)
    assert Repository().state()==before


@pytest.mark.parametrize('stage',['rollback_before_transaction','rollback_after_transaction'])
def test_import_rebinding_is_atomic_with_rollback(imported,stage):
    manifest,row=interrupted('import_before_move')
    preview=recovery.reset_preview('company',t.PASSWORD)
    recovery.execute_reset(preview['operation_id'],'company',t.PASSWORD,preview['payload']['confirmation']);t.restart()
    def stop(name):
        if name==stage:raise Crash()
    with patch.object(recovery,'checkpoint',stop),pytest.raises(Crash):recovery.rollback(preview['operation_id'],'company',t.PASSWORD)
    t.restart();store.recover_pending()
    assert store.packages()[0]['status']=='published' and len(store.packages())==1


def test_migration_rollback_does_not_rebind_rejected_ship_imports(installation):
    _,migration,_=t.rehearsed(installation[0])
    __import__('migration_service').activate(migration['operation_id'],'company',t.PASSWORD,'ACTIVATE '+migration['ship_id']);t.restart();store.initialize()
    _,row=interrupted('import_before_move');generation=Repository().operation(row['operation_id'])['payload']['generation']
    recovery.rollback(migration['operation_id'],'company',t.PASSWORD);t.restart();store.recover_pending()
    assert storage.state()['mode']=='legacy'
    assert Repository().operation(row['operation_id'])['payload']['generation']==generation
    with Repository().connection() as db:
        assert db.execute('SELECT status FROM import_packages WHERE operation_id=?',(row['operation_id'],)).fetchone()[0]=='quarantined'


FAMILIES=list(contract.OFFICE_FAMILIES)
TYPE_NS='http://schemas.openxmlformats.org/package/2006/content-types'
REL_NS='http://schemas.openxmlformats.org/package/2006/relationships'


def office_parts(mime):
    main,kind=contract.OFFICE_FAMILIES[mime]
    return {
        '[Content_Types].xml':f'<Types xmlns="{TYPE_NS}"><Override PartName="/{main}" ContentType="{kind}"/></Types>'.encode(),
        '_rels/.rels':f'<Relationships xmlns="{REL_NS}"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="{main}"/></Relationships>'.encode(),
        main:b'<?xml version="1.0"?><document/>',
    }


def office_delivery(mime,parts,extras=None):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as archive:
        for name,data in parts.items():archive.writestr(name,data)
        if extras:extras(archive)
    value=stream.getvalue();extension=next(iter(contract.MEDIA[mime]))
    root,manifest=delivery(assets={'documents/placeholder.txt':b'placeholder'})
    (root/'documents/placeholder.txt').unlink()
    name='documents/normal'+extension;(root/name).write_bytes(value)
    manifest['files'][0].update(path=name,mime=mime,size=len(value),sha256=hashlib.sha256(value).hexdigest())
    manifest['counts']['bytes']=len(value);write_manifest(root,manifest)
    return root,manifest


@pytest.mark.parametrize('mime',FAMILIES)
def test_normal_nonmacro_office_container_publishes(imported,mime):
    root,manifest=office_delivery(mime,office_parts(mime))
    before={file.relative_to(root).as_posix() for file in root.rglob('*') if file.is_file()}
    assert store.receive(manifest['package_id'])['status']=='published'
    assert {file.relative_to(root).as_posix() for file in root.rglob('*') if file.is_file()}==before


@pytest.mark.parametrize('mime,macro_type',[
    (FAMILIES[0],'application/vnd.ms-word.document.macroEnabled.main+xml'),
    (FAMILIES[1],'application/vnd.ms-excel.sheet.macroEnabled.main+xml'),
    (FAMILIES[2],'application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml'),
])
def test_renamed_macro_enabled_office_family_rejected(imported,mime,macro_type):
    parts=office_parts(mime)
    parts['[Content_Types].xml']=parts['[Content_Types].xml'].replace(contract.OFFICE_FAMILIES[mime][1].encode(),macro_type.encode())
    _,manifest=office_delivery(mime,parts)
    with pytest.raises(ValueError,match='Macro-enabled'):store.receive(manifest['package_id'])


@pytest.mark.parametrize('part',['word/vbaProject.bin','xl/vbaProjectSignature.bin','ppt/VBAPROJECTSIGNATUREAGILE.BIN','word/vbaData.xml','xl/macrosheets/sheet1.xml'])
def test_vba_parts_rejected_independently_of_main_content_type(imported,part):
    mime=FAMILIES[0];parts=office_parts(mime);parts[part]=b'synthetic VBA part'
    _,manifest=office_delivery(mime,parts)
    with pytest.raises(ValueError,match='VBA/macro'):store.receive(manifest['package_id'])


@pytest.mark.parametrize('bad',['vba-type','vba-relationship','macro-relationship','wrong-family','malformed-types','malformed-rels','doctype','utf16-doctype','missing-main','missing-root-rels','unsafe-member','duplicate-member','xml-limit','total-xml-limit','member-limit','expanded-limit'])
def test_office_metadata_and_archive_limits(imported,bad):
    mime=FAMILIES[0];parts=office_parts(mime);extras=None
    if bad=='vba-type':parts['[Content_Types].xml']=parts['[Content_Types].xml'].replace(b'</Types>',b'<Default Extension="bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>')
    elif bad in ('vba-relationship','macro-relationship'):
        kind='vbaProject' if bad=='vba-relationship' else 'macroSheet'
        parts['word/_rels/document.xml.rels']=f'<Relationships xmlns="{REL_NS}"><Relationship Id="macro" Type="http://schemas.microsoft.com/office/{kind}" Target="macro.bin"/></Relationships>'.encode()
    elif bad=='wrong-family':parts=office_parts(FAMILIES[1])
    elif bad=='malformed-types':parts['[Content_Types].xml']=b'<Types'
    elif bad=='malformed-rels':parts['_rels/.rels']=b'<Relationships'
    elif bad=='doctype':parts['[Content_Types].xml']=b'<!DOCTYPE Types [<!ENTITY x "payload">]>'+parts['[Content_Types].xml']
    elif bad=='utf16-doctype':parts['[Content_Types].xml']=('<!DOCTYPE Types [<!ENTITY x "payload">]>'+parts['[Content_Types].xml'].decode()).encode('utf-16')
    elif bad=='missing-main':del parts['word/document.xml']
    elif bad=='missing-root-rels':del parts['_rels/.rels']
    elif bad=='unsafe-member':parts['../escape.bin']=b'escape'
    elif bad=='duplicate-member':parts['WORD/DOCUMENT.XML']=b'duplicate'
    elif bad=='xml-limit':parts['[Content_Types].xml']+=b' '*(contract.OFFICE_MAX_XML_BYTES+1)
    elif bad=='total-xml-limit':
        xml=f'<Relationships xmlns="{REL_NS}"/>'.encode()
        for index in range(9):parts[f'word/_rels/part{index}.xml.rels']=xml+b' '*(contract.OFFICE_MAX_XML_BYTES-len(xml))
    elif bad=='member-limit':
        def extras(archive):
            for index in range(contract.OFFICE_MAX_MEMBERS):archive.writestr(f'docProps/part{index}.xml',b'')
    elif bad=='expanded-limit':
        def extras(archive):
            with archive.open('word/bomb.xml','w') as output:
                for _ in range(contract.OFFICE_MAX_EXPANDED_BYTES//(1024*1024)):output.write(b'\0'*(1024*1024))
                output.write(b'X')
    root,manifest=office_delivery(mime,parts,extras)
    with pytest.raises(ValueError):store.receive(manifest['package_id'])
    assert not (root/'word').exists()  # ZIP contents were never extracted.


@pytest.mark.parametrize('encoding',['utf-16','utf-16-le','utf-16-be','utf-32','utf-32-le','utf-32-be','invalid-utf8','utf8-bom'])
def test_non_utf8_manifests_rejected_with_valid_raw_digest(imported,encoding):
    root,manifest=delivery()
    text=json.dumps(manifest)
    raw=b'\xff\xfeinvalid' if encoding=='invalid-utf8' else b'\xef\xbb\xbf'+text.encode() if encoding=='utf8-bom' else text.encode(encoding)
    (root/'manifest.json').write_bytes(raw);(root/'manifest.sha256').write_text(hashlib.sha256(raw).hexdigest())
    with pytest.raises(ValueError,match='Invalid manifest JSON'):store.receive(manifest['package_id'])
    assert not store.packages()


@pytest.mark.parametrize('manifest_newline,digest_newline',[(False,False),(True,False),(False,True),(True,True)])
def test_utf8_digest_preserves_exact_bytes(imported,manifest_newline,digest_newline):
    root,manifest=delivery(name='INS नाविका')
    raw=json.dumps(manifest,ensure_ascii=False,indent=4).encode('utf-8')+(b'\n' if manifest_newline else b'')
    digest=hashlib.sha256(raw).hexdigest()
    (root/'manifest.json').write_bytes(raw);(root/'manifest.sha256').write_text(digest+('\n' if digest_newline else ''))
    assert contract.read_manifest(root)[1]==digest
    assert store.receive(manifest['package_id'])['digest']==digest
    assert store.read_dataset(manifest['source']['ship_id'],manifest['package_id'])[1].joinpath('manifest.json').read_bytes()==raw


def test_reformatting_manifest_cannot_reuse_published_uuid(imported):
    root,manifest=delivery();original=store.receive(manifest['package_id'])
    raw=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()
    (root/'manifest.json').write_bytes(raw);(root/'manifest.sha256').write_text(hashlib.sha256(raw).hexdigest())
    with pytest.raises(ValueError,match='different digest'):store.receive(manifest['package_id'])
    assert len(store.packages())==1 and store.packages()[0]['digest']==original['digest']
