"""Assistant routes reuse the application's bearer session and admin dependencies.

Everyone reads and deletes their own history. Super Admins (Platform Admin and
Ship Super Admin, the require_history_admin dependency) can also list every
user's conversations on the ship, open them read-only and delete them; each
look at or deletion of another user's conversation is written to the audit log.
"""

from fastapi import APIRouter, Depends, HTTPException

import audit_log
import conversations
import reference_videos


def create_router(get_current_session, require_history_admin):
    router = APIRouter(prefix="/assistant/conversations", tags=["Assistant history"])

    def owned_action(action, *args):
        try:
            return action(*args)
        except KeyError:
            raise HTTPException(status_code=404, detail="Conversation not found")

    # ---- Super Admin: all users. Declared before "/{conversation_id}" so
    # "/all" is not taken for a conversation id.
    @router.get("/all")
    def list_all_conversations(session: dict = Depends(require_history_admin)):
        return {"users": conversations.list_all_users()}

    @router.get("/all/{conversation_id}")
    def get_any_conversation(conversation_id: str, session: dict = Depends(require_history_admin)):
        conversation = owned_action(conversations.get_any, conversation_id)
        owner = conversation.get("user_id")
        if owner != session["username"]:
            audit_log.append(session["username"], "assistant.history_viewed", target=conversation_id, details={"owner": owner})
        return conversation

    @router.delete("/all/{conversation_id}")
    def delete_any_conversation(conversation_id: str, session: dict = Depends(require_history_admin)):
        owner = owned_action(conversations.delete_any, conversation_id)
        if owner != session["username"]:
            audit_log.append(session["username"], "assistant.history_deleted", target=conversation_id, details={"owner": owner})
        return {"success": True}

    @router.get("")
    def list_conversations(session: dict = Depends(get_current_session)):
        return {"conversations": conversations.list_for_user(session["username"])}

    @router.post("", status_code=201)
    def create_conversation(session: dict = Depends(get_current_session)):
        return conversations.create(session["username"])

    @router.get("/{conversation_id}")
    def get_conversation(conversation_id: str, session: dict = Depends(get_current_session)):
        conversation = owned_action(conversations.get, conversation_id, session["username"])
        # Reopened chats use current metadata/access, never stale video snapshots.
        def current_videos(videos):
            current = []
            for video in videos[:3]:
                try:
                    current.append(reference_videos.get_video(video["id"], session))
                except (KeyError, OSError):
                    pass
            return current

        for message in conversation["messages"]:
            metadata = message.get("metadata", {})
            if "related_videos" in metadata:
                metadata["related_videos"] = current_videos(metadata["related_videos"])
            videos = ((metadata.get("related_resources") or {}).get("sections") or {}).get("videos")
            if videos:
                videos["items"] = current_videos(videos.get("items") or [])
                if not videos["items"]:
                    metadata["related_resources"]["sections"].pop("videos")
                    metadata["related_resources"]["order"] = [name for name in metadata["related_resources"].get("order", []) if name != "videos"]
        return conversation

    @router.delete("/{conversation_id}")
    def delete_conversation(conversation_id: str, session: dict = Depends(get_current_session)):
        # Anyone may delete their own conversation; the owner check stays.
        owned_action(conversations.delete, conversation_id, session["username"])
        return {"success": True}

    return router
