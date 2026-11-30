"""Validated shared reference edits; local overrides remain a separate scope."""
import uuid
import reference_content_store as store
import ship_overrides as overrides


def save_item(category, document, collection_name, item_id, fields):
    if category not in ('tools', 'safety', 'spares', 'maintenance', 'procedures'):
        raise ValueError('Unknown shared reference category')
    # Use the reference store lock for the whole read/modify/write cycle.
    with store._lock:
        if category in ('maintenance', 'procedures'):
            import json
            path = store._subsystem_data_path(document)
            data = json.loads(path.read_text(encoding='utf-8-sig'))
        else:
            path = store.CONTENT_PATHS[category]
            data = store.read(category)
        if not isinstance(data, dict):
            raise ValueError('The default document is unavailable')
        collection = overrides._collection(category, data, collection_name)
        items = overrides._get_list(data, collection.path) or []
        clean = overrides._clean_fields(collection, data, fields, adding=item_id is None, category=category)
        if item_id is None:
            item_id = 'DEFAULT-' + uuid.uuid4().hex[:12].upper()
            item = dict(clean)
            if collection.id_field:
                item[collection.id_field] = item_id
            items.append(item)
        else:
            match = next((item for item, identity in zip(items, collection.identities(items)) if identity == item_id), None)
            if match is None:
                raise ValueError('Default item not found in this section')
            match.update(clean)
        overrides._set_list(data, collection.path, items)
        store._write_unlocked(category, data, path)
    if category == 'spares':
        import spare_parts
        spare_parts.reload()
    if category in ('maintenance', 'procedures'):
        import subsystem_walkthrough
        subsystem_walkthrough._records.cache_clear()
    return {'item_id': item_id}
