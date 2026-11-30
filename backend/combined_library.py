"""Source-aware, paginated views over existing stores, scoped to the active ship."""
import copy
from fastapi import APIRouter, Depends, HTTPException, Query
import import_store
import storage_resolver as storage

CATEGORIES = {'tools', 'spares', 'documents', 'logs', 'images', 'videos'}


def local_items(category, session):
    if category == 'tools':
        import reference_gallery
        return (reference_gallery.get_tools_reference() or {}).get('tools', [])
    if category == 'spares':
        import spare_parts
        return spare_parts.list_spares()
    if category == 'documents':
        import documents
        return [{'name': 'Consolidated Faults Reference (Excel)', 'url': '/static/Consolidated_Faults.xlsx',
                 'type': 'xlsx', 'fixed': True, '_provenance': {'source': 'default'}}] + documents.list_documents()
    if category == 'logs':
        import logbook
        return logbook.list_entries()
    if category == 'images':
        import reference_gallery
        return reference_gallery.list_images()
    if category == 'videos':
        import reference_videos
        return reference_videos.list_videos(session=session)
    raise ValueError('Unknown library category')


def listing(category, session, source='all', query='', offset=0, limit=60, **filters):
    if category not in CATEGORIES:
        raise ValueError('Unknown library category')
    if category in ('tools','spares','documents','logs'):
        import library_index
        result = library_index.listing(category, session, source, query, offset, limit, **filters)
        if category == 'tools':
            import reference_gallery
            result['metadata'] = {key:value for key,value in (reference_gallery.company_document('tools_reference.json') or {}).items() if key!='tools'}
        if category == 'documents':
            import documents
            result['allowed_extensions'] = documents.allowed_extensions()
        return result
    items = []
    for entry in local_items(category, session):
        item = copy.deepcopy(entry)
        provenance = item.get('_provenance') or item.get('provenance')
        if not provenance:
            provenance = {'source': 'default' if category in ('tools', 'spares', 'images') else 'local'}
        item['_provenance'] = provenance
        items.append(item)
    current = storage.state()
    if current['mode'] == 'managed' and current['active_ship_id']:
        for package in import_store.packages():
            if package['status'] != 'published' or category not in package['categories']:
                continue
            row, root, manifest = import_store.package_dataset(package)
            provenance = {'source': 'imported', 'ship_id': row['source_ship_id'], 'ship_name': row['source_name'],
                          'package_id': row['package_id']}
            for record in manifest['records']:
                if record['category'] == category and category in ('tools', 'spares', 'logs'):
                    items.append({**record['data'], 'id': 'import:' + row['package_id'] + ':' + record['record_id'],
                                  '_provenance': provenance, 'imported': True, 'readonly': True})
            if category not in ('tools', 'spares', 'logs'):
                for asset in manifest['files']:
                    if asset['category'] == category:
                        record = next((record for record in manifest['records'] if record['record_id'] in asset['record_ids']), None)
                        items.append({'id': 'import:' + row['package_id'] + ':' + asset['asset_id'],
                                      'name': (record or {}).get('data', {}).get('name') or asset['path'].split('/')[-1], 'size_bytes': asset['size'],
                                      'url': '/imports/sources/' + row['source_ship_id'] + '/packages/' + row['package_id'] + '/assets/' + asset['asset_id'],
                                      '_provenance': provenance, 'imported': True, 'readonly': True})
    sources = {item['_provenance'].get('ship_id'): item['_provenance'].get('ship_name')
               for item in items if item['_provenance']['source'] == 'imported'}
    needle = query.strip().casefold()
    def matches(item):
        p = item['_provenance']
        return (source == 'all' or p['source'] == source or (p['source'] == 'imported' and p.get('ship_id') == source)) and (
            not needle or any(needle in str(item.get(field, '')).casefold() for field in ('name', 'item', 'description', 'defect', 'id', 'category')))
    found = [item for item in items if matches(item)]
    return {'items': found[offset:offset + limit], 'total': len(found), 'offset': offset, 'limit': limit,
            'sources': [{'ship_id': key, 'name': name} for key, name in sources.items()]}


# Previews keep their URL when regenerated, so browsers must re-check them
# (ETag makes that a 304) instead of reusing an old, possibly broken, copy.
_REVALIDATE = {'Cache-Control': 'private, no-cache'}


def create_router(get_current_session):
    router = APIRouter(prefix='/library', tags=['Combined library'])

    @router.get('/assets/image-thumbnail')
    def catalogue_thumbnail(url: str = Query(max_length=2000), session=Depends(get_current_session)):
        import library_index
        import image_thumbnails
        from urllib.parse import unquote
        from fastapi.responses import FileResponse
        with library_index.connection() as db:
            known = db.execute("SELECT 1 FROM library_items WHERE tenant=? AND json_extract(payload,'$.image_url')=? LIMIT 1",(library_index.tenant(),url)).fetchone()
        if not known:
            raise HTTPException(404, 'Image preview unavailable')
        if url.startswith('/static/Processed_Dataset/'):
            path = storage.processed_asset(unquote(url.removeprefix('/static/Processed_Dataset/')))
        elif url.startswith('/static/assets/spare-parts/'):
            path = storage.child(storage.path('spare_images'), unquote(url.removeprefix('/static/assets/spare-parts/')))
        else:
            raise HTTPException(404, 'Image preview unavailable')
        try:
            return FileResponse(image_thumbnails.preview(path),media_type='image/jpeg',headers=_REVALIDATE)
        except (OSError,ValueError):
            raise HTTPException(404, 'Image preview unavailable') from None

    @router.get('/images/thumbnail')
    def thumbnail(url: str = Query(max_length=2000), session=Depends(get_current_session)):
        import reference_gallery
        import image_thumbnails
        from urllib.parse import unquote
        from fastapi.responses import FileResponse
        if not any(item['url'] == url for item in reference_gallery.list_images()):
            raise HTTPException(404, 'Image preview unavailable')
        if url.startswith('/static/Processed_Dataset/'):
            path = storage.processed_asset(unquote(url.removeprefix('/static/Processed_Dataset/')))
        else:
            path = storage.child(reference_gallery.BASE_DIR, unquote(url.removeprefix('/static/')))
        try:
            return FileResponse(image_thumbnails.preview(path), media_type='image/jpeg', headers=_REVALIDATE)
        except (OSError, ValueError):
            raise HTTPException(404, 'Image preview unavailable') from None

    @router.get('/{category}')
    def read(category: str, source: str = 'all', q: str = Query('', max_length=200),
             offset: int = Query(0, ge=0), limit: int = Query(60, ge=1, le=200),
             section: str = '', location: str = '', priority: str = '', stock: str = '',
             document_type: str = '', record_type: str = '', status: str = '', sort: str = '',
             untitled: bool = False, completed_only: bool = False, month: int | None = None,
             year: int | None = None, session=Depends(get_current_session)):
        try:
            result = listing(category, session, source, q, offset, limit, section=section, location=location,
                           priority=priority,stock=stock,document_type=document_type,record_type=record_type,
                           status=status,sort=sort,untitled=untitled,completed_only=completed_only)
            if category == 'logs':
                import logbook
                result['summary'] = logbook.get_summary(month, year, record_type or None)
                import library_index
                with library_index.connection() as db:
                    result['maintenance_completed'] = db.execute("SELECT COUNT(*) FROM library_items WHERE tenant=? AND category='logs' AND source!='imported' AND record_type='maintenance' AND resolved=1", (library_index.tenant(),)).fetchone()[0]
            return result
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    return router
