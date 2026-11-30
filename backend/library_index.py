"""Persistent, tenant-scoped read model. JSON stores remain authoritative.

File/registry revision checks are bounded metadata reads. Unchanged page reads
execute SQL over indexed rows; they never open imported package manifests.
"""
import hashlib
import json
import sqlite3
import threading
import re
from pathlib import Path
from contextlib import contextmanager
import storage_resolver as storage
from platform_metadata import Repository

_lock = threading.RLock()
VERSION = '4'


def tenant():
    state = storage.assert_epoch()
    return state.get('active_ship_id') or 'legacy:' + str(storage.legacy_root())


@contextmanager
def connection():
    root = storage.persistent_root()
    if not (root / 'storage_root.json').is_file():
        storage.ensure_root(root)
    path = storage.child(root, 'company/runtime/library_index.sqlite3', writing=True)
    new_database = not path.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if new_database:
        from file_safety import restrict_file
        restrict_file(path.parent)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA busy_timeout=15000')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS library_versions(tenant TEXT,category TEXT,signature TEXT,PRIMARY KEY(tenant,category));
      CREATE TABLE IF NOT EXISTS library_items(
        tenant TEXT,category TEXT,item_key TEXT,source TEXT,source_ship TEXT,source_name TEXT,
        name TEXT,search_text TEXT,section TEXT,subsystem TEXT,priority TEXT,stock_status TEXT,
        document_type TEXT,record_type TEXT,resolved INTEGER,has_spares INTEGER,needs_title INTEGER,
        date_value TEXT,size_value INTEGER,payload TEXT,PRIMARY KEY(tenant,category,item_key));
      CREATE INDEX IF NOT EXISTS library_source ON library_items(tenant,category,source,source_ship,name);
      CREATE INDEX IF NOT EXISTS library_section ON library_items(tenant,category,section,subsystem,priority,stock_status);
      CREATE INDEX IF NOT EXISTS library_dates ON library_items(tenant,category,date_value DESC);
      CREATE INDEX IF NOT EXISTS library_names ON library_items(tenant,category,name COLLATE NOCASE);
      CREATE INDEX IF NOT EXISTS library_docs ON library_items(tenant,category,document_type,needs_title);
      CREATE INDEX IF NOT EXISTS library_logs ON library_items(tenant,category,record_type,resolved);
      CREATE INDEX IF NOT EXISTS library_image ON library_items(tenant,json_extract(payload,'$.image_url'));
    ''')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def signature(category):
    files = {
        'tools': [storage.path('dataset') / 'tools_reference.json', storage.path('overrides') / 'tools.json', storage.path('dataset') / 'images/tools'],
        'spares': [storage.path('spare_catalog'), storage.path('overrides') / 'spares.json', storage.path('stock'), storage.path('spare_images')],
        'documents': [storage.path('documents'), storage.path('fault_excel')],
        'logs': [storage.path('logbook')],
    }.get(category, [])
    if category == 'documents':
        import documents
        files.append(documents.default_documents_index_path())
    marks = [VERSION, tenant(), category]
    for file in files:
        path = Path(file)
        try:
            stat = path.stat()
            marks.append((str(path), stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            marks.append((str(path), None))
    state = storage.state()
    repo = Repository()
    if state['active_ship_id'] and repo.exists():
        with repo.connection() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='import_packages'").fetchone():
                marks.extend(tuple(row) for row in db.execute(
                    "SELECT package_id,digest,status,source_name FROM import_packages WHERE local_ship_id=? ORDER BY package_id", (state['active_ship_id'],)))
    return hashlib.sha256(json.dumps(marks).encode()).hexdigest()


def _document_type(item):
    kind = str(item.get('type') or Path(item.get('url', '')).suffix.lstrip('.')).lower()
    return 'video' if kind in ('mp4','mov','avi','mkv','webm') else 'presentation' if kind in ('ppt','pptx') else 'photo' if kind in ('jpg','jpeg','png','gif','webp') else 'document'


def _imported(category):
    import import_store
    state = storage.state()
    if not state['active_ship_id']:
        return
    categories = {'documents','reports'} if category == 'documents' else {category}
    for package in import_store.packages():
        if package['status'] != 'published' or not categories.intersection(package['categories']):
            continue
        row, root, manifest = import_store.package_dataset(package)
        provenance = {'source':'imported','ship_id':row['source_ship_id'],'ship_name':row['source_name'],
                      'source_ship_id':row['source_ship_id'],'source_name':row['source_name'],'package_id':row['package_id']}
        prefix = 'import:' + row['local_ship_id'] + '/' + row['source_ship_id'] + '/' + row['package_id']
        records = {record['record_id']:record for record in manifest['records']}
        related = {}
        def asset(file):
            record = next((records[rid] for rid in file['record_ids'] if rid in records), None)
            data = (record or {}).get('data', {})
            return {'imported':True,'readonly':True,'id':prefix + '/asset/' + file['asset_id'],
                    'name':data.get('name') or data.get('title') or Path(file['path']).name,
                    'url':'/imports/sources/'+row['source_ship_id']+'/packages/'+row['package_id']+'/assets/'+file['asset_id'],
                    'type':Path(file['path']).suffix.lstrip('.'),'size_bytes':file['size'],
                    'provenance':{**provenance,'asset_id':file['asset_id']},'_provenance':provenance,'package':row,'record':record,'record_data':data}
        for file in manifest['files']:
            value = asset(file)
            for rid in file['record_ids']:
                related.setdefault(rid, []).append(value)
            if category == 'documents' and file['category'] in categories:
                yield value
        for record in manifest['records']:
            if record['category'] not in categories:
                continue
            if category == 'documents' and (record['record_id'] in related or record['category'] != 'reports'):
                continue
            item = {**record['data'],'id':prefix+'/record/'+record['record_id'],'imported':True,'readonly':True,
                    '_provenance':provenance,'provenance':provenance,'record':record,'package':row,'assets':related.get(record['record_id'], [])}
            if category == 'logs':
                item.update(ser=record['origin_id'],date_occurred=record['operational_date'] or record['data'].get('date_occurred',''),
                            record_type=record['data'].get('record_type') if record['data'].get('record_type') in ('maintenance','defect') else 'reference')
            if category == 'documents':
                item.update(record_only=True,type='json',record_data=record['data'],name=record['data'].get('title','Imported report'))
            yield item


def ensure(category, session):
    from combined_library import local_items
    owner = tenant()
    marker = signature(category)
    with _lock, connection() as db:
        row = db.execute('SELECT signature FROM library_versions WHERE tenant=? AND category=?',(owner,category)).fetchone()
        if row and row[0] == marker:
            return
        items = list(local_items(category, session)) + list(_imported(category))
        stock = {}
        if category == 'spares':
            import spares_stock
            stock = (spares_stock._load() or {}).get('stock', {})
        values = []
        for index, entry in enumerate(items):
            item = dict(entry)
            p = item.get('_provenance') or item.get('provenance') or {}
            source = p.get('source') or ('default' if item.get('fixed') or category in ('tools','spares') else 'local')
            p = {**p,'source':source}
            item['_provenance'] = p
            name = str(item.get('name') or item.get('defect') or item.get('item') or '')
            item_key = str(item.get('id') or item.get('ser') or index) + ':' + str(item.get('location',''))
            quantity = item.get('quantity')
            try: required = float(quantity)
            except (ValueError,TypeError): required = None
            amount = float(stock.get(str(item.get('id')), 0) or 0)
            status = 'out' if amount <= 0 else 'low' if required is not None and amount < required else 'in'
            search = ' '.join(str(item.get(key) or '') for key in ('name','id','ser','defect','cause','action_taken','undertaken_by','dart_no','spares_used','remarks','category','location','subsystem','description')) + ' ' + str(p.get('source_name') or p.get('ship_name') or '')
            values.append((owner,category,item_key,source,p.get('source_ship_id') or p.get('ship_id',''),p.get('source_name') or p.get('ship_name',''),
                           name,search.casefold(),str(item.get('location') or item.get('category') or ''),str(item.get('subsystem','')),str(item.get('criticality','STANDARD')),status,
                           _document_type(item),str(item.get('record_type','')),int(bool(item.get('completed_on'))),int(bool(str(item.get('spares_used','')).strip())),
                           int(source!='imported' and not item.get('fixed') and bool(re.search(r'\s*\((?:unidentified|unmapped) -- please rename\)\s*$',name,re.I))),
                           str(item.get('uploaded_at') or item.get('date_occurred') or ''),int(item.get('size_bytes') or 0),json.dumps(item,ensure_ascii=False)))
        if marker != signature(category):
            raise ValueError('Library changed while indexing; retry the request')
        db.execute('DELETE FROM library_items WHERE tenant=? AND category=?',(owner,category))
        db.executemany('INSERT INTO library_items VALUES('+','.join('?'*20)+')',values)
        db.execute('INSERT OR REPLACE INTO library_versions VALUES(?,?,?)',(owner,category,marker))


def listing(category, session, source='all', query='', offset=0, limit=60, **filters):
    ensure(category, session)
    owner = tenant()
    clauses, args = ['tenant=?','category=?'], [owner,category]
    if source != 'all':
        clauses.append('source=?' if source in ('default','local','imported') else 'source_ship=?')
        args.append(source)
    if query.strip():
        clauses.append("search_text LIKE ? ESCAPE '\\'")
        args.append('%'+query.strip().casefold().replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%')
    for key, column in [('section','section'),('location','subsystem'),('priority','priority'),('stock','stock_status'),('record_type','record_type')]:
        value = filters.get(key)
        if value and value != 'all':
            clauses.append(column+'=?');args.append(value)
    kind = filters.get('document_type')
    if kind and kind != 'all':
        clauses.append("document_type IN ('video','photo')" if kind=='media' else 'document_type=?')
        if kind!='media':args.append(kind)
    if filters.get('untitled'):clauses.append('needs_title=1')
    status = filters.get('status')
    if status in ('open','resolved'):clauses.append('resolved='+('0' if status=='open' else '1'))
    if status in ('maintenance','defect'):clauses.append('record_type=?');args.append(status)
    if status=='spares':clauses.append('has_spares=1')
    if filters.get('completed_only'):clauses.append('resolved=1')
    where = ' AND '.join(clauses)
    order = {'name':'name COLLATE NOCASE,item_key','size':'size_value DESC,item_key','recent':'date_value DESC,item_key'}.get(filters.get('sort'), 'section,name COLLATE NOCASE,item_key')
    if category == 'logs':order='date_value DESC,item_key DESC'
    with connection() as db:
        total = db.execute('SELECT COUNT(*) FROM library_items WHERE '+where,args).fetchone()[0]
        rows = db.execute('SELECT payload FROM library_items WHERE '+where+' ORDER BY '+order+' LIMIT ? OFFSET ?',args+[limit,offset]).fetchall()
        sources = [dict(row) for row in db.execute("SELECT source_ship AS ship_id,source_name AS name FROM library_items WHERE tenant=? AND category=? AND source='imported' GROUP BY source_ship,source_name",(owner,category))]
        facets, choices = {}, {}
        for field in ('section','subsystem','priority','stock_status','document_type','record_type'):
            facet_clauses, facet_args, cursor = [], [], 0
            for clause in clauses:
                count = clause.count('?')
                parameters = args[cursor:cursor+count]
                cursor += count
                if clause.startswith(field+'='):
                    continue
                facet_clauses.append(clause)
                facet_args.extend(parameters)
            facets[field] = {row[0]:row[1] for row in db.execute('SELECT '+field+',COUNT(*) FROM library_items WHERE '+' AND '.join(facet_clauses)+' GROUP BY '+field,facet_args)}
            choices[field] = [row[0] for row in db.execute('SELECT DISTINCT '+field+' FROM library_items WHERE tenant=? AND category=? ORDER BY '+field,(owner,category))]
        facets['needs_title'] = {row[0]:row[1] for row in db.execute('SELECT needs_title,COUNT(*) FROM library_items WHERE tenant=? AND category=? GROUP BY needs_title',(owner,category))}
        catalogue_total = db.execute('SELECT COUNT(*) FROM library_items WHERE tenant=? AND category=?',(owner,category)).fetchone()[0]
    items = [json.loads(row[0]) for row in rows]
    if category in ('tools','spares'):
        from urllib.parse import quote
        for item in items:
            url = item.get('image_url') or ''
            if url.startswith(('/static/Processed_Dataset/','/static/assets/spare-parts/')):
                item['image_original_url'] = url
                item['image_url'] = '/library/assets/image-thumbnail?url=' + quote(url,safe='')
    return {'items':items,'total':total,'catalogue_total':catalogue_total,'offset':offset,'limit':limit,'sources':sources,'facets':facets,'choices':choices}


def clear_read_model():
    """Maintenance/reset discards derived copies; authoritative stores survive."""
    path = storage.persistent_root() / 'company/runtime/library_index.sqlite3'
    if not path.exists():
        return
    with _lock, connection() as db:
        db.execute('DELETE FROM library_items')
        db.execute('DELETE FROM library_versions')


import storage_runtime
storage_runtime.register_after_hook('library_index', clear_read_model)
