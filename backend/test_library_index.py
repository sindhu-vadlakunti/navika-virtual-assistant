"""Persistent read-model, invalidation, paging and import isolation regressions."""
from unittest.mock import patch
import json
import pytest
from test_phase2_platform import installation, restart, PASSWORD
from test_ship_management import ship, restore_module_caches, register
import combined_library
import library_index
import ship_content_api
import ship_overrides
import storage_resolver as storage
import import_store
from test_imports import delivery


def test_pages_use_persistent_sql_without_reopening_sources(ship):
    data = ship_content_api.baseline('tools', None)
    for number in range(31):
        ship_overrides.add_item('tools',None,data,'tools',{'name':f'Indexed meter {number:03}'},'captain')
    first = combined_library.listing('tools',{},limit=10)
    assert first['total'] == 33
    with patch.object(combined_library,'local_items',side_effect=AssertionError('Source reloaded')), patch.object(import_store,'package_dataset',side_effect=AssertionError('Manifest reopened')):
        second = combined_library.listing('tools',{},limit=10,offset=10)
        assert len(second['items']) == 10
        assert not {item['name'] for item in first['items']} & {item['name'] for item in second['items']}
    with library_index.connection() as db:
        assert db.execute("SELECT COUNT(*) FROM library_items WHERE category='tools'").fetchone()[0] == 33
        plan = db.execute("EXPLAIN QUERY PLAN SELECT payload FROM library_items WHERE tenant=? AND category=? AND source=? ORDER BY source_ship,name LIMIT 10", (library_index.tenant(),'tools','default')).fetchall()
        assert any('library_source' in row[3] for row in plan)


def test_atomic_reference_edit_invalidates_persistent_rows(ship):
    before = combined_library.listing('tools',{})
    import shared_defaults
    shared_defaults.save_item('tools',None,'tools',None,{'name':'Published shared meter'})
    after = combined_library.listing('tools',{},query='Published shared')
    assert after['total'] == 1
    assert after['items'][0]['_provenance']['source'] == 'default'
    assert combined_library.listing('tools',{})['total'] == before['total'] + 1


def test_import_registration_invalidates_only_on_change_and_keeps_source(ship):
    combined_library.listing('documents',{})
    root, manifest = delivery(name='Source indexed ship')
    import_store.receive(manifest['package_id'])
    result = combined_library.listing('documents',{},source='imported',limit=1)
    assert result['total'] == 2
    assert result['items'][0]['provenance']['source_name'] == 'Source indexed ship'
    with patch.object(import_store,'package_dataset',side_effect=AssertionError('Full manifest fetched for page')):
        assert combined_library.listing('documents',{},source=manifest['source']['ship_id'],limit=1,offset=1)['total'] == 2


def test_maintenance_discards_derived_copies(ship):
    combined_library.listing('tools',{})
    library_index.clear_read_model()
    with library_index.connection() as db:
        assert db.execute('SELECT COUNT(*) FROM library_items').fetchone()[0] == 0
    assert combined_library.listing('tools',{})['total'] == 2
