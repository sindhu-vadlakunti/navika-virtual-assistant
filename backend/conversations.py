"""Durable, owner-scoped Assistant history, separate from operational Logbook."""

import json
import os
import tempfile
import threading
import uuid
import shutil
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

import conversation_memory

CONVERSATIONS_FILE = storage_path('conversations')
_lock = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _history_file(username=None):
    import auth
    import storage_resolver as storage
    from platform_metadata import Repository
    repo = Repository()
    if username and auth._is_superadmin_username(username) and repo.exists():
        with repo.connection() as db:
            ready = db.execute("SELECT value FROM platform_values WHERE key='company_history_ready'").fetchone()
        if ready:
            return storage.path('company_conversations')
    return CONVERSATIONS_FILE


def _load(username=None):
    file = _history_file(username)
    if not file.exists():
        return {"schema_version": 1, "conversations": []}
    return json.loads(file.read_text(encoding='utf-8'))


def _save(data, username=None):
    from file_safety import atomic_json
    atomic_json(_history_file(username), data, private=True)


def _owned(data, conversation_id, username):
    item = next((c for c in data["conversations"] if c["id"] == conversation_id
                 and _is_owner(c, username)), None)
    if item is None:
        raise KeyError("Conversation not found")
    return item

def _account_id(username):
    import storage_resolver as storage
    if storage.state()['mode'] == 'legacy':
        import auth
        if not auth._is_superadmin_username(username):
            return None
    from platform_metadata import Repository
    account = Repository().account(username)
    return account['account_id'] if account else None

def _is_owner(item, username):
    import storage_resolver as storage
    if storage.state()['mode'] == 'legacy':
        return item['user_id'] == username
    account = _account_id(username)
    return bool(account and item.get('account_id') == account)


def _summary(item):
    return {key: value for key, value in item.items() if key != "messages"}


def title_from_query(query):
    text = " ".join(query.split())
    if len(text) <= 64:
        return text or "New conversation"
    return text[:61].rsplit(" ", 1)[0].rstrip(".,;:?!") + "…"


def create(username):
    now = _now()
    item = {"id": uuid.uuid4().hex, "user_id": username, "title": "New conversation",
            "created_at": now, "updated_at": now, "message_count": 0, "messages": []}
    account_id = _account_id(username)
    if account_id:
        item['account_id'] = account_id
    with _lock:
        data = _load(username)
        data["conversations"].append(item)
        _save(data, username)
    return item


def list_for_user(username):
    with _lock:
        return sorted((_summary(c) for c in _load(username)["conversations"]
                       if _is_owner(c, username) and bool(c.get("messages"))),
                      key=lambda c: c["updated_at"], reverse=True)


def preview_empty_conversations(path):
    """Return metadata for records with no messages; never mutate the file."""
    path = Path(path)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [{"file": str(path), "id": item.get("id"), "title": item.get("title", ""),
             "created_at": item.get("created_at"), "updated_at": item.get("updated_at"),
             "message_count": len(item.get("messages") or [])}
            for item in data.get("conversations", []) if not item.get("messages")]


def apply_empty_conversation_cleanup(path, conversation_ids):
    """Remove only explicitly approved IDs that are still empty, preserving a byte backup."""
    path = Path(path)
    approved = set(conversation_ids)
    if not approved or not path.is_file():
        return {"removed": [], "skipped": sorted(approved), "backup": None}
    with _lock:
        original = path.read_bytes()
        data = json.loads(original.decode("utf-8"))
        removed, kept = [], []
        for item in data.get("conversations", []):
            if item.get("id") in approved and not item.get("messages"):
                removed.append(item.get("id"))
            else:
                kept.append(item)
        skipped = sorted(approved - set(removed))
        if not removed:
            return {"removed": [], "skipped": skipped, "backup": None}
        backup = path.with_name(path.name + ".empty-cleanup-review.bak")
        if backup.exists():
            raise FileExistsError(f"Cleanup backup already exists: {backup}")
        shutil.copy2(path, backup)
        data["conversations"] = kept
        from file_safety import atomic_json
        atomic_json(path, data, private=True)
        return {"removed": removed, "skipped": skipped, "backup": str(backup)}


def get(conversation_id, username):
    with _lock:
        return _owned(_load(username), conversation_id, username)


def begin_message(conversation_id, username, question, channel="text"):
    question = question.strip()
    if not question:
        raise ValueError("Question cannot be empty")
    with _lock:
        data = _load(username)
        item = _owned(data, conversation_id, username)
        # Rehydrate the existing bounded prompt context after refresh/restart/TTL.
        turns = []
        questions = {m["id"]: m for m in item["messages"] if m["role"] == "user"}
        for message in item["messages"]:
            query = questions.get(message.get("reply_to"))
            if message["role"] == "assistant" and query:
                metadata = message.get("metadata", {})
                turns.append({"question": query["content"], "answer": message["content"],
                              "language": metadata.get("language"), "fault_id": metadata.get("fault_id")})
        conversation_memory.restore("saved:" + conversation_id, turns)
        now = _now()
        message = {"id": uuid.uuid4().hex, "role": "user", "content": question,
                   "timestamp": now, "status": "pending", "metadata": {"channel": channel}}
        if not item["messages"]:
            item["title"] = title_from_query(question)
        item["messages"].append(message)
        item["updated_at"] = now
        item["message_count"] = len(item["messages"])
        _save(data, username)
        return message["id"]


def finish_message(conversation_id, username, message_id, result=None):
    with _lock:
        data = _load(username)
        item = _owned(data, conversation_id, username)
        question = next(m for m in item["messages"] if m["id"] == message_id)
        now = _now()
        question["status"] = "complete" if result else "failed"
        if result:
            # Store response context/actions, never transient TTS jobs or audio blobs.
            metadata = {k: v for k, v in result.items()
                        if k not in {"response", "audio_base64", "audio_job_id", "audio_pending",
                                     "audio_chunks_delivered", "conversation_id"}}
            item["messages"].append({"id": uuid.uuid4().hex, "role": "assistant",
                                     "content": result["response"], "timestamp": now,
                                     "reply_to": message_id, "metadata": metadata})
        item["updated_at"] = now
        item["message_count"] = len(item["messages"])
        _save(data, username)


def delete(conversation_id, username):
    with _lock:
        data = _load(username)
        item = _owned(data, conversation_id, username)
        data["conversations"].remove(item)
        _save(data, username)
        conversation_memory.clear("saved:" + conversation_id)


# ---- Super Admin view: every saved conversation on this ship, any owner.
# Reads the ship's history file directly (not the caller's own), so it covers
# all crew accounts; the API layer restricts it to Super Admin roles.

def list_all_users():
    with _lock:
        items = [c for c in _load()["conversations"] if c.get("messages")]
    groups = {}
    for item in items:
        groups.setdefault(item.get("user_id") or "unknown", []).append(_summary(item))
    return [{"username": username,
             "conversations": sorted(group, key=lambda c: c["updated_at"], reverse=True)}
            for username, group in sorted(groups.items(), key=lambda pair: pair[0].casefold())]


def _any(data, conversation_id):
    item = next((c for c in data["conversations"] if c["id"] == conversation_id), None)
    if item is None:
        raise KeyError("Conversation not found")
    return item


def get_any(conversation_id):
    with _lock:
        return _any(_load(), conversation_id)


def delete_any(conversation_id):
    """Deletes any owner's conversation; returns the owner's username."""
    with _lock:
        data = _load()
        item = _any(data, conversation_id)
        data["conversations"].remove(item)
        _save(data)
    conversation_memory.clear("saved:" + conversation_id)
    return item.get("user_id")
