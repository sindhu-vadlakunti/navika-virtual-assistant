"""History persistence and real HTTP authorization without loading AI weights."""

import ast
import json
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from unittest.mock import Mock, patch

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

import conversation_api
import conversation_memory
import conversations
import logbook
import sessions
import storage_resolver
import runtime_security
import reference_videos
import assistant_intents
import assistant_resources
import work_answer as work_answer_module
import logging


class ConversationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "conversations.json"
        for module, name, value in [(conversations, "CONVERSATIONS_FILE", self.path),
                                    (logbook, "LOGBOOK_FILE", Path(folder.name) / "logbook.json")]:
            patcher = patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        legacy_storage = patch.object(storage_resolver, "state", return_value={"mode": "legacy", "generation": 0})
        legacy_storage.start()
        self.addCleanup(legacy_storage.stop)
        enabled = patch.object(conversation_memory, "_enabled", return_value=True)
        enabled.start()
        self.addCleanup(enabled.stop)
        self.addCleanup(conversation_memory._store.clear)

        # Compile actual route/dependency/model code, bypassing model preload at
        # rag_server import. Generation alone is mocked; auth, HTTP and storage are real.
        names = {"QuestionRequest", "AskResponse", "RAGToolRequest", "RAGToolResponse",
                 "get_current_session", "require_admin_role", "require_superadmin_console", "optional_assistant_session",
                 "answer_with_resources", "_log_assistant_procedure",
                 "answer_assistant_question", "ask", "ask_audio", "rag_query"}
        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        self.app = FastAPI()
        self.answer = Mock(side_effect=lambda question, username, key: {
            "response": "Answer to " + question, "question_text": question, "language": "en",
            "fault_id": "fault-1", "clarification_options": ["Option 1"],
        })
        async def transcribe(_upload):
            return "Cooling inspection"
        self.namespace = {**globals(), "app": self.app, "runtime_security": runtime_security, "handle_question": self.answer,
                          "log": logging.getLogger(__name__),
                          "assistant_intents": assistant_intents, "assistant_resources": assistant_resources,
                          "detect_language": lambda _question: "en",
                          "spare_parts": SimpleNamespace(find_matching_part_records=lambda _text: []),
                          "visual_guide_service": SimpleNamespace(guide_summary=lambda _id: {}),
                          "work_answer": SimpleNamespace(build_work_answer=lambda result: {"title": "Work"}),
                          "_animation_details": lambda result: {"trigger": "inspect"},
                          "_queue_mixed_reality_response": lambda *args: None,
                          "_transcribe_uploaded_audio": transcribe}
        self.namespace["build_response"] = lambda result, defer_audio=False: self.namespace["AskResponse"](
            **result, audio_base64="")
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(Path(__file__).with_name("rag_server.py")), "exec"), self.namespace)
        self.app.include_router(conversation_api.create_router(self.namespace["get_current_session"],
                                                               self.namespace["require_superadmin_console"]))
        audit = patch.object(conversation_api.audit_log, "append")
        self.audit = audit.start()
        self.addCleanup(audit.stop)
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.headers = {}
        for user, role, permissions in [("alice", "user", []), ("bob", "user", []),
                                       ("admin", "admin", []), ("super", "superadmin", []),
                                       ("captain", "ship_superadmin", []),
                                       ("delegate", "user", ["logbook.write", "users.manage"])]:
            token, _ = sessions.create_session(user, role, permissions)
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    def create(self, user="alice"):
        response = self.client.post("/assistant/conversations", headers=self.headers[user])
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def ask(self, conversation_id, question="What is TCU?", user="alice", endpoint="/ask"):
        return self.client.post(endpoint, headers=self.headers[user],
                                json={"question": question, "conversation_id": conversation_id,
                                      "username": "spoofed", "defer_audio": True})

    def test_round_trip_continue_and_relogin_are_durable(self):
        cid = self.create()
        self.assertEqual(self.ask(cid).status_code, 200)
        conversation_memory.clear("saved:" + cid)
        context_seen = []
        self.answer.side_effect = lambda q, user, key: context_seen.extend(conversation_memory.recent_turns(key)) or {
            "response": "It is in the rack.", "language": "en"}
        token, _ = sessions.create_session("alice", "user")
        self.addCleanup(sessions.invalidate_session, token)
        self.headers["alice"] = {"Authorization": "Bearer " + token}
        self.assertEqual(self.ask(cid, "Where is it located?").status_code, 200)
        self.assertEqual(context_seen[0]["question"], "What is TCU?")
        stored = json.loads(self.path.read_text(encoding="utf-8"))["conversations"][0]
        self.assertEqual(stored["user_id"], "alice")
        self.assertEqual(stored["title"], "What is TCU?")
        self.assertEqual([m["role"] for m in stored["messages"]], ["user", "assistant", "user", "assistant"])
        self.assertTrue(all(m["timestamp"] for m in stored["messages"]))
        self.assertGreater(stored["updated_at"], stored["created_at"])
        self.assertFalse(logbook.LOGBOOK_FILE.exists())

    def test_related_videos_are_returned_and_saved_for_text_voice_and_rag(self):
        video = {"id": "video-1", "name": "Cooling inspection", "tags": [{"id": "tag-1", "name": "Cooling"}]}
        with patch.object(reference_videos, "recommend", return_value=[video]) as recommend:
            cid = self.create()
            self.assertEqual(self.ask(cid, "Cooling inspection").json()["related_videos"], [video])
            self.assertEqual(self.ask(cid, "Cooling inspection", endpoint="/rag/query").json()["related_videos"], [video])
            response = self.client.post("/ask_audio", headers=self.headers["alice"], data={"conversation_id": cid}, files={"audio_file": ("voice.webm", b"test")})
            self.assertEqual(response.json()["related_videos"], [video])
            self.assertEqual(recommend.call_count, 3)
            self.assertEqual(recommend.call_args.args[1]["username"], "alice")
            messages = conversations.get(cid, "alice")["messages"]
            self.assertTrue(all(message["metadata"]["related_videos"] == [video] for message in messages if message["role"] == "assistant"))

    def test_related_resources_are_returned_and_saved_with_videos_kept_for_old_clients(self):
        video = {"id": "video-1", "name": "Cooling inspection", "tags": []}
        with patch.object(reference_videos, "recommend", return_value=[video]):
            cid = self.create()
            body = self.ask(cid, "How do I inspect the cooling fans?").json()
        self.assertEqual(body["related_resources"]["order"], ["videos"])
        self.assertEqual(body["related_resources"]["sections"]["videos"]["items"], [video])
        self.assertEqual(body["related_videos"], [video])
        saved = conversations.get(cid, "alice")["messages"][1]["metadata"]
        self.assertEqual(saved["related_resources"]["sections"]["videos"]["items"], [video])
        self.assertNotIn("_pictures", saved)

    def test_general_question_gets_no_related_sections(self):
        with patch.object(reference_videos, "recommend", return_value=[{"id": "video-1", "name": "Any", "tags": []}]) as recommend:
            cid = self.create()
            body = self.ask(cid, "What is TCU?").json()
        self.assertEqual(body["related_resources"]["order"], [])
        self.assertEqual(body["related_videos"], [])
        recommend.assert_not_called()

    def _with_answer(self, text, **extra):
        self.answer.side_effect = lambda question, username, key: {
            "response": text, "question_text": question, "language": "en", **extra}

    def _entries(self):
        return json.loads(logbook.LOGBOOK_FILE.read_text(encoding="utf-8"))["entries"] if logbook.LOGBOOK_FILE.exists() else []

    def test_how_to_answer_with_steps_creates_one_maintenance_draft(self):
        self.namespace["work_answer"] = work_answer_module
        self._with_answer("\n".join(["1. Check the RPG / PCR cabinet.", "2. Remove and re-insert the DRC.", "3. Replace it with OBS."]))
        cid = self.create()
        body = self.ask(cid, "How to replace Digital Receiver Card (DRC)").json()
        entries = self._entries()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual((entry["record_type"], entry["defect"], entry["reported_by"]),
                         ("maintenance", "How to replace Digital Receiver Card (DRC)", "alice"))
        self.assertTrue(entry["work_status"].startswith("Draft"))
        self.assertEqual(entry["action_taken"].splitlines()[0], "1. Check the RPG / PCR cabinet.")
        self.assertEqual(body["logbook_ser"], entry["ser"])
        saved = conversations.get(cid, "alice")["messages"][1]["metadata"]["work_answer"]["work_record"]
        self.assertEqual((saved["auto_created"], saved["logbook_ser"], saved["record_type"]), (True, entry["ser"], "maintenance"))
        # Asking again while it is still a draft refreshes that row.
        self.ask(cid, "How to replace Digital Receiver Card (DRC)")
        self.assertEqual(len(self._entries()), 1)

    def test_reported_problem_is_logged_as_a_defect(self):
        self.namespace["work_answer"] = work_answer_module
        self._with_answer("\n".join(["1. Check the TCU breaker.", "2. Reset the drive."]))
        self.ask(self.create(), "The TCU alarm is on and the antenna is not turning")
        self.assertEqual([entry["record_type"] for entry in self._entries()], ["defect"])

    def test_questions_that_are_not_work_are_never_logged(self):
        self.namespace["work_answer"] = work_answer_module
        cid = self.create()
        self._with_answer("\n".join(["1. Primary radar antenna.", "2. SLB antenna.", "3. IFF antenna."]))
        self.ask(cid, "What are the components of the AAG?")
        self._with_answer("\n".join(["1. Ladder.", "2. Torque wrench."]))
        self.ask(cid, "What tools do I need to replace the OBS?")
        self._with_answer("I couldn't find relevant information in the knowledge base for this question.")
        self.ask(cid, "How do I calibrate the GPS module?")
        self._with_answer("1. Inspect the cabinet.", is_fixed_fault=True, fault_id="fault_001", logbook_ser="07")
        self.ask(cid, "FSU Global Failure")
        self.assertEqual(self._entries(), [], "fault drafts come from auto_log_fault; the rest are not work")

    def test_video_recommendation_failure_does_not_break_answer_or_persistence(self):
        with patch.object(reference_videos, "recommend", side_effect=RuntimeError("Library offline")):
            cid = self.create()
            with self.assertLogs(level="WARNING"):
                response = self.ask(cid, "Cooling inspection")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["related_videos"], [])
            self.assertEqual(response.json()["response"], "Answer to Cooling inspection")
            self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 2)

    def test_reopened_conversations_revalidate_video_access_and_current_metadata(self):
        old = {"id": "video-1", "name": "Original title", "tags": []}
        updated = {**old, "name": "Updated title"}
        cid = self.create()
        with patch.object(reference_videos, "recommend", return_value=[old]):
            self.ask(cid, "How do I inspect the cooling fans?")
        with patch.object(reference_videos, "get_video", return_value=updated) as get:
            result = self.client.get("/assistant/conversations/" + cid, headers=self.headers["alice"])
            self.assertEqual(result.json()["messages"][1]["metadata"]["related_videos"], [updated])
            self.assertEqual(get.call_args.args[1]["username"], "alice")
        with patch.object(reference_videos, "get_video", side_effect=KeyError("Video not found")):
            result = self.client.get("/assistant/conversations/" + cid, headers=self.headers["alice"])
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["messages"][1]["metadata"]["related_videos"], [])
        self.assertEqual(conversations.get(cid, "alice")["messages"][1]["metadata"]["related_videos"], [old])

    def test_users_and_admins_cannot_read_or_append_to_another_owner(self):
        cid = self.create()
        self.ask(cid)
        for user in ["bob", "admin", "super"]:
            self.assertEqual(self.client.get("/assistant/conversations", headers=self.headers[user]).json()["conversations"], [])
            self.assertEqual(self.client.get("/assistant/conversations/" + cid, headers=self.headers[user]).status_code, 404)
            self.assertEqual(self.ask(cid, user=user).status_code, 404)
            if user in {"admin", "super"}:
                self.assertEqual(self.client.delete("/assistant/conversations/" + cid, headers=self.headers[user]).status_code, 404)
        self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 2)

    def test_every_user_deletes_their_own_and_delete_is_permanent(self):
        for user in ["alice", "delegate", "admin", "super", "captain"]:
            cid = self.create(user)
            self.ask(cid, user=user)
            self.assertEqual(self.client.delete("/assistant/conversations/" + cid, headers=self.headers[user]).status_code, 200)
            self.assertEqual(self.client.get("/assistant/conversations/" + cid, headers=self.headers[user]).status_code, 404)
            self.assertEqual(self.ask(cid, user=user).status_code, 404)
            self.assertEqual(conversation_memory.recent_turns("saved:" + cid), [])

    def test_users_cannot_delete_another_owners_conversation(self):
        cid = self.create("alice")
        self.ask(cid)
        self.assertEqual(self.client.delete("/assistant/conversations/" + cid, headers=self.headers["bob"]).status_code, 404)
        self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 2)

    def test_super_admins_see_every_users_history_grouped_and_can_open_and_delete_it(self):
        alice_chat, bob_chat = self.create("alice"), self.create("bob")
        self.ask(alice_chat, "Alice question")
        self.ask(bob_chat, "Bob question", user="bob")
        self.create("bob")  # empty conversations are not listed
        for viewer in ["super", "captain"]:
            users = self.client.get("/assistant/conversations/all", headers=self.headers[viewer]).json()["users"]
            self.assertEqual([u["username"] for u in users], ["alice", "bob"])
            self.assertEqual([c["title"] for c in users[0]["conversations"]], ["Alice question"])
            self.assertNotIn("messages", users[0]["conversations"][0])
            opened = self.client.get("/assistant/conversations/all/" + alice_chat, headers=self.headers[viewer]).json()
            self.assertEqual([m["content"] for m in opened["messages"]], ["Alice question", "Answer to Alice question"])
        self.audit.assert_any_call("captain", "assistant.history_viewed", target=alice_chat, details={"owner": "alice"})
        self.assertEqual(self.client.delete("/assistant/conversations/all/" + bob_chat, headers=self.headers["captain"]).status_code, 200)
        self.audit.assert_any_call("captain", "assistant.history_deleted", target=bob_chat, details={"owner": "bob"})
        self.assertEqual(self.client.get("/assistant/conversations", headers=self.headers["bob"]).json()["conversations"], [])
        self.assertEqual(self.client.get("/assistant/conversations/all/" + bob_chat, headers=self.headers["super"]).status_code, 404)
        self.assertEqual(self.client.delete("/assistant/conversations/all/" + bob_chat, headers=self.headers["super"]).status_code, 404)

    def test_super_admin_reading_their_own_history_is_not_audited(self):
        cid = self.create("captain")
        self.ask(cid, user="captain")
        self.assertEqual(self.client.get("/assistant/conversations/all/" + cid, headers=self.headers["captain"]).status_code, 200)
        self.audit.assert_not_called()

    def test_only_super_admins_reach_the_all_users_history(self):
        cid = self.create("alice")
        self.ask(cid)
        for user in ["alice", "admin", "delegate"]:
            self.assertEqual(self.client.get("/assistant/conversations/all", headers=self.headers[user]).status_code, 403)
            self.assertEqual(self.client.get("/assistant/conversations/all/" + cid, headers=self.headers[user]).status_code, 403)
            self.assertEqual(self.client.delete("/assistant/conversations/all/" + cid, headers=self.headers[user]).status_code, 403)
        self.assertEqual(self.client.get("/assistant/conversations/all").status_code, 401)
        self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 2)

    def test_missing_invalid_and_expired_tokens_are_rejected(self):
        cid = self.create()
        for headers in [{}, {"Authorization": "Bearer invalid"}]:
            self.assertEqual(self.client.get("/assistant/conversations", headers=headers).status_code, 401)
            self.assertEqual(self.client.post("/assistant/conversations", headers=headers).status_code, 401)
            self.assertEqual(self.client.delete("/assistant/conversations/" + cid, headers=headers).status_code, 401)
        token = self.headers["alice"]["Authorization"].split()[1]
        sessions.invalidate_session(token)
        self.assertEqual(self.ask(cid).status_code, 401)

    def test_new_conversation_retains_previous_messages_and_safe_title(self):
        first = self.create()
        self.ask(first, "What should I check when the cooling system pressure is low? " * 3)
        second = self.create()
        self.assertNotEqual(first, second)
        self.assertEqual(len(conversations.get(first, "alice")["messages"]), 2)
        self.assertLessEqual(len(conversations.get(first, "alice")["title"]), 64)
        self.assertEqual(conversations.get(second, "alice")["messages"], [])

    def test_history_hides_empty_conversations_until_first_message(self):
        cid = self.create()
        self.assertEqual(conversations.list_for_user("alice"), [])
        self.assertEqual(self.ask(cid, "What is TCU?").status_code, 200)
        history = conversations.list_for_user("alice")
        self.assertEqual([item["id"] for item in history], [cid])
        self.assertGreater(history[0]["message_count"], 0)

    def test_empty_cleanup_removes_only_reviewed_empty_records_and_keeps_backup(self):
        data = {"schema_version": 1, "conversations": [
            {"id": "empty", "title": "New conversation", "messages": []},
            {"id": "used", "title": "Existing", "messages": [{"role": "user", "content": "Keep me"}]},
        ]}
        self.path.write_text(json.dumps(data), encoding="utf-8")
        preview = conversations.preview_empty_conversations(self.path)
        self.assertEqual([item["id"] for item in preview], ["empty"])
        result = conversations.apply_empty_conversation_cleanup(self.path, ["empty", "used"])
        self.assertEqual(result["removed"], ["empty"])
        self.assertEqual(result["skipped"], ["used"])
        self.assertTrue(Path(result["backup"]).is_file())
        remaining = json.loads(self.path.read_text(encoding="utf-8"))["conversations"]
        self.assertEqual([item["id"] for item in remaining], ["used"])

    def test_voice_and_external_rag_use_same_authorized_history(self):
        cid = self.create()
        response = self.client.post("/ask_audio", headers=self.headers["alice"],
                                    data={"conversation_id": cid, "username": "bob", "defer_audio": "true"},
                                    files={"audio_file": ("voice.webm", b"test", "audio/webm")})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.ask(cid, "Follow-up", endpoint="/rag/query").status_code, 200)
        messages = conversations.get(cid, "alice")["messages"]
        self.assertEqual(len(messages), 4)
        self.assertEqual(messages[0]["metadata"]["channel"], "voice")
        self.assertEqual(messages[1]["metadata"]["work_answer"]["title"], "Work")
        self.answer.assert_called_with("Follow-up", "alice", "saved:" + cid)

    def test_generation_failure_preserves_query_without_inventing_a_reply(self):
        cid = self.create()
        self.answer.side_effect = RuntimeError("Unavailable")
        self.assertEqual(self.ask(cid).status_code, 500)
        messages = conversations.get(cid, "alice")["messages"]
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["status"], "failed")

    def test_generation_key_error_is_a_server_failure_not_a_missing_conversation(self):
        cid = self.create()
        self.answer.side_effect = KeyError("Generation metadata missing")
        self.assertEqual(self.ask(cid).status_code, 500)
        self.assertEqual(conversations.get(cid, "alice")["messages"][0]["status"], "failed")

    def test_delete_during_generation_does_not_resurrect_conversation(self):
        cid = self.create("admin")
        def delete_then_answer(*args):
            conversations.delete(cid, "admin")
            return {"response": "Late answer"}
        self.answer.side_effect = delete_then_answer
        self.assertEqual(self.ask(cid, user="admin").status_code, 404)
        self.assertEqual(conversations.list_for_user("admin"), [])

    def test_legacy_requests_cannot_hydrate_saved_context(self):
        cid = self.create()
        self.ask(cid)
        response = self.client.post("/ask", json={"question": "Probe", "conversation_id": cid})
        self.assertEqual(response.status_code, 200)
        self.answer.assert_called_with("Probe", None, "ephemeral:" + cid)
        self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 2)

    def test_concurrent_appends_do_not_lose_messages(self):
        cid = conversations.create("alice")["id"]
        def append(index):
            mid = conversations.begin_message(cid, "alice", "Question " + str(index))
            conversations.finish_message(cid, "alice", mid, {"response": "Answer " + str(index)})
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(append, range(15)))
        self.assertEqual(len(conversations.get(cid, "alice")["messages"]), 30)
        self.assertEqual(list(self.path.parent.glob("conversations_*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
