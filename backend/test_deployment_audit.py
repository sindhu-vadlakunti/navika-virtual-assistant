"""Disposable-installation acceptance for shared defaults and ship transfers."""
import json
import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from test_phase2_platform import installation, restart, PASSWORD, uid
from test_ship_management import ship, people, restore_module_caches, build_app, register, TOOLS, company_fixtures
import auth
import combined_library
import import_store
import platform_recovery
import ship_content_api
import ship_export
import ship_overrides
import storage_resolver as storage


def test_shared_default_scope_is_authorized_and_survives_new_ship(people, installation):
    app = build_app()
    with TestClient(app) as client:
        body = {'scope': 'default', 'collection': 'tools', 'fields': {'name': 'Shared calibrated meter'}}
        for actor in ('admin', 'user', 'delegate'):
            assert client.post('/ship-content/tools/items', json=body, headers=people[actor]).status_code == 403
        result = client.post('/ship-content/tools/items', json=body, headers=people['ship_sa'])
        assert result.status_code == 200, result.text
        identifier = result.json()['item_id']
        rows = client.get('/ship-content/tools?scope=default', headers=people['ship_sa']).json()['collections'][0]['items']
        assert any(row['name'] == 'Shared calibrated meter' and row['_id'] == identifier for row in rows)
        assert not ship_overrides.load('tools')['entries']
    preview = platform_recovery.reset_preview('company', PASSWORD)
    platform_recovery.execute_reset(preview['operation_id'], 'company', PASSWORD, preview['payload']['confirmation'])
    restart()
    register('Ship B', username='captain_b')
    restart()
    assert any(item['name'] == 'Shared calibrated meter' for item in combined_library.listing('tools', {}, source='default')['items'])


def test_export_import_roundtrip_sources_duplicates_and_defaults(ship, installation, tmp_path):
    import reference_gallery
    data = ship_content_api.baseline('tools', None)
    ship_overrides.add_item('tools', None, data, 'tools', {'name': 'Local meter'}, 'captain')
    docs = storage.resolve('document_files', writing=True)
    docs.mkdir(parents=True, exist_ok=True)
    (docs / 'own.pdf').write_bytes(b'%PDF-1.7\nlocal')
    package = ship_export.create()
    path = Path(package['directory'])
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['schema_version'] == 1
    assert [record['data']['name'] for record in manifest['records'] if record['category'] == 'tools'] == ['Local meter']
    assert all('users' not in row['path'] and 'imports' not in row['path'] for row in manifest['files'])
    saved = tmp_path / 'transfer' / package['package_id']
    shutil.copytree(path, saved)
    old_ship = storage.state()['active_ship_id']
    preview = platform_recovery.reset_preview('company', PASSWORD)
    platform_recovery.execute_reset(preview['operation_id'], 'company', PASSWORD, preview['payload']['confirmation'])
    restart()
    register('Ship B', username='captain_b')
    restart()
    target = import_store.inbox() / package['package_id']
    shutil.copytree(saved, target)
    import_store.receive(package['package_id'])
    import_store.receive(package['package_id'])
    assert len(import_store.packages()) == 1
    result = combined_library.listing('tools', {}, source='imported')
    assert result['total'] == 1
    assert result['items'][0]['_provenance']['ship_id'] == old_ship
    assert combined_library.listing('tools', {}, source='local')['total'] == 0
    assert combined_library.listing('tools', {}, source='default')['total'] == len(TOOLS['tools'])
    assert combined_library.listing('tools', {}, source=old_ship, limit=1)['total'] == 1
    assert combined_library.listing('tools', {}, source='imported', offset=1)['items'] == []
    assert combined_library.listing('documents', {}, source='imported')['total'] == 1


def test_combined_api_requires_session_and_validates_pagination(people):
    app = build_app()
    import sessions
    from fastapi import Depends, HTTPException, Header
    def principal(authorization: str = Header('')):
        session = sessions.get_session(authorization.removeprefix('Bearer '))
        if not session:
            raise HTTPException(401)
        return session
    app.include_router(combined_library.create_router(principal))
    with TestClient(app) as client:
        assert client.get('/library/tools').status_code == 401
        for actor in ('company', 'ship_sa', 'admin', 'user'):
            response = client.get('/library/tools?source=default&limit=1', headers=people[actor])
            assert response.status_code == 200, response.text
            assert len(response.json()['items']) == 1
        assert client.get('/library/tools?limit=10000', headers=people['user']).status_code == 422


def test_reset_clears_platform_chat_with_verified_recovery(ship):
    from file_safety import atomic_json
    path = storage.resolve('company_conversations', writing=True)
    data = {'schema_version': 1, 'conversations': [{'id': 'platform-test', 'user_id': 'company', 'messages': []}]}
    atomic_json(path, data)
    preview = platform_recovery.reset_preview('company', PASSWORD)
    platform_recovery.execute_reset(preview['operation_id'], 'company', PASSWORD, preview['payload']['confirmation'])
    assert not path.exists()
    restart()
    assert not path.exists()
    platform_recovery.rollback(preview['operation_id'], 'company', PASSWORD)
    restart()
    assert json.loads(path.read_text(encoding='utf-8')) == data


def test_export_failure_removes_only_generated_partial_package(ship):
    folder = storage.resolve('image_base', writing=True)
    folder.mkdir(parents=True, exist_ok=True)
    original = folder / 'bad.png'
    original.write_bytes(b'invalid image bytes')
    with pytest.raises(ValueError, match='PNG'):
        ship_export.create()
    assert original.read_bytes() == b'invalid image bytes'
    assert not list((storage.ship_root(storage.state()['active_ship_id']) / 'exports').glob('*.partial'))


def test_image_thumbnail_is_bounded_cached_and_refreshes(ship):
    from PIL import Image
    import image_thumbnails
    source = storage.resolve('image_base', writing=True) / 'large.png'
    source.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGB', (2048, 1024), 'navy').save(source)
    first = image_thumbnails.preview(source)
    with Image.open(first) as image:
        assert image.size == (480, 240)
    assert image_thumbnails.preview(source) == first
    Image.new('RGB', (100, 200), 'white').save(source)
    second = image_thumbnails.preview(source)
    assert first != second
    with Image.open(second) as image:
        assert image.size == (100, 200)
