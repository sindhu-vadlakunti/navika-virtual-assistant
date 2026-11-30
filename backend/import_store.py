"""Journaled package intake and read-only imported datasets, isolated from domain stores."""
import hashlib
import json
import os
import sqlite3
import uuid
from pathlib import Path
import content_registry as content
import import_contract as contract
import storage_resolver as storage
import storage_runtime
from platform_metadata import Repository, now
from file_safety import restrict_file

def checkpoint(stage): pass

def context():
    repo=Repository()
    current=storage.assert_epoch()
    if current['mode']!='managed' or not current['active_ship_id']:
        raise contract.PackageError('Register a local ship before receiving imported packages')
    with repo.connection() as db:
        ship=db.execute('SELECT ship_id,display_name,status FROM ships WHERE ship_id=?',(current['active_ship_id'],)).fetchone()
    contract.require(ship and ship['status']=='ready','Local ship is not ready')
    return dict(ship)

def schema_exists():
    repo=Repository()
    if not repo.exists():return False
    with repo.connection() as db:return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_packages'").fetchone())

def initialize():
    repo=Repository();repo.initialize()
    with repo.transaction() as db:
        version=db.execute("SELECT value FROM platform_values WHERE key='import_schema_version'").fetchone()
        contract.require(not version or version[0]=='1','Unsupported import registry schema')
        db.execute("""CREATE TABLE IF NOT EXISTS import_packages(
          local_ship_id TEXT NOT NULL REFERENCES ships(ship_id), package_id TEXT NOT NULL,
          source_ship_id TEXT NOT NULL, source_name TEXT NOT NULL, source_installation_id TEXT,
          digest TEXT NOT NULL, created_at TEXT NOT NULL, exported_at TEXT NOT NULL,
          selection_json TEXT NOT NULL, categories_json TEXT NOT NULL, file_count INTEGER NOT NULL,
          record_count INTEGER NOT NULL,total_bytes INTEGER NOT NULL, received_at TEXT NOT NULL,
          validated_at TEXT,status TEXT NOT NULL,operation_id TEXT NOT NULL REFERENCES operations(operation_id),
          error TEXT, PRIMARY KEY(local_ship_id,package_id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS import_receipts(
          receipt_id TEXT PRIMARY KEY,local_ship_id TEXT NOT NULL,candidate_id TEXT NOT NULL,
          digest TEXT,status TEXT NOT NULL,received_at TEXT NOT NULL,validated_at TEXT,error TEXT)""")
        db.execute("INSERT OR IGNORE INTO platform_values VALUES('import_schema_version','1')")
        db.execute('CREATE INDEX IF NOT EXISTS import_source_received ON import_packages(local_ship_id,source_ship_id,received_at DESC)')

def inbox(ship_id=None):
    root=storage.child(storage.ship_root(ship_id),storage.SPECS['import_inbox'][1]) if ship_id else storage.resolve('import_inbox')
    raw=os.environ.get('NAVIKA_IMPORT_STAGING_ROOT')
    if not raw:return root
    path=Path(raw)
    contract.require(path.is_absolute(),'Import staging must be an absolute directory inside this deployment inbox')
    for part in path.parts[1:]:storage.relative(part)
    return storage.checked(path,root)

def candidate_root(candidate_id):
    return storage.child(inbox(),storage.uuid_text(candidate_id))

def dataset_root(ship_id,source_id,package_id):
    root=storage.child(storage.ship_root(ship_id),'imports/published')
    return storage.child(root,storage.uuid_text(source_id)+'/'+storage.uuid_text(package_id))

def discovery():
    context()
    root=inbox()
    if not root.exists():return []
    result=[]
    for path in sorted(root.iterdir()):
        try:storage.uuid_text(path.name)
        except ValueError:continue  # In-progress .partial deliveries are never opened.
        try:
            storage.checked(path,root)
            contract.require(path.is_dir(),'Delivery is not a directory')
            result.append({'candidate_id':path.name,'status':'staged'})
        except ValueError:
            result.append({'candidate_id':path.name,'status':'rejected','error':'Unsafe staging entry'})
    return result

def descriptor(path,relative):
    return {'path':relative,'size':path.stat().st_size,'sha256':content.sha(path)}

def verify_tree(root,manifest,digest):
    loaded,found=contract.read_manifest(root)
    contract.require(found==digest and loaded==manifest,'Manifest changed after registration')
    expected={'manifest.json','manifest.sha256',*(row['path'] for row in manifest['files'])}
    paths=content.walk(root)
    contract.require(len(paths)==len(expected) and {path.relative_to(root).as_posix() for path in paths}==expected,'Missing or unexpected package files')
    allowed_dirs=set(contract.CATEGORIES)
    for name in expected:
        allowed_dirs.update(parent.as_posix() for parent in Path(name).parents if parent.as_posix()!='.')
    for directory in content.directory_manifest(root):
        contract.require(directory in allowed_dirs,'Unexpected package directory')
    for row in manifest['files']:
        path=storage.child(root,row['path'])
        contract.require(path.stat().st_nlink==1 and path.stat().st_size==row['size'],'Linked/missing/wrong-size asset')
        contract.require(file_hash(path,row['size'])==row['sha256'],'Asset SHA-256 mismatch')
        contract.verify_media(path,row)
        checkpoint('import_validation_file')

def file_hash(path,expected_size):
    digest=hashlib.sha256();size=0
    with path.open('rb') as stream:
        while block:=stream.read(1024*1024):
            size+=len(block)
            contract.require(size<=expected_size,'Asset grew beyond its declared size')
            digest.update(block)
    contract.require(size==expected_size,'Asset size changed')
    return digest.hexdigest()

def safe_error(error):
    if isinstance(error,contract.PackageError):return str(error)
    return 'Package storage/validation failed; preserve the delivery and retry or inspect its receipt'

def receipt(candidate_id,ship_id):
    identifier=str(uuid.uuid4())
    with Repository().transaction() as db:
        db.execute("INSERT INTO import_receipts VALUES(?,?,?,NULL,'validating',?,NULL,NULL)",(identifier,ship_id,candidate_id,now()))
    return identifier

def finish_receipt(identifier,status,digest=None,error=None):
    with Repository().transaction() as db:
        db.execute('UPDATE import_receipts SET status=?,digest=?,validated_at=?,error=? WHERE receipt_id=?',(status,digest,now(),error,identifier))

@storage_runtime.serialized
def receive(candidate_id):
    with storage_runtime.reader():
        ship=context();initialize()
        candidate_id=storage.uuid_text(candidate_id)
        received=receipt(candidate_id,ship['ship_id'])
        operation_id=None
        digest=None
        try:
            source=candidate_root(candidate_id)
            manifest,digest=contract.read_manifest(source)
            with Repository().transaction() as db:
                db.execute('UPDATE import_receipts SET digest=? WHERE receipt_id=?',(digest,received))
            contract.require(manifest['package_id']==candidate_id,'Delivery directory/package UUID mismatch')
            contract.require(manifest['source']['ship_id']!=ship['ship_id'],'A local ship package is not an imported source')
            repo=Repository()
            with repo.transaction() as db:
                collisions=db.execute('SELECT digest FROM import_packages WHERE package_id=?',(candidate_id,)).fetchall()
                contract.require(all(row[0]==digest for row in collisions),'Package UUID already exists with a different digest')
                prior=db.execute('SELECT * FROM import_packages WHERE local_ship_id=? AND package_id=?',(ship['ship_id'],candidate_id)).fetchone()
                if not prior or prior['status']!='published':
                    used=db.execute("SELECT COALESCE(SUM(total_bytes),0),COUNT(*) FROM import_packages WHERE local_ship_id=? AND package_id!=? AND (status IN ('published','publishing','validating') OR (status='failed' AND validated_at IS NOT NULL))",(ship['ship_id'],candidate_id)).fetchone()
                    contract.require(used[0]+manifest['counts']['bytes']<=contract.limit('MAX_STORED_BYTES',64*1024**3),'Deployment import storage limit exceeded')
                    contract.require(used[1]<contract.limit('MAX_PACKAGES',1000),'Deployment package count limit exceeded')
                if prior:
                    operation_id=prior['operation_id']
                    existing_status=prior['status']
                    if existing_status!='published':
                        op=db.execute('SELECT payload FROM operations WHERE operation_id=?',(operation_id,)).fetchone()
                        payload=json.loads(op[0]);payload['generation']=storage.state()['generation']
                        db.execute("UPDATE operations SET payload=?,state='import_validating',error=NULL WHERE operation_id=?",(json.dumps(payload),operation_id))
                else:
                    operation_id=str(uuid.uuid4());existing_status=None
                    files=[descriptor(source/'manifest.json','manifest.json'),descriptor(source/'manifest.sha256','manifest.sha256')]+manifest['files']
                    # Records and their content stay in the package manifest, never the journal/SQLite.
                    payload={'package_id':candidate_id,'source_ship_id':manifest['source']['ship_id'],'digest':digest,
                             'files':[{key:row[key] for key in ('path','size','sha256')} for row in files],
                             'generation':storage.state()['generation']}
                    db.execute("INSERT INTO operations(operation_id,kind,request_key,ship_id,state,step,started_at,updated_at,payload) VALUES(?,'import_publication',?,?,'import_validating','received',?,?,?)",
                               (operation_id,ship['ship_id']+':'+candidate_id,ship['ship_id'],now(),now(),json.dumps(payload)))
                    categories=sorted({row['category'] for row in manifest['files']}|{row['category'] for row in manifest['records']})
                    db.execute('INSERT INTO import_packages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,NULL)',
                               (ship['ship_id'],candidate_id,manifest['source']['ship_id'],manifest['source']['ship_name'],manifest['source'].get('installation_id'),
                                digest,manifest['created_at'],manifest['exported_at'],json.dumps(manifest['selection']),json.dumps(categories),
                                len(manifest['files']),len(manifest['records']),manifest['counts']['bytes'],now(),'validating',operation_id))
            checkpoint('import_intent')
            if existing_status=='published':
                # Idempotent redelivery is still validated rather than blindly trusting its label.
                verify_tree(source,manifest,digest)
            else:resume(operation_id)
            finish_receipt(received,'published',digest)
            return package(ship['ship_id'],candidate_id)
        except Exception as error:
            finish_receipt(received,'rejected',digest=digest,error=safe_error(error))
            if operation_id:
                with Repository().transaction() as db:
                    db.execute("UPDATE import_packages SET status=CASE WHEN status='published' THEN status ELSE 'failed' END,error=? WHERE operation_id=?",(safe_error(error),operation_id))
                    db.execute("UPDATE operations SET state=CASE WHEN state='complete' THEN state ELSE 'import_failed' END,error=?,updated_at=? WHERE operation_id=?",(safe_error(error),now(),operation_id))
            raise

def copy_part(source,target,row,work):
    from file_safety import verified_copy
    storage.checked(target,work,writing=True)
    partial=storage.child(work/'parts',hashlib.sha256(row['path'].encode()).hexdigest()+'.part',writing=True)
    verified_copy(source,target,row['size'],row['sha256'],partial,lambda:checkpoint('import_copy_chunk'))
    checkpoint('import_file_copied')


def verify_rollback_operations(snapshot):
    """Read-only verification before the logical rollback/rebinding transaction."""
    current=snapshot['installation'][0]
    ship_id=current['active_ship_id']
    contract.require(current['mode']=='managed' and ship_id,'Import recovery snapshot has no managed ship')
    packages={row['operation_id']:row for row in snapshot.get('import_packages',[])}
    verified=[]
    for saved in snapshot.get('pending_import_operations',[]):
        op=Repository().operation(saved['operation_id'])
        payload=json.loads(saved['payload'])
        contract.require(saved['kind']=='import_publication' and saved['ship_id']==ship_id and payload['generation']==current['generation'],'Import recovery snapshot belongs to another binding')
        contract.require(saved['state'] in ('import_validating','import_copying','import_publishing'),'Import recovery snapshot is not pending')
        contract.require(all(op[key]==saved[key] for key in ('kind','ship_id','request_key')) and op['payload']==payload,'Import recovery journal changed after snapshot')
        contract.require(op['state']==saved['state'] or (op['state']=='quarantined' and op['step']=='deployment_reset'),'Import operation was superseded after snapshot')
        row=packages.get(saved['operation_id'])
        contract.require(row and row['local_ship_id']==ship_id and row['package_id']==payload['package_id'] and row['source_ship_id']==payload['source_ship_id'] and row['digest']==payload['digest'],'Import registry/snapshot identity mismatch')
        published=dataset_root(ship_id,payload['source_ship_id'],payload['package_id'])
        work=storage.child(storage.child(storage.ship_root(ship_id),storage.SPECS['import_work'][1]),saved['operation_id'])
        dataset=storage.child(work,'dataset')
        candidate=storage.child(inbox(ship_id),payload['package_id'])
        source=published if published.exists() else candidate if candidate.is_dir() else dataset
        manifest,digest=contract.read_manifest(source)
        contract.require(digest==payload['digest'] and manifest['package_id']==payload['package_id'] and manifest['source']['ship_id']==payload['source_ship_id'],'Import recovery manifest identity mismatch')
        verify_tree(source,manifest,digest)
        files=[descriptor(source/'manifest.json','manifest.json'),descriptor(source/'manifest.sha256','manifest.sha256')]+manifest['files']
        expected={item['path']:{key:item[key] for key in ('path','size','sha256')} for item in files}
        contract.require(payload['files']==list(expected.values()),'Import recovery file journal mismatch')
        if work.exists():
            for entry in work.iterdir():
                storage.checked(entry,work)
                contract.require(entry.name in ('dataset','parts') and entry.is_dir(),'Unknown import recovery work entry')
        for actual in content.tree_manifest(dataset):
            contract.require(expected.get(actual['path'])==actual,'Unknown or changed import work bytes')
            contract.require(storage.child(dataset,actual['path']).stat().st_nlink==1,'Linked import recovery work file')
        allowed_dirs=set(contract.CATEGORIES)
        for name in expected:
            allowed_dirs.update(parent.as_posix() for parent in Path(name).parents if parent.as_posix()!='.')
        contract.require(all(name in allowed_dirs for name in content.directory_manifest(dataset)),'Unknown import recovery work directory')
        parts=storage.child(work,'parts')
        partials={hashlib.sha256(name.encode()).hexdigest()+'.part':item for name,item in expected.items()}
        contract.require(not content.directory_manifest(parts),'Unknown import recovery partial directory')
        for partial in content.walk(parts):
            item=partials.get(partial.name)
            contract.require(item and partial.stat().st_nlink==1 and partial.stat().st_size<=item['size'],'Unknown or oversized import recovery partial')
            with partial.open('rb') as previous,storage.child(source,item['path']).open('rb') as incoming:
                while block:=previous.read(1024*1024):
                    contract.require(incoming.read(len(block))==block,'Import recovery partial does not match source')
        verified.append(saved)
    return verified


@storage_runtime.serialized
def resume(operation_id):
    with storage_runtime.reader():
        repo=Repository();op=repo.operation(operation_id);ship=context()
        contract.require(op['kind']=='import_publication' and op['ship_id']==ship['ship_id'],'Import operation belongs to another deployment')
        payload=op['payload']
        contract.require(payload['generation']==storage.state()['generation'],'Import belongs to an older storage generation')
        if op['state']=='complete':return
        source=candidate_root(payload['package_id'])
        work=storage.child(storage.resolve('import_work'),operation_id,writing=True)
        dataset=work/'dataset'
        published=dataset_root(ship['ship_id'],payload['source_ship_id'],payload['package_id'])
        if published.exists():
            manifest,digest=contract.read_manifest(published)
            contract.require(digest==payload['digest'],'Published destination has unknown identity')
            verify_tree(published,manifest,digest)
        else:
            if not source.is_dir():source=dataset
            manifest,digest=contract.read_manifest(source)
            contract.require(digest==payload['digest'],'Staging manifest changed after receipt')
            verify_tree(source,manifest,digest)
            checkpoint('import_validated')
            with repo.transaction() as db:
                db.execute("UPDATE import_packages SET status='publishing',validated_at=?,error=NULL WHERE operation_id=?",(now(),operation_id))
                db.execute("UPDATE operations SET state='import_copying',step='validated',updated_at=? WHERE operation_id=?",(now(),operation_id))
            expected={row['path']:row for row in payload['files']}
            for actual in content.tree_manifest(dataset):
                contract.require(expected.get(actual['path'])==actual,'Unknown partial publication file')
            for row in payload['files']:
                copy_part(storage.child(source,row['path']),storage.child(dataset,row['path']),row,work)
            verify_tree(dataset,manifest,digest)
            published.parent.mkdir(parents=True,exist_ok=True)
            repo.update_operation(operation_id,state='import_publishing',step='moving')
            checkpoint('import_before_move')
            os.rename(dataset,published)
            checkpoint('import_after_move')
        checkpoint('import_before_commit')
        with repo.transaction() as db:
            db.execute("UPDATE import_packages SET status='published',validated_at=COALESCE(validated_at,?),error=NULL WHERE operation_id=?",(now(),operation_id))
            db.execute("UPDATE operations SET state='complete',step='published',updated_at=?,error=NULL WHERE operation_id=?",(now(),operation_id))
        checkpoint('import_after_commit')

def package(ship_id,package_id):
    with Repository().connection() as db:
        row=db.execute('SELECT * FROM import_packages WHERE local_ship_id=? AND package_id=?',(ship_id,package_id)).fetchone()
    if not row:raise KeyError('Imported package not found')
    return _package_row(row)


def _package_row(row):
    result=dict(row)
    result['selection']=json.loads(result.pop('selection_json'));result['categories']=json.loads(result.pop('categories_json'))
    result['available']=result['status']=='published' and dataset_root(result['local_ship_id'],result['source_ship_id'],result['package_id']).is_dir()
    result['validation_result']={'status':'valid' if result['validated_at'] else 'failed' if result['error'] else 'pending','message':result['error'] if not result['validated_at'] else None}
    return result

def packages(source_id=None):
    ship=context()
    if not schema_exists():return []
    with Repository().connection() as db:
        sql='SELECT * FROM import_packages WHERE local_ship_id=?'
        args=[ship['ship_id']]
        if source_id:
            sql+=' AND source_ship_id=?'
            args.append(storage.uuid_text(source_id))
        rows=db.execute(sql+' ORDER BY received_at DESC',args).fetchall()
    return [_package_row(row) for row in rows]

def sources():
    result={}
    for row in packages():
        if row['status']!='published':continue
        item=result.setdefault(row['source_ship_id'],{'source_ship_id':row['source_ship_id'],'name':row['source_name'],'package_count':0,'latest_received':row['received_at']})
        item['package_count']+=1
    return list(result.values())

def read_dataset(source_id,package_id):
    ship=context()
    source_id,package_id=storage.uuid_text(source_id),storage.uuid_text(package_id)
    row=package(ship['ship_id'],package_id)
    if row['source_ship_id']!=source_id or row['status']!='published':raise KeyError('Imported package not found')
    return package_dataset(row)


def package_dataset(row):
    """An already scoped registry row; avoid another connection per dataset."""
    root=dataset_root(row['local_ship_id'],row['source_ship_id'],row['package_id'])
    manifest,digest=contract.read_manifest(root)
    contract.require(digest==row['digest'],'Published manifest integrity failed')
    return row,root,manifest

def asset(source_id,package_id,asset_id):
    row,root,manifest=read_dataset(source_id,package_id)
    selected=next((item for item in manifest['files'] if item['asset_id']==asset_id),None)
    if not selected:raise KeyError('Imported asset not found')
    path=storage.child(root,selected['path'])
    if not path.is_file():raise FileNotFoundError('Imported media is missing')
    stat=path.stat()
    contract.require(stat.st_nlink==1 and stat.st_size==selected['size'],'Imported asset integrity failed')
    # Windows creation time/file identity and restored mtime do not prove unchanged bytes.
    contract.require(file_hash(path,selected['size'])==selected['sha256'],'Imported asset integrity failed')
    return path,selected

def receipts():
    ship=context()
    if not schema_exists():return []
    with Repository().connection() as db:
        return [dict(row) for row in db.execute('SELECT * FROM import_receipts WHERE local_ship_id=? ORDER BY received_at DESC LIMIT 100',(ship['ship_id'],))]

def recover_pending():
    current=storage.state()
    if not schema_exists() or current['mode']!='managed' or not current['active_ship_id'] or current['maintenance']:return
    ship=context()
    with Repository().connection() as db:
        operations=[row[0] for row in db.execute("SELECT operation_id FROM operations WHERE kind='import_publication' AND ship_id=? AND state IN ('import_validating','import_copying','import_publishing')",(ship['ship_id'],))]
    for identifier in operations:
        try:resume(identifier)
        except Exception as error:
            with Repository().transaction() as db:
                db.execute("UPDATE import_packages SET status='failed',error=? WHERE operation_id=?",(safe_error(error),identifier))
                db.execute("UPDATE operations SET state='import_failed',error=?,updated_at=? WHERE operation_id=?",(safe_error(error),now(),identifier))
                db.execute("""UPDATE import_receipts SET status='rejected',validated_at=?,error=?
                  WHERE status='validating' AND local_ship_id=? AND candidate_id=(SELECT package_id FROM import_packages WHERE operation_id=?)
                  AND digest=(SELECT digest FROM import_packages WHERE operation_id=?)""",(now(),safe_error(error),ship['ship_id'],identifier,identifier))
    with Repository().transaction() as db:
        db.execute("""UPDATE import_receipts SET status='interrupted',validated_at=?,error='Validation interrupted before registration; retry the staged delivery'
          WHERE local_ship_id=? AND status='validating' AND NOT EXISTS
          (SELECT 1 FROM import_packages p WHERE p.local_ship_id=import_receipts.local_ship_id AND p.package_id=import_receipts.candidate_id AND p.digest=import_receipts.digest)""",(now(),ship['ship_id']))
        db.execute("""UPDATE import_receipts SET status='published',validated_at=COALESCE(validated_at,?)
          WHERE local_ship_id=? AND status='validating' AND EXISTS
          (SELECT 1 FROM import_packages p WHERE p.local_ship_id=import_receipts.local_ship_id
           AND p.package_id=import_receipts.candidate_id AND p.digest=import_receipts.digest AND p.status='published')""",(now(),ship['ship_id']))

