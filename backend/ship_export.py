"""Export a local ship's operational content using the validated package contract.

Accounts, credentials, conversations, defaults and previously imported packages
are never part of a transfer. Build in a private partial directory, then publish.
"""
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

import content_registry as content
import import_contract as contract
import import_store
import storage_resolver as storage
import storage_runtime
from file_safety import atomic_json, restrict_file
from platform_metadata import now


@storage_runtime.serialized
def create():
    with storage_runtime.reader():
        ship = import_store.context()
        identifier = str(uuid.uuid4())
        parent = storage.child(storage.ship_root(ship['ship_id']), 'exports', writing=True)
        work = storage.child(parent, identifier + '.partial', writing=True)
        work.mkdir(parents=True)
        restrict_file(work)
        try:
            stamp = now()
            records, files = [], []

            def record(category, origin, data):
                identifier = category + ':' + str(origin)
                records.append({'record_id': identifier, 'origin_id': str(origin),
                                'revision': None, 'category': category, 'operational_date': None,
                                'created_at': None, 'updated_at': None, 'source_timezone': None, 'data': data})
                return identifier

            log_links = {}
            document_metadata = {}
            document_index = storage.resolve('documents')
            if document_index.is_file():
                for item in json.loads(document_index.read_text(encoding='utf-8-sig')).get('files', []):
                    document_metadata[Path(item.get('url', '')).name] = item

            for key, collection, category in [('logbook', 'entries', 'logs'), ('maintenance', None, 'maintenance'), ('stock', None, 'stock')]:
                path = storage.resolve(key)
                if path.is_file():
                    data = json.loads(path.read_text(encoding='utf-8-sig'))
                    if collection:
                        for item in data.get(collection, []):
                            rid = record(category, item['ser'], item)
                            if item.get('video'):
                                log_links.setdefault(Path(item['video']).name, []).append(rid)
                    elif data:
                        record(category, 'state', data)
            import ship_content_api
            import ship_overrides as overrides
            for category in ('tools', 'spares'):
                if category == 'spares':
                    import spare_parts
                    for item in spare_parts.list_spares():
                        if item.get('provenance', {}).get('source') == 'local':
                            record(category, item['location'] + ':' + item['id'], item)
                    continue
                data = ship_content_api.baseline(category, None)
                if not isinstance(data, dict):
                    continue
                effective = overrides.apply(category, None, data)
                for section in overrides.CATEGORIES[category]['collections'](data):
                    for index, item in enumerate(overrides._get_list(effective, section.path) or []):
                        if item.get('_provenance', {}).get('source') == 'local':
                            record(category, section.name + ':' + str(index), item)
            # Only known operational media roots. Imported packages and exports are
            # deliberately unreachable through this allowlist.
            roots = [('document_files', 'documents'), ('logbook_media', 'videos'),
                     ('videos', 'videos'), ('image_base', 'images'), ('reports', 'reports')]
            baseline = storage.persistent_root() / 'company' / 'revisions'
            for key, category in roots:
                folder = storage.resolve(key)
                for path in content.walk(folder):
                    suffix = path.suffix.lower()
                    mime = next((mime for mime, extensions in contract.MEDIA.items() if suffix in extensions), None)
                    if mime not in contract.ALLOWED[category]:
                        continue
                    rel = path.relative_to(folder)
                    if key == 'image_base':
                        original = baseline / 'data' / rel
                    elif key == 'videos':
                        original = baseline / 'media' / 'procedure_videos' / rel
                    else:
                        original = None
                    digest = content.sha(path)
                    if original and original.is_file() and content.sha(original) == digest:
                        continue
                    asset_id = hashlib.sha256((key + '/' + rel.as_posix()).encode()).hexdigest()[:32]
                    target = category + '/' + asset_id + suffix
                    row = {'asset_id': asset_id, 'path': target, 'category': category, 'mime': mime,
                           'size': path.stat().st_size, 'sha256': digest, 'record_ids': []}
                    if key == 'logbook_media':
                        row['record_ids'] = log_links.get(path.name, [])
                    else:
                        metadata = document_metadata.get(path.name, {}) if key == 'document_files' else {}
                        title = metadata.get('name') or path.stem.replace('_', ' ')
                        row['record_ids'] = [record(category, asset_id, {'name': title, 'original_path': rel.as_posix(),
                                                                       'tags': metadata.get('tags', [])})]
                    contract.require(row['size'] <= contract.limit('MAX_FILE_BYTES', 2*1024**3), 'File size limit exceeded')
                    contract.require(len(files) < contract.limit('MAX_FILES', 10000), 'File count limit exceeded')
                    contract.require(sum(item['size'] for item in files) + row['size'] <= contract.limit('MAX_TOTAL_BYTES', 16*1024**3), 'Total package size limit exceeded')
                    contract.verify_media(path, row)
                    content.safe_copy(path, storage.child(work, target, writing=True))
                    files.append(row)
            manifest = {'schema_version': 1, 'package_id': identifier,
                        'source': {'ship_id': ship['ship_id'], 'ship_name': ship['display_name'],
                                   'installation_id': storage.state()['installation_id']},
                        'created_at': stamp, 'exported_at': now(),
                        'selection': {'start': '0001-01-01', 'end': '9999-12-31', 'basis': 'operational_date',
                                      'timezone': 'UTC', 'semantics': 'start-inclusive/end-exclusive', 'unknown_dates': 'preserve'},
                        'records': records, 'files': files,
                        'counts': {'records': len(records), 'files': len(files), 'bytes': sum(row['size'] for row in files)}}
            contract.validate_manifest(manifest)
            atomic_json(work / 'manifest.json', manifest)
            (work / 'manifest.sha256').write_text(content.sha(work / 'manifest.json'), encoding='ascii')
            import_store.verify_tree(work, manifest, content.sha(work / 'manifest.json'))
            destination = storage.child(parent, identifier, writing=True)
            os.rename(work, destination)
            return {'package_id': identifier, 'source': manifest['source'], 'counts': manifest['counts'],
                    'directory': str(destination), 'delivery': 'Copy this entire UUID folder to the receiving ship import inbox.'}
        finally:
            # Only this invocation's generated partial package may be removed.
            if work.exists():
                storage.checked(work, parent, writing=True)
                if not work.resolve().is_relative_to(parent.resolve()):
                    raise ValueError('Export cleanup escaped its storage root')
                shutil.rmtree(work)
