"""Customize Platform reference content for the registered ship.

Ship Super Admin and the Platform Admin may add, edit, hide and
restore local items here. The explicit default scope edits shared references;
local edits stay in the ship's separate overrides store.
"""
from typing import Any, Optional, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import audit_log
import ship_overrides as overrides
import storage_resolver as storage


class ItemRequest(BaseModel):
    scope: Literal['local', 'default'] = 'local'
    document: Optional[str] = None
    collection: str = Field(min_length=1, max_length=120)
    fields: dict[str, Any] = Field(default_factory=dict)


class TargetRequest(BaseModel):
    document: Optional[str] = None
    collection: str = Field(min_length=1, max_length=120)


def baseline(category, document):
    """The Company document a category customizes (read-only)."""
    if category == "tools":
        import reference_gallery
        return reference_gallery.company_document("tools_reference.json")
    if category == "safety":
        import reference_gallery
        return reference_gallery.company_document("safety_precautions.json")
    if category == "spares":
        import spare_parts
        return spare_parts.company_catalog()
    if category in ("maintenance", "procedures"):
        import subsystem_walkthrough
        record = subsystem_walkthrough.company_record(document)
        if record is None:
            raise overrides.OverrideError("Choose a known subsystem")
        return record
    raise overrides.OverrideError("Unknown ship content category")


def _refresh(category):
    if category == "spares":
        import spare_parts
        spare_parts.reload()


def _call(function, *args):
    try:
        return function(*args)
    except storage.StorageError as exc:
        import lifecycle_errors
        raise HTTPException(409, lifecycle_errors.operator_message(exc)) from None
    except (overrides.OverrideError, ValueError) as exc:
        raise HTTPException(422, str(exc)) from None
    except KeyError:
        raise HTTPException(404, "Unknown ship content category") from None


def create_router(require_ship_content):
    router = APIRouter(prefix="/ship-content", tags=["Ship customization"])

    @router.get("")
    def categories(session=Depends(require_ship_content)):
        ship = overrides.local_ship()
        return {"ship": ship, "can_customize": True,
                "categories": [{"key": key, "label": value["label"], "documents": list(value["documents"] or [])}
                               for key, value in overrides.CATEGORIES.items()],
                "policy": overrides.CATEGORY_POLICY}

    @router.get("/{category}")
    def content(category: str, document: Optional[str] = None, scope: Literal['local', 'default'] = 'local', session=Depends(require_ship_content)):
        def build():
            data = baseline(category, document)
            effective = overrides.apply(category, document, data, annotate="all", include_hidden=True,
                                        **({'entries': []} if scope == 'default' else {}))
            sections = []
            for collection in overrides.CATEGORIES[category]["collections"](data):
                items = overrides._get_list(effective, collection.path) or []
                sections.append({"name": collection.name, "label": collection.label, "id_field": collection.id_field,
                                 "title_fields": list(collection.title_fields), "fields": overrides.field_specs(collection, data, category),
                                 "items": [item for item in items if isinstance(item, dict)]})
            return {"category": category, "label": overrides.CATEGORIES[category]["label"], "document": document,
                    "ship": overrides.local_ship(), "collections": sections}
        if category not in overrides.CATEGORIES:
            raise HTTPException(404, "Unknown ship content category")
        return _call(build)

    def change(category, action, document, collection, session, function):
        if category not in overrides.CATEGORIES:
            raise HTTPException(404, "Unknown ship content category")
        if not overrides.local_ship():
            raise HTTPException(409, "Register a ship before customizing ship content.")
        data = _call(baseline, category, document)
        entry = _call(function, data)
        _refresh(category)
        audit_log.append(session["username"], "ship_content." + action, f"{category}/{document or ''}/{collection}",
                         {"item": entry.get("item_id") or entry.get("baseline_id")})
        return {"success": True, "item_id": entry.get("item_id") or entry.get("baseline_id"), "action": action}

    @router.post("/{category}/items")
    def add(category: str, req: ItemRequest, session=Depends(require_ship_content)):
        if req.scope == 'default':
            return default_change(category, req, None, session)
        return change(category, "add", req.document, req.collection, session,
                      lambda data: overrides.add_item(category, req.document, data, req.collection, req.fields, session["username"]))

    @router.put("/{category}/items/{item_id}")
    def edit(category: str, item_id: str, req: ItemRequest, session=Depends(require_ship_content)):
        if req.scope == 'default':
            return default_change(category, req, item_id, session)
        return change(category, "edit", req.document, req.collection, session,
                      lambda data: overrides.edit_item(category, req.document, data, req.collection, item_id, req.fields, session["username"]))

    @router.post("/{category}/items/{item_id}/hide")
    def hide(category: str, item_id: str, req: TargetRequest, session=Depends(require_ship_content)):
        return change(category, "hide", req.document, req.collection, session,
                      lambda data: overrides.hide_item(category, req.document, data, req.collection, item_id, session["username"]))

    @router.post("/{category}/items/{item_id}/restore")
    def restore(category: str, item_id: str, req: TargetRequest, session=Depends(require_ship_content)):
        return change(category, "restore", req.document, req.collection, session,
                      lambda data: overrides.restore_item(category, req.document, data, req.collection, item_id, session["username"]))

    def default_change(category, req, item_id, session):
        import shared_defaults
        entry = _call(shared_defaults.save_item, category, req.document, req.collection, item_id, req.fields)
        audit_log.append(session['username'], 'reference.update', category,
                         {'scope': 'default', 'item': entry['item_id']})
        return {'success': True, **entry, 'scope': 'default'}

    return router
