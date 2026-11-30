"""
RAG API Server for Unity Integration
------------------------------------
Unity calls this server with text or audio questions.

LOGIN:
    POST /login
    Body: {"username": "admin", "password": "admin123", "expected_role": "admin"|"user"|null}
    Response: {"success": true, "message": "Login successful", "role": "admin"|"user",
               "token": "...", "expires_at": 1234567890.0}
    Always returns HTTP 200 -- check the "success" field, not the status code.
    On success, "token" is a bearer session token (see sessions.py) valid for
    SESSION_TTL_SECONDS. It does not gate /ask or /ask_audio, which remain
    open regardless of login state. There is no self-service registration --
    an account only exists if an admin created it via the admin panel below.
    expected_role reflects which login path the front end offered (Admin
    vs User) -- if the account's real role doesn't match, login fails even
    with correct credentials.
    POST /logout   Header: Authorization: Bearer <token> -- invalidates that
                   token server-side. Any expired/invalid token, on any
                   endpoint below, gets HTTP 401.

ADMIN (each requires Header: Authorization: Bearer <token> carrying the
"users.manage" permission -- admins hold it implicitly, see auth.py):
    POST /admin/users/list        (no body)
    POST /admin/users/add         Body: {username, password, full_name, role, permissions?}
    POST /admin/users/delete      Body: {target_username}
    POST /admin/users/permissions Body: {target_username, permissions}
                                   Overwrites a user's granted permission
                                   list (auth.KNOWN_PERMISSIONS); forces
                                   their existing session(s) to re-login so
                                   the change takes effect immediately.
    POST /admin/users/update      Body: {target_username, full_name, role, permissions?, password?}
                                   Edits a non-administrator account (name,
                                   role, permissions, optional new password
                                   of 8+ characters); administrator accounts
                                   are protected. Also forces re-login.

LOGBOOK: a running defect log (SER/DATE OCCURRED/DEFECT/CAUSE/ACTION
TAKEN/UNDERTAKEN BY/DART NO/SPARES USED/TAKEN ON HAND/COMPLETED ON/
REMARKS/VIDEO). A row is auto-created whenever a question matches a
known fault, with DEFECT and ACTION TAKEN filled in automatically
(action_taken = the procedure text we just answered with). /ask and
/ask_audio return that row's SER as "logbook_ser" so the caller (Unity
or the web UI) can follow up on it later -- the caller must hold onto
this value itself; the server has no way to know which fault a later
acknowledge call refers to otherwise (a conversation can cover several
questions/faults, and only the caller knows which one it's resolving).
The remaining fields -- cause, dart_no, spares_used, undertaken_by --
need a human to know them, either an admin editing the row later from
the admin logbook UI, or Unity passing them along in the acknowledge
call if its own UI collects them from the technician.
    POST /logbook/list        Body: {month?, year?} -- open, no auth.
                               Returns all entries plus a monthly
                               brought-forward/occurred/rectified/
                               outstanding summary.
    POST /logbook/add         Body: {<entry fields>} -- requires "logbook.write".
    POST /logbook/update      Body: {ser, <entry fields>} -- requires "logbook.write".
    POST /logbook/delete      Body: {ser} -- requires "logbook.write".
    GET  /logbook/import/template
                               Admin/Super Admin only. Downloads the sample
                               workbook an admin fills in before importing --
                               its header row is the column contract the
                               import below reads. Rebuild it with
                               scripts/build_logbook_import_template.py.
    POST /logbook/import      multipart/form-data field: import_file
                               (.xlsx or .csv) -- Admin/Super Admin only.
                               Bulk-adds real past defect records (e.g.
                               collected on a TASL/fleet site visit), each
                               tagged source="historical_import" so they
                               stay distinguishable from the live-logged
                               stream. See logbook.import_historical_defects.
    POST /logbook/acknowledge multipart/form-data fields: ser, resolved,
                               video_url?, video_file?, cause?,
                               undertaken_by?, dart_no?, spares_used? --
                               open, no auth. The one call Unity makes
                               after the technician finishes: marks
                               resolved/not-resolved (sets COMPLETED ON
                               when resolved=true) and attaches the video
                               however it comes in -- an already-hosted
                               video_url, or the raw video_file -- both
                               in this same request. Only ser and resolved
                               are required; everything else is optional.
                               multipart/form-data (not JSON) because
                               video_file requires it.
    add/update/delete (and Maintenance completions) also update spares
    stock and return "stock_warnings" -- see SPARES STOCK below.
SPARES STOCK: stock on hand per catalogue part plus its movement history
(spares_stock.py, data/spares_stock.json). A Completed Logbook record's
Used/Replaced/Installed parts are taken from stock automatically; editing,
reopening or deleting that record corrects stock with matching entries.
    GET  /spares/stock?limit=50   Any signed-in user. Stock per part, last
                                   change per part, recent movements,
                                   adjust reasons and "can_adjust".
    GET  /spares/stock/{part_id}/history   Any signed-in user.
    POST /spares/stock/{part_id}/adjust    Admin/Super Admin only. Body:
                                   {mode: add|remove|set, quantity, reason,
                                   note?}. 400 if it would go below zero.
DOCUMENTS: manuals/videos/presentations/photos shown on the "Available
Documents" hub screen, plus the fixed Excel reference link.
    GET  /documents           Open, no auth. Returns the fixed Excel link
                               plus every uploaded document.
    POST /documents/upload    multipart/form-data fields: display_name?,
                               doc_file -- requires "documents.manage".
    POST /documents/rename    Body: {id, name} -- requires "documents.manage".
                               Changes the title shown in the library.
    POST /documents/delete    Body: {id} -- requires "documents.manage".

TEXT:
    POST /ask
    Body: {"question": "why is FSU failing", "username": "sindhu01",
           "defer_audio": false, "visual_session_id": "session-..."?}
    username is optional -- if given (the logged-in user asking), it's used
    to pre-fill UNDERTAKEN BY on the logbook row auto-created for a fault
    match, on the assumption that whoever asked is the one handling it.

AUDIO:
    POST /ask_audio
    multipart/form-data fields: audio_file, username? (same as above),
    defer_audio? (default false)

TEXT-ONLY (no audio -- for external voice agents that do their own STT/TTS,
e.g. Dograh):
    POST /rag/query
    Body: {"question": "...", "username": "..."?,
           "visual_session_id": "session-..."?}
    Response: {"answer": "...", "language": "en"|"hi"|"hinglish",
               "animation_trigger": "fault_1"|null, "logbook_ser": "..."|null}

RESPONSE CONTRACT (/ask, /ask_audio):
{
  "response": "answer text shown to user",
  "animation_trigger": "fault_1" | null,
  "animation_details": {
    "mode": "fixed_fault_guide" | "single_trigger" | "none",
    "animation_required": true | false,
    "steps": [{"step_number": 1, "machine": "PCR", "part": "SCG",
               "action": "...", "animation_id": "fault_1_step_1"}]
  },
  "audio_base64": "base64 MP3 audio",
  "audio_pending": false,
  "audio_job_id": null
}

By default audio is generated inline so existing Unity clients receive both
response text and speech. A caller can set defer_audio=true to receive the
complete text immediately while speech is generated in a background job.
audio_pending and audio_job_id expose progress and the completed audio through
GET /tts/jobs/{job_id}; the web client plays it only after Read Aloud is clicked.
Maya supplies local English, Hindi and Hinglish PCM, encoded as MP3 with
lameenc for Unity and web playback.

RUNTIME TTS:
    POST /tts/synthesize
    Body: {"text": "Check the receiver unit.", "language": "en"|"hi"|"hinglish"}
    Response: {"success": true, "audio_id": "runtime-tts-...",
               "audio_available": true, "audio_format": "mp3",
               "audio_mime_type": "audio/mpeg", "audio_base64": "..."}
    Generates one cacheable MP3 using the same local server voice as /ask.
    It does not create or advance a Visual Guide session.
"""

import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import base64
import asyncio
import hashlib
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import contextvars
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, WebSocket, Depends, Header, Response, Request
from pydantic import BaseModel, Field
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
import uvicorn

import storage_resolver as storage
import storage_runtime
import ship_registry
import platform_api
import quest_gateway
def _quiesce_ship_runtime():
    status = quest_gateway._request('GET', '/v1/status')
    if status and status.get('navika_cast', {}).get('recording', {}).get('active'):
        if not quest_gateway._request('POST', '/v1/recording/stop', timeout=10):
            raise storage.StorageError('Active recording could not be finalized; no backup/reset was performed')
        stopped = quest_gateway._request('GET', '/v1/status')
        if not stopped or stopped.get('navika_cast', {}).get('recording', {}).get('active'):
            raise storage.StorageError('Recording writer is still active; no backup/reset was performed')
    quest_gateway.stop()
    if quest_gateway._request('GET', '/health'):
        raise storage.StorageError('Quest Gateway has not stopped. No backup/reset was performed; stop the gateway and retry.')

storage_runtime.register_hook('application', _quiesce_ship_runtime)
storage_runtime.claim_worker()
storage.capture_startup_binding()
try:
    ship_registry.boot_verify()
    __import__('import_store').recover_pending()
except (ValueError, OSError) as _boot_error:
    # Keep company recovery routes available; operational requests remain blocked.
    __import__('platform_metadata').Repository().set_maintenance(True)
    logging.getLogger(__name__).error('Storage restart verification requires recovery: %s', type(_boot_error).__name__)

from fault_router import FaultRouter
from retrieval import RAGRetriever
from generation import generate_answer
from tts_module import (
    _backend_id,
    TTS_NORMALIZATION_VERSION,
    cached_text_to_speech_base64,
    get_cached_tts_path,
    text_to_speech_base64,
    text_to_speech_stream,
    warm_up_hindi_tts,
)
import maya3_tts
from stt_module import transcribe_audio
import auth
from auth import verify_login, list_users, add_user, delete_user, get_user_permissions, set_user_permissions, update_user_account, server_time_of_day
from language_detect import detect_language, translate_to_english, transliterate_to_hinglish
from query_correction import correct_typos, unsupported_explicit_terms
import sessions
import settings_store
import fault_data_store
import reference_content_store
import audit_log
import logbook
import documents
import spare_parts
import spares_stock
import reference_gallery
import reference_videos
import ship_overrides
import ship_content_api
import video_api
import subsystem_walkthrough
import maintenance_schedule
import visual_transport
import visual_guide_service
import validation_service
import usb_bridge
import quest_gateway
import quest_capture
import subsystem_detail_api
import work_answer
import assistant_intents
import assistant_resources
import conversation_memory
from evidence_scope import resolve_followup_question, scope_evidence
import conversations
import conversation_api
import runtime_security
from file_safety import contained_file, copy_upload, valid_video_url
from runtime_config import OLLAMA_GENERATE_URL

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"
BRANDING_DIR = PROJECT_ROOT / "Logo"
DATA_DIR = PROJECT_ROOT / "data"
MEDIA_DIR = PROJECT_ROOT / "media"
SCREEN_CAST_DIR = PROJECT_ROOT / "screen_copy_web"
SUBSYSTEM_MODELS_DIR = PROJECT_ROOT / "3D ASR 3D Models"
SUBSYSTEM_LOGOS_DIR = PROJECT_ROOT / "Subsystem Logo"

DEFAULT_LOG_DIR = MEDIA_DIR / "logs"
DEFAULT_LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE_PATH = os.environ.get(
    "RAG_SERVER_LOG_PATH",
    str(DEFAULT_LOG_DIR / "rag_server.log"),
)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE_PATH, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)
log = logging.getLogger("rag_server")

app = FastAPI(dependencies=[Depends(runtime_security.authorize_request)], title="NAVIKA — 3D ASR Radar Virtual Assistant API")
app.include_router(subsystem_detail_api.router)

NO_INFORMATION_RESPONSE = {
    "en": "I couldn't find relevant information in the knowledge base for this question.",
    "hi": "Mujhe iss prashn se sambandhit jaankari upalabdh gyaan aadhar mein nahi mili.",
    "hinglish": "Mujhe is question se related jaankari available knowledge base mein nahi mili.",
}

_PROCEDURE_QUESTION_RE = re.compile(
    r"\b(how\s+to|how\s+do|perform|procedure|steps?|run|execute)\b",
    re.IGNORECASE,
)
_PROCEDURE_EVIDENCE_RE = re.compile(
    r"(?:\b(?:step\s*\d+|press|select|open|close|check|inspect|switch|remove|"
    r"insert|clean|connect|disconnect|start|stop|perform|execute|run)\b|^\s*\d+[.)])",
    re.IGNORECASE | re.MULTILINE,
)


def _lacks_requested_procedure(question, chunks):
    """Reject label/status-only retrieval for questions asking for instructions."""
    if not _PROCEDURE_QUESTION_RE.search(question):
        return False

    unique_texts = {
        " ".join((chunk.get("text") or "").split())
        for chunk in chunks
        if (chunk.get("text") or "").strip()
    }
    return not any(_PROCEDURE_EVIDENCE_RE.search(text) for text in unique_texts)


@app.exception_handler(spares_stock.StockRecoveryRequired)
async def stock_recovery_error(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc), "recovery_required": True})


@app.get("/")
def serve_index():
    return FileResponse(str(WEB_DIR / "index.html"), headers={"Cache-Control": "no-cache"})


# Python's bundled mimetypes DB (used by StaticFiles to set Content-Type)
# doesn't know the modern/legacy Office XML formats on some platforms
# (confirmed missing for .docx/.pptx on Windows) -- without a correct
# Content-Type, browsers always force-download the file regardless of the
# link's target="_blank". Registering these here doesn't make Office files
# preview inline (no browser has a native Word/PowerPoint viewer, and
# embedding an online viewer -- Google Docs/Office Online -- isn't an
# option for this offline app), but it does make every other served type
# (PDF, image, video) report itself correctly.
import mimetypes as _mimetypes
_mimetypes.add_type("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")
_mimetypes.add_type("application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx")
_mimetypes.add_type("application/msword", ".doc")
_mimetypes.add_type("application/vnd.ms-powerpoint", ".ppt")

# Scoped static mounts -- deliberately NOT `StaticFiles(directory=".")`.
# documents.json, and fault_data.json, and backend/ holds the source .py
# files; mounting either wholesale at /static would make all of those
# directly downloadable by anyone who guessed/knew the filename. Only the
# specific folders and files below need to be public, so only those are
# exposed -- everything else stays off the public route surface entirely,
# whether or not its path happens to be secret. Paths are absolute
# (PROJECT_ROOT-based) so serving is correct regardless of the process's
# current working directory when the server is launched.
app.mount("/static/uploaded_documents", storage_runtime.ScopedStaticFiles('document_files'), name="static-uploaded-documents")
app.mount("/static/default-documents", storage_runtime.ScopedStaticFiles(company_subdir='revisions/documents/files'), name="static-default-documents")
app.mount("/static/logbook_videos", storage_runtime.ScopedStaticFiles('logbook_media'), name="static-logbook-videos")
# The Pictures & Videos hub's Videos tab serves straight from this folder --
# see reference_videos.py, which auto-indexes it the same way
# reference_gallery.py auto-indexes the picture library (no admin upload step).
app.mount("/static/procedure-videos", storage_runtime.ScopedStaticFiles('videos', company_fallback='revisions/media/procedure_videos'), name="static-procedure-videos")
app.mount("/static/Processed_Dataset", storage_runtime.ScopedStaticFiles(processed=True), name="static-processed-dataset")
app.mount('/static/assets/spare-parts', storage_runtime.ScopedStaticFiles('spare_images'), name='static-spare-images')


# Files that keep the same URL when they change are sent with "no-cache", so
# browsers re-check them every time (a cheap 304 when unchanged). Without a
# Cache-Control header, browsers apply heuristic freshness and keep showing
# old CSS/JS after an update, even across server restarts.
class RevalidatedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static/assets", RevalidatedStaticFiles(directory=str(WEB_DIR / "assets")), name="static-web-assets")
# Approved Navy branding asset used by the authentication, navigation, and
# administration surfaces. Mount only this dedicated folder, not the project.
# Branding is deliberately sourced only from the distributable root Logo
# folder. It must remain available before, during, and after storage-mode
# transitions, so it is not resolved from company revisions.
app.mount("/static/branding", RevalidatedStaticFiles(directory=str(BRANDING_DIR)), name="static-branding")
# The walkthrough hub uses the canonical subsystem-code PNGs as card artwork.
# Keep the public mount narrowly scoped to this dedicated image directory.
app.mount("/static/subsystem-logos", StaticFiles(directory=str(SUBSYSTEM_LOGOS_DIR)), name="static-subsystem-logos")
# The walkthrough viewer needs read-only access to its dedicated model asset
# directory. Keep this narrowly scoped so no other project files are exposed.
app.mount("/static/subsystem-models", StaticFiles(directory=str(SUBSYSTEM_MODELS_DIR)), name="static-subsystem-models")
# The equipment guide's "Visual Reference" filmstrip serves its pictures/diagrams
# straight from this curated "<CODE> IMAGES" folder set (see
# subsystem_walkthrough.SUBSYSTEM_MEDIA_DIR) -- narrowly scoped, like the mounts above.
app.mount("/static/subsystem-media", StaticFiles(directory=str(MEDIA_DIR / "SUBSYSTEMS")), name="static-subsystem-media")
# Serve the self-contained Screen Cast renderer from the same origin as the
# assistant. It receives frames from the local Quest Gateway; it never owns
# WebUSB, ADB or Scrcpy itself. Revalidated (no-cache) so a changed panel,
# e.g. its dark theme, is never shown from a stale browser copy.
app.mount("/screen-cast", RevalidatedStaticFiles(directory=str(SCREEN_CAST_DIR), html=True), name="screen-cast")
# NAVIKA Cast screenshots (PNG decoded on this PC from the headset's own H.264 stream).
app.mount("/static/quest-screenshots", storage_runtime.ScopedStaticFiles('screenshots'), name="static-quest-screenshots")


@app.on_event("startup")
def start_quest_gateway():
    """Start the private loopback supervisor without touching a headset yet."""
    log.info(
        "Server startup paths: project_root=%s data_dir=%s media_dir=%s log_file=%s",
        PROJECT_ROOT,
        DATA_DIR,
        MEDIA_DIR,
        LOG_FILE_PATH,
    )
    if not storage.operational() or storage.state()['maintenance']:
        log.info('Quest Gateway remains stopped until local storage is ready.')
        return
    status = quest_gateway.ensure_started()
    log.info("Quest Gateway supervisor: %s (%s)", status.get("state"), status.get("diagnostic_code"))


@app.on_event("shutdown")
def stop_quest_gateway():
    log.info("Server shutdown requested; stopping Quest Gateway supervisor.")
    quest_gateway.stop()
    log.info("Server shutdown complete.")


@app.get("/static/script.js")
def serve_script():
    return FileResponse(str(WEB_DIR / "script.js"), headers={"Cache-Control": "no-cache"})


@app.get("/static/professional.css")
def serve_professional_css():
    return FileResponse(str(WEB_DIR / "professional.css"), media_type="text/css", headers={"Cache-Control": "no-cache"})


@app.get("/static/Consolidated_Faults.xlsx")
def serve_faults_excel():
    return FileResponse(str(storage.path('fault_excel')))

log.info("Starting up: loading retriever...")
retriever = RAGRetriever()
# The picture index links number-named manual figures to their page text.
assistant_resources.chunk_source = lambda: (retriever._all_documents, retriever._all_metadatas)
log.info("Starting up: loading fault router...")
fault_router = FaultRouter(embedding_model=retriever.model)
assistant_resources.fault_lookup = lambda fault_id: next(
    (fault for fault in fault_router.faults if fault.get("fault_id") == fault_id), None)


def _warm_up_ollama():
    """Sends one throwaway prompt to Ollama at startup so the model is
    already loaded into memory before the first real question arrives.
    Without this, the first request that needs an LLM call (fault intent
    check, typo correction, or generation) pays Ollama's cold-start cost --
    observed in practice at ~9 seconds -- in front of whoever asks it,
    which is a bad first impression in a live demo. Failure here (e.g.
    Ollama not running yet) is logged and swallowed, not fatal -- the
    first real request will just pay the cold-start cost itself instead,
    exactly as it did before this existed."""
    import requests as _requests
    try:
        _requests.post(
            OLLAMA_GENERATE_URL,
            json={"model": "qwen2.5-14b-radar", "prompt": "Hello", "stream": False, "options": {"num_predict": 1}},
            timeout=30,
        )
        log.info("Ollama warm-up complete.")
    except Exception as e:
        log.warning(f"Ollama warm-up failed ({e}) -- first real request will pay the cold-start cost instead.")


log.info("Warming up Ollama...")
_warm_up_ollama()

tts_preload_started_at = time.perf_counter()
log.info("Starting local Maya English/Hindi/Hinglish TTS...")
try:
    warm_up_hindi_tts()
    log.info(
        "Maya preload completed in %.2fs.",
        time.perf_counter() - tts_preload_started_at,
    )
except Exception:
    log.exception("TTS preload failed; some speech audio may remain unavailable.")

log.info(
    "Startup complete. Server is ready; speech status is exposed by /health. "
    "(Offline Whisper STT loads lazily on the first audio request.)"
)


class QuestionRequest(BaseModel):
    question: str
    username: Optional[str] = None
    defer_audio: bool = False
    visual_session_id: Optional[str] = None
    # Opaque id the browser/app mints once per chat session and resends on
    # every question, enabling short-term follow-up memory (see
    # conversation_memory.py). Optional and backward-compatible: omitted,
    # the question is answered independently exactly as before.
    conversation_id: Optional[str] = None


class LoginRequest(BaseModel):
    username: str
    password: str
    expected_role: Optional[str] = None


class LoginResponse(BaseModel):
    success: bool
    message: str
    role: Optional[str] = None
    token: Optional[str] = None
    expires_at: Optional[float] = None
    permissions: list[str] = Field(default_factory=list)


class AdminUserActionRequest(BaseModel):
    target_username: str


class AdminAddUserRequest(BaseModel):
    username: str
    password: str
    full_name: str
    role: str = "user"
    permissions: list[str] = Field(default_factory=list)


class AdminSetPermissionsRequest(BaseModel):
    target_username: str
    permissions: list[str] = Field(default_factory=list)


class AdminUserUpdateRequest(BaseModel):
    target_username: str
    full_name: str
    role: str = "user"
    permissions: list[str] = Field(default_factory=list)
    password: Optional[str] = None


class SuperadminUserUpdateRequest(BaseModel):
    target_username: str
    full_name: str
    role: str
    permissions: list[str] = Field(default_factory=list)
    password: Optional[str] = None


class UserInfo(BaseModel):
    username: str
    full_name: str
    role: str
    permissions: list[str] = Field(default_factory=list)


class AdminUsersResponse(BaseModel):
    success: bool
    message: str
    users: list[UserInfo] = []


class AdminActionResponse(BaseModel):
    success: bool
    message: str


class AskResponse(BaseModel):
    response: str
    related_videos: list[dict] = Field(default_factory=list)
    related_resources: dict = Field(default_factory=dict)
    language: str = "en"
    animation_trigger: Optional[str] = None
    audio_base64: str
    question_text: Optional[str] = None
    logbook_ser: Optional[str] = None
    audio_job_id: Optional[str] = None
    audio_pending: bool = False
    audio_chunks_delivered: int = 0
    is_fixed_fault: bool = False
    fault_id: Optional[str] = None
    validation_available: bool = False
    validation_workflow_id: Optional[str] = None
    clarification_required: bool = False
    clarification_options: list[str] = Field(default_factory=list)
    clarification_fault_name: Optional[str] = None
    clarification_question: Optional[str] = None
    visual_guide_available: bool = False
    visual_guide_id: Optional[str] = None
    visual_guide_title: Optional[str] = None
    visual_guide_step_count: int = 0
    animation_details: dict = Field(default_factory=dict)
    work_answer: dict = Field(default_factory=dict)
    # Echoes the request's conversation_id, or a freshly minted one when the
    # caller didn't send one -- the caller resends this value on its next
    # question to keep this conversation's follow-up memory.
    conversation_id: Optional[str] = None


class TTSJobResponse(BaseModel):
    status: str
    audio_base64: str = ""
    audio_chunks: list[str] = Field(default_factory=list)
    next_chunk_index: int = 0
    error: Optional[str] = None


class RuntimeTTSRequest(BaseModel):
    """One complete server-quality MP3 for an external runtime client.

    Visual Guide uses this only when its optional pre-generated step clip is
    unavailable. It deliberately shares the normal TTS module so Unity hears
    the same fixed English/Hindi voices as the local NAVIKA application.
    """

    text: str = Field(..., min_length=1, max_length=4000)
    language: str = "en"


class RuntimeTTSResponse(BaseModel):
    success: bool
    audio_id: str
    language: str
    audio_available: bool
    audio_format: str = "mp3"
    audio_mime_type: str = "audio/mpeg"
    audio_encoding: str = "base64"
    audio_base64: str = ""
    error: Optional[str] = None


class RAGToolRequest(BaseModel):
    question: str
    username: Optional[str] = None
    visual_session_id: Optional[str] = None
    # See QuestionRequest.conversation_id.
    conversation_id: Optional[str] = None


class RAGToolResponse(BaseModel):
    answer: str
    related_videos: list[dict] = Field(default_factory=list)
    related_resources: dict = Field(default_factory=dict)
    language: str
    animation_trigger: Optional[str] = None
    logbook_ser: Optional[str] = None
    is_fixed_fault: bool = False
    fault_id: Optional[str] = None
    validation_available: bool = False
    validation_workflow_id: Optional[str] = None
    clarification_required: bool = False
    clarification_options: list[str] = Field(default_factory=list)
    clarification_fault_name: Optional[str] = None
    clarification_question: Optional[str] = None
    visual_guide_available: bool = False
    visual_guide_id: Optional[str] = None
    visual_guide_title: Optional[str] = None
    visual_guide_step_count: int = 0
    animation_details: dict = Field(default_factory=dict)
    work_answer: dict = Field(default_factory=dict)
    # See AskResponse.conversation_id.
    conversation_id: Optional[str] = None


class LogbookEntryFields(BaseModel):
    record_type: Optional[str] = None
    date_occurred: Optional[str] = None
    defect: Optional[str] = None
    ship_name: Optional[str] = None
    cause: Optional[str] = None
    action_taken: Optional[str] = None
    undertaken_by: Optional[str] = None
    dart_no: Optional[str] = None
    spares_used: Optional[str] = None
    taken_on_hand: Optional[str] = None
    completed_on: Optional[str] = None
    remarks: Optional[str] = None
    video: Optional[str] = None
    asset_name: Optional[str] = None
    asset_id: Optional[str] = None
    asset_serial: Optional[str] = None
    asset_location: Optional[str] = None
    reported_by: Optional[str] = None
    work_status: Optional[str] = None
    diagnosis: Optional[str] = None
    actual_work: Optional[str] = None
    parts: list[dict] = Field(default_factory=list)
    no_parts_used: Optional[bool] = None
    verification_test: Optional[str] = None
    verification_result: Optional[str] = None
    verified_by: Optional[str] = None
    follow_up_date: Optional[str] = None
    work_started_at: Optional[str] = None
    work_ended_at: Optional[str] = None
    guidance_source: Optional[str] = None
    source: Optional[str] = None


class LogbookAddRequest(LogbookEntryFields):
    pass


class LogbookUpdateRequest(LogbookEntryFields):
    ser: str


class LogbookDeleteRequest(BaseModel):
    ser: str


class LogbookListRequest(BaseModel):
    month: Optional[int] = None
    year: Optional[int] = None
    record_type: Optional[str] = None


class LogbookSummaryBucket(BaseModel):
    count: int
    sl_nos: list[str]


class LogbookSummary(BaseModel):
    month: int
    year: int
    brought_forward: LogbookSummaryBucket
    occurred: LogbookSummaryBucket
    rectified: LogbookSummaryBucket
    outstanding: LogbookSummaryBucket


class LogbookEntry(BaseModel):
    ser: str
    date_occurred: str
    defect: str
    cause: str
    action_taken: str
    undertaken_by: str
    dart_no: str
    spares_used: str
    taken_on_hand: str
    completed_on: str
    remarks: str
    video: str = ""
    fault_id: Optional[str] = None
    record_type: str = "maintenance"
    ship_name: str = ""
    asset_name: str = ""
    asset_id: str = ""
    asset_serial: str = ""
    asset_location: str = ""
    reported_by: str = ""
    work_status: str = ""
    diagnosis: str = ""
    actual_work: str = ""
    parts: list[dict] = Field(default_factory=list)
    no_parts_used: bool = False
    verification_test: str = ""
    verification_result: str = ""
    verified_by: str = ""
    follow_up_date: str = ""
    work_started_at: str = ""
    work_ended_at: str = ""
    guidance_source: str = ""
    recommended_parts: list[dict] = Field(default_factory=list)
    source: str = "live"


class DocumentDeleteRequest(BaseModel):
    id: int


class DocumentRenameRequest(BaseModel):
    id: int
    name: str


class LogbookListResponse(BaseModel):
    success: bool
    message: str = "OK"
    entries: list[LogbookEntry] = []
    summary: Optional[LogbookSummary] = None


class LogbookActionResponse(BaseModel):
    success: bool
    message: str
    # Spares stock that could not be taken in full when this change was saved.
    stock_warnings: list[str] = []


class MaintenanceInitializeRequest(BaseModel):
    baseline_date: str
    task_dates: dict[str, str] = Field(default_factory=dict)


class MaintenanceCompleteRequest(BaseModel):
    task_key: str
    completed_date: Optional[str] = None
    completion_details: dict = Field(default_factory=dict)


class MaintenanceSkipRequest(BaseModel):
    task_keys: list[str] = Field(default_factory=list)


class VisualSessionRequest(BaseModel):
    device_id: str
    app_version: str = ""
    transport: str = ""


class UsbBridgeStatusRequest(BaseModel):
    state: str
    device_id: str = ""
    device_name: str = ""


class VisualScanRequest(BaseModel):
    device_id: str
    session_id: str
    marker_id: str
    timestamp_utc_ms: Optional[int] = None


class VisualAIQuestionRequest(BaseModel):
    question: str
    username: Optional[str] = None


class VisualGuideStartRequest(BaseModel):
    fault_id: str
    original_question: str
    username: str = ""
    language: str = "en"
    device_id: str
    visual_session_id: str


class VisualGuideAssistantStep(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class VisualGuideAssistantStartRequest(BaseModel):
    """Technician-selected structured Assistant guidance for Quest.

    It carries readable instructions only.  It cannot request 3D targets from
    generated text; approved fault procedures keep using VisualGuideStartRequest.
    """
    title: str = Field(default="Assistant visual guide", max_length=160)
    steps: list[VisualGuideAssistantStep] = Field(min_length=1, max_length=30)
    original_question: str = Field(default="", max_length=4000)
    username: str = Field(default="", max_length=120)
    language: str = "en"
    device_id: str
    visual_session_id: str


class VisualGuideResolveRequest(BaseModel):
    """Resolve a technician's wording to an already-approved Quest guide."""
    question: str = Field(min_length=1, max_length=2000)


class VisualGuideNextRequest(BaseModel):
    device_id: str
    expected_step: int
    request_id: str


class VisualGuideResyncRequest(BaseModel):
    """Quest asks for its authoritative current guide step to be re-sent."""
    device_id: str
    visual_session_id: str


class VisualGuideQueryRequest(VisualGuideNextRequest):
    question: str
    defer_audio: bool = True


class VisualGuideQueryCompleteRequest(BaseModel):
    device_id: str
    query_id: str
    request_id: str


class ValidationStartRequest(BaseModel):
    device_id: str = ""
    visual_session_id: str = ""
    fault_id: str
    workflow_id: str
    started_by: str = ""


def _fault_asset_context(fault_id):
    """Return only the asset facts present in the approved fault catalogue."""
    source = next(
        (fault for fault in fault_router.faults if fault.get("fault_id") == fault_id),
        {},
    )
    asset_id = str(source.get("subsystem") or "").strip().upper()
    if not asset_id and fault_id and "_" in fault_id:
        inferred = str(fault_id).split("_", 1)[0].upper()
        asset_id = "" if inferred == "FAULT" else inferred
    return {
        "asset_id": asset_id,
        "asset_name": str(source.get("subsystem_full") or asset_id or "").strip(),
    }


# A request for a language outside what the app can actually speak back
# (voice output is fixed to English/Hindi/Hinglish -- see docs/ARCHITECTURE.md
# Section 10). Answered deterministically, before the question ever reaches
# the LLM: routing this through the shared system prompt instead (tried
# first) measurably degraded unrelated behavior elsewhere -- "Tell me a
# joke" started fabricating an ungrounded joke instead of correctly
# refusing, just from one more instruction being added to that shared
# prompt -- so this stays a plain deterministic check, like the
# subsystem_walkthrough special cases below.
_UNSUPPORTED_LANGUAGE_NAMES = {
    "french": "French", "spanish": "Spanish", "german": "German",
    "chinese": "Chinese", "mandarin": "Mandarin", "japanese": "Japanese",
    "korean": "Korean", "russian": "Russian", "arabic": "Arabic",
    "portuguese": "Portuguese", "italian": "Italian", "dutch": "Dutch",
    "tamil": "Tamil", "telugu": "Telugu", "bengali": "Bengali",
    "marathi": "Marathi", "gujarati": "Gujarati", "punjabi": "Punjabi",
    "kannada": "Kannada", "malayalam": "Malayalam", "urdu": "Urdu",
}
_LANGUAGE_REQUEST_RE = re.compile(
    r"\b(?:speak|talk|respond|reply|answer|communicate|write|chat)\b[\s\S]{0,20}\bin\s+("
    + "|".join(_UNSUPPORTED_LANGUAGE_NAMES.keys()) + r")\b",
    re.IGNORECASE,
)


def _unsupported_language_request(question_text):
    match = _LANGUAGE_REQUEST_RE.search(question_text)
    return _UNSUPPORTED_LANGUAGE_NAMES[match.group(1).lower()] if match else None


def handle_question(question_text, asked_by=None, conversation_id=None):
    """Core logic shared by both text and audio endpoints.

    `conversation_id` is an optional caller-controlled key for short-term
    follow-up memory (see conversation_memory.py) -- omitted, every question
    is answered independently exactly as before. Every code path below still
    returns through this one function, so the recorded turn (and the extra
    fault-routing retry against the conversation's last fault, further down)
    apply uniformly regardless of which return statement below fires.
    """
    result = _handle_question_inner(question_text, asked_by, conversation_id)
    if conversation_id and result.get("response"):
        conversation_memory.remember(
            conversation_id,
            question_text,
            result["response"],
            language=result.get("language"),
            fault_id=result.get("fault_id"),
        )
    return result


def _handle_question_inner(question_text, asked_by=None, conversation_id=None):
    question_text = question_text.strip()
    log.info(f"Processing question: {question_text}")

    if not question_text:
        return {
            "response": "Empty question received.",
            "animation_trigger": None,
            "language": "en",
        }

    language = detect_language(question_text)
    log.info(f"Detected language: {language}")

    unsupported_language = _unsupported_language_request(question_text)
    if unsupported_language:
        log.info("Declining unsupported language request: %s", unsupported_language)
        return {
            "response": (
                f"NAVIKA currently supports English, Hindi, and Hinglish only "
                f"-- {unsupported_language} isn't available for speech output yet. "
                "How can I help with the 3D ASR radar in one of those?"
            ),
            "animation_trigger": None,
            "language": "en",
            "question_text": question_text,
        }

    # A subsystem inventory is a corpus-wide fact, not a page-retrieval
    # question. Answer it from the same canonical records that drive the
    # Subsystem Walkthrough UI; top-k RAG can only see a partial list and
    # previously produced inconsistent counts.
    if subsystem_walkthrough.is_inventory_question(question_text):
        log.info("Matched canonical subsystem inventory question.")
        return {
            "response": subsystem_walkthrough.subsystem_inventory_answer(language),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    if subsystem_walkthrough.is_power_flow_question(question_text):
        log.info("Matched canonical structured power-flow question.")
        return {
            "response": subsystem_walkthrough.power_flow_answer(language),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    overview_code = subsystem_walkthrough.match_overview_question(question_text)
    if overview_code:
        log.info("Matched canonical subsystem overview question for %s.", overview_code)
        return {
            "response": subsystem_walkthrough.subsystem_overview_answer(
                overview_code, language
            ),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    poc_workflow = validation_service.match_poc_fault(question_text)
    if poc_workflow:
        procedure_text = validation_service.procedure_answer(poc_workflow)
        logbook_ser = None
        try:
            entry = logbook.auto_log_fault(
                poc_workflow["fault_name"],
                poc_workflow["fault_id"],
                procedure_text,
                "POC simulated validation fault",
                [],
                asked_by,
            )
            logbook_ser = entry["ser"]
        except Exception:
            log.exception("Failed to auto-log POC validation fault")
        return {
            "response": procedure_text,
            "animation_trigger": "poc_marker_validation",
            "language": language,
            "logbook_ser": logbook_ser,
            "is_fixed_fault": True,
            "fault_id": poc_workflow["fault_id"],
            "validation_available": True,
            "validation_workflow_id": poc_workflow["workflow_id"],
        }

    # Fault routing (keyword/semantic matching) and retrieval both rely on
    # English embeddings/keywords -- a Hinglish question like "FSU kharab ho
    # gaya hai" won't match "FSU Global Failure" without this bridge. Route
    # and retrieve using the English translation; the reply still comes
    # back in the detected language via fixed_answer_hi / generate_answer.
    routing_text = question_text
    if language in {"hi", "hinglish"}:
        translate_started_at = time.perf_counter()
        routing_text = translate_to_english(question_text)
        log.info(f"Translated for routing ({time.perf_counter() - translate_started_at:.2f}s): {routing_text}")

    fault_started_at = time.perf_counter()
    fault_match = fault_router.match(routing_text)
    log.info(f"Fault routing took {time.perf_counter() - fault_started_at:.2f}s.")

    # A misspelled or speech-transcribed fault name used to be corrected only
    # after fault routing, which meant it could never reach the fixed-fault
    # catalogue. Correct once after an initial miss and give the router a
    # second chance before committing the question to general RAG.
    if not fault_match:
        correction_started_at = time.perf_counter()
        corrected_routing_text = correct_typos(routing_text)
        log.info(
            "Typo correction after routing miss took %.2fs: %s",
            time.perf_counter() - correction_started_at,
            corrected_routing_text,
        )
        if corrected_routing_text != routing_text:
            retry_started_at = time.perf_counter()
            fault_match = fault_router.match(corrected_routing_text)
            log.info(
                "Corrected fault-routing retry took %.2fs.",
                time.perf_counter() - retry_started_at,
            )
        routing_text = corrected_routing_text

    # REMOVED: a prior version of this bridge retried routing with the
    # conversation's last fault name folded into the question text (e.g.
    # "FSU Global Failure " + routing_text) whenever the plain question
    # didn't match and was short. That was unsound: fault_router.match()'s
    # substring pass finds the prepended fault name trivially, regardless of
    # what the new question actually asks, since the text is right there at
    # the front of the probe. In real use this meant almost *any* short
    # question asked after a fixed-fault match got stuck re-answering that
    # same fault -- confirmed live: "What is TX power supply", "What is
    # SCG", "What is ECBU" all incorrectly re-matched FSU Global Failure in
    # the same conversation, every time, until the chat was reset. Removed
    # rather than patched further; a mid-procedure follow-up ("Step 2 dobara
    # batao") now falls through to general RAG, which still has the prior
    # turn's context via conversation_memory's retrieval/generation blending
    # above -- just without the false-positive risk of gluing fault names
    # onto arbitrary new questions.

    if fault_match:
        if fault_match.get("clarification_required"):
            return {
                "response": fault_match["response"],
                "animation_trigger": None,
                "language": language,
                "is_fixed_fault": False,
                "clarification_required": True,
                "clarification_options": fault_match["clarification_options"],
                "clarification_fault_name": fault_match.get("clarification_fault_name"),
                "clarification_question": routing_text,
            }
        log.info(f"Fault match: {fault_match['fault_name']} -> {fault_match['animation_trigger']}")
        logbook_ser = None
        try:
            matched_spares = spare_parts.find_matching_part_records(fault_match["fixed_answer"])
            asset_context = _fault_asset_context(fault_match.get("fault_id"))
            logbook_entry = logbook.auto_log_fault(
                fault_match["fault_name"], fault_match.get("fault_id"), fault_match["fixed_answer"],
                fault_match.get("related_alarm"), matched_spares, asked_by,
                asset_id=asset_context["asset_id"],
                asset_name=asset_context["asset_name"],
                question_text=question_text,
            )
            logbook_ser = logbook_entry["ser"]
        except Exception:
            log.exception("Failed to auto-log fault to logbook")
        response_text = fault_match["fixed_answer"]
        if language in {"hi", "hinglish"} and fault_match.get("fixed_answer_hi"):
            response_text = fault_match["fixed_answer_hi"]
        return {
            "response": response_text,
            "animation_trigger": fault_match["animation_trigger"],
            "language": language,
            "logbook_ser": logbook_ser,
            "is_fixed_fault": True,
            "fault_id": fault_match.get("fault_id"),
            "fault_name": fault_match.get("fault_name"),
            "question_text": question_text,
            "validation_available": bool(
                validation_service.get_workflow_for_fault(fault_match.get("fault_id"))
            ),
            "validation_workflow_id": (
                validation_service.get_workflow_for_fault(fault_match.get("fault_id")) or {}
            ).get("workflow_id"),
        }

    log.info("No fault match. Running general RAG retrieval + generation...")
    # Resolve pronoun-only follow-ups to the nearest named topic. Independent
    # questions retain their own scope even when they contain few words.
    previous_turns = conversation_memory.recent_turns(conversation_id, limit=4) if conversation_id else []
    retrieval_query = resolve_followup_question(routing_text,previous_turns)
    if retrieval_query != routing_text:
        log.info('Resolved follow-up retrieval topic: %s',retrieval_query)

    retrieval_started_at = time.perf_counter()
    chunks = scope_evidence(retrieval_query,retriever.retrieve(retrieval_query))
    log.info(f"Retrieval took {time.perf_counter() - retrieval_started_at:.2f}s.")

    if not chunks:
        log.warning("No chunks retrieved for this question.")
        return {
            "response": NO_INFORMATION_RESPONSE.get(language, NO_INFORMATION_RESPONSE["en"]),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    # An explicit acronym or named "X module/unit/card" must actually occur
    # in the retrieved evidence. This prevents unsupported terms such as GPS
    # from drifting into a similar real component such as RPG.
    unsupported_terms = unsupported_explicit_terms(retrieval_query, chunks)
    if unsupported_terms:
        log.warning(
            "Refusing answer because explicit technical term(s) are absent "
            "from retrieved evidence: %s",
            unsupported_terms,
        )
        return {
            "response": NO_INFORMATION_RESPONSE.get(language, NO_INFORMATION_RESPONSE["en"]),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    if _lacks_requested_procedure(routing_text, chunks):
        log.warning(
            "Retrieved chunks mention the subject but contain no procedural evidence."
        )
        return {
            "response": NO_INFORMATION_RESPONSE.get(language, NO_INFORMATION_RESPONSE["en"]),
            "animation_trigger": None,
            "language": language,
            "question_text": question_text,
        }

    # Retrieval needs the English-translated, typo-corrected text (routing_text)
    # since embeddings/chunks are English. Generation is different: showing the
    # LLM an English-phrased question makes it answer in English even with an
    # explicit "respond in Hindi" instruction -- the visible question language
    # wins. So for Hindi/Hinglish, show it the original question instead, which
    # gives it a much stronger signal to continue the answer in that language.
    #
    # A question typed or spoken entirely in Devanagari is the exception:
    # showing that verbatim gave the model no Latin anchor at all, and the
    # instruction to answer in Hinglish (Latin script) lost to that pure-
    # script bias almost every time in practice -- confirmed live, every
    # all-Devanagari question in a real session exhausted the generation
    # retries and fell back to the generic apology. Transliterating it to
    # Hinglish first (same words/meaning, Latin script) keeps the language
    # signal generation needs without the bias toward Devanagari output.
    if language == "hi":
        generation_question = transliterate_to_hinglish(question_text)
    elif language == "hinglish":
        generation_question = question_text
    else:
        generation_question = retrieval_query

    generation_started_at = time.perf_counter()
    answer_text = generate_answer(
        generation_question,
        chunks,
        language=language,
        conversation_context=conversation_memory.context_block(conversation_id),
    )
    log.info(f"Generation took {time.perf_counter() - generation_started_at:.2f}s.")
    log.info(f"Generated answer using {len(chunks)} chunks.")
    return {
        "response": answer_text,
        "animation_trigger": None,
        "language": language,
        "question_text": question_text,
        "evidence_sources": work_answer.evidence_sources(chunks),
    }


_tts_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="maya-tts")
_tts_jobs = {}
_tts_jobs_lock = threading.Lock()
_TTS_JOB_TTL_SECONDS = 3600


def _animation_details(result):
    """Return one explicit, wire-safe animation contract for every answer."""
    fault_id = result.get("fault_id")
    guide = (
        visual_guide_service.get_guide(fault_id)
        if result.get("is_fixed_fault") and fault_id
        else None
    )
    if not guide:
        trigger = result.get("animation_trigger")
        if trigger:
            return {
                "mode": "single_trigger",
                "animation_required": True,
                "animation_trigger": trigger,
                "guide_id": None,
                "total_steps": 1,
                "steps": [{
                    "step_number": 1,
                    "title": "Response animation",
                    "instruction": result.get("response", ""),
                    "machine": "",
                    "part": "",
                    "action": "",
                    "catalog_match": "trigger_only",
                    "animation_id": trigger,
                }],
                "reason": "Play the approved response animation trigger.",
            }
        return {
            "mode": "none",
            "animation_required": False,
            "animation_trigger": result.get("animation_trigger"),
            "guide_id": None,
            "total_steps": 0,
            "steps": [],
            "reason": "No approved mixed-reality animation is mapped to this response.",
        }

    language = result.get("language", "en")
    steps = []
    for step in guide["steps"]:
        instruction = (
            step.get("instruction_hi") or step["instruction"]
            if language in {"hi", "hinglish"}
            else step["instruction"]
        )
        steps.append({
            "step_number": step["step_number"],
            "title": step["title"],
            "instruction": instruction,
            "machine": step.get("machine", ""),
            "part": step.get("part", ""),
            "action": step.get("action", ""),
            "catalog_match": step.get("catalog_match", "none"),
            "animation_id": step["animation_id"],
        })
    return {
        "mode": "fixed_fault_guide",
        "animation_required": True,
        "animation_trigger": guide["fault_animation_trigger"],
        "guide_id": guide["guide_id"],
        "total_steps": guide["total_steps"],
        "steps": steps,
        "reason": "Play the mapped steps in ascending step_number order.",
    }


def _mixed_reality_payload(result):
    """Build the complete assistant event sent back to the selected Quest."""
    guide_metadata = (
        visual_guide_service.guide_summary(result.get("fault_id"))
        if result.get("is_fixed_fault")
        else visual_guide_service.guide_summary(None)
    )
    work_answer_payload = work_answer.build_work_answer({**result, **guide_metadata})
    return {
        "response_text": result["response"],
        "response": result["response"],
        "language": result.get("language", "en"),
        "animation_trigger": result.get("animation_trigger"),
        "animation_details": _animation_details(result),
        "is_fixed_fault": result.get("is_fixed_fault", False),
        "fault_id": result.get("fault_id"),
        "logbook_ser": result.get("logbook_ser"),
        "clarification_required": result.get("clarification_required", False),
        "clarification_options": result.get("clarification_options", []),
        "validation_available": result.get("validation_available", False),
        "validation_workflow_id": result.get("validation_workflow_id"),
        # Unity may ignore this today, but the same safe answer classification
        # is available to every NAVIKA client without changing visual actions.
        "work_answer": work_answer_payload,
    }


def _queue_mixed_reality_response(visual_session_id, result):
    session_id = (visual_session_id or "").strip()
    if not session_id:
        return None
    payload = _mixed_reality_payload(result)
    event = visual_transport.enqueue_event(session_id, "ai_response", payload)
    if event is None:
        raise HTTPException(status_code=404, detail="Visual session not found")
    log.info(
        "MIXED REALITY RESPONSE QUEUED\n"
        "  session_id: %s\n"
        "  event_id: %s\n"
        "  sequence: %s\n"
        "  outgoing_json:\n%s",
        session_id,
        event["id"],
        event["sequence"],
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
    )
    return event


def _prune_tts_jobs():
    cutoff = time.monotonic() - _TTS_JOB_TTL_SECONDS
    with _tts_jobs_lock:
        expired = [
            job_id
            for job_id, job in _tts_jobs.items()
            if job["created_at"] < cutoff and job["status"] in {"complete", "failed"}
        ]
        for job_id in expired:
            _tts_jobs.pop(job_id, None)


def _run_tts_job(job_id, text, language):
    with _tts_jobs_lock:
        _tts_jobs[job_id]["status"] = "running"
    started_at = time.perf_counter()
    try:
        def publish_chunk(mp3_bytes, chunk_index):
            chunk_b64 = base64.b64encode(mp3_bytes).decode("ascii")
            with _tts_jobs_lock:
                _tts_jobs[job_id]["audio_chunks"].append(chunk_b64)
                _tts_jobs[job_id]["first_chunk_event"].set()
            log.info(
                "Deferred TTS job %s published audio chunk %d.",
                job_id,
                chunk_index,
            )

        audio_path = text_to_speech_stream(text, language, publish_chunk)
        audio_b64 = base64.b64encode(Path(audio_path).read_bytes()).decode("ascii")
        if not audio_b64:
            raise RuntimeError("TTS produced no audio")
        with _tts_jobs_lock:
            _tts_jobs[job_id].update(status="complete", audio_base64=audio_b64)
        log.info("Deferred TTS job %s completed in %.2fs.", job_id, time.perf_counter() - started_at)
    except Exception as exc:
        log.exception("Deferred TTS job %s failed: %s", job_id, exc)
        with _tts_jobs_lock:
            _tts_jobs[job_id].update(status="failed", error=str(exc))
            _tts_jobs[job_id]["first_chunk_event"].set()


def _schedule_tts(text, language):
    _prune_tts_jobs()
    job_id = uuid.uuid4().hex
    first_chunk_event = threading.Event()
    with _tts_jobs_lock:
        _tts_jobs[job_id] = {
            "status": "queued",
            "audio_base64": "",
            "audio_chunks": [],
            "first_chunk_event": first_chunk_event,
            "error": None,
            "created_at": time.monotonic(),
        }
    _tts_executor.submit(storage_runtime.background(_run_tts_job, job_id, text, language))
    return job_id, first_chunk_event


def build_response(result, defer_audio=False):
    """Adds MP3 audio to the simplified Unity response.

    TTS uses the local Maya service (MP3-encoded with lameenc); if synthesis fails,
    we return the
    response text with an empty audio_base64 rather than failing the whole
    request -- the text answer is still valid and useful on its own.
    """
    language = result.get("language", "en")
    guide_metadata = (
        visual_guide_service.guide_summary(result.get("fault_id"))
        if result.get("is_fixed_fault")
        else visual_guide_service.guide_summary(None)
    )
    animation_details = _animation_details(result)
    work_answer_payload = work_answer.build_work_answer({**result, **guide_metadata})
    # Return text immediately and publish playable Maya audio chunks from
    # a background job instead of blocking the visible answer.
    if defer_audio and language in {"en", "hi", "hinglish"}:
        job_id, _ = _schedule_tts(result["response"], language)
        log.info("Deferred Maya %s TTS as background job %s.", language, job_id)
        return AskResponse(
            response=result["response"],
            related_videos=result.get("related_videos", []),
            related_resources=result.get("related_resources") or {},
            language=language,
            animation_trigger=result["animation_trigger"],
            audio_base64="",
            question_text=result.get("question_text"),
            logbook_ser=result.get("logbook_ser"),
            audio_job_id=job_id,
            audio_pending=True,
            audio_chunks_delivered=0,
            is_fixed_fault=result.get("is_fixed_fault", False),
            fault_id=result.get("fault_id"),
            validation_available=result.get("validation_available", False),
            validation_workflow_id=result.get("validation_workflow_id"),
            clarification_required=result.get("clarification_required", False),
            clarification_options=result.get("clarification_options", []),
            clarification_fault_name=result.get("clarification_fault_name"),
            clarification_question=result.get("clarification_question"),
            animation_details=animation_details,
            work_answer=work_answer_payload,
            **guide_metadata,
        )

    log.info("Generating speech audio for answer...")
    tts_started_at = time.perf_counter()
    audio_b64 = text_to_speech_base64(result["response"], language=language)
    log.info(f"TTS took {time.perf_counter() - tts_started_at:.2f}s.")
    if not audio_b64:
        log.warning("No audio produced for this response; returning text-only.")

    return AskResponse(
        response=result["response"],
        related_videos=result.get("related_videos", []),
        related_resources=result.get("related_resources") or {},
        language=language,
        animation_trigger=result["animation_trigger"],
        audio_base64=audio_b64,
        question_text=result.get("question_text"),
        logbook_ser=result.get("logbook_ser"),
        is_fixed_fault=result.get("is_fixed_fault", False),
        fault_id=result.get("fault_id"),
        validation_available=result.get("validation_available", False),
        validation_workflow_id=result.get("validation_workflow_id"),
        clarification_required=result.get("clarification_required", False),
        clarification_options=result.get("clarification_options", []),
        clarification_fault_name=result.get("clarification_fault_name"),
        clarification_question=result.get("clarification_question"),
        animation_details=animation_details,
        work_answer=work_answer_payload,
        **guide_metadata,
    )


def get_current_session(request: Request, authorization: Optional[str] = Header(None)) -> dict:
    """Resolves 'Authorization: Bearer <token>' to a session dict. Raises
    401 if the header is missing/malformed or the token is unknown/expired,
    so every privileged endpoint gets a consistent failure mode instead of
    each one re-checking credentials its own way."""
    if not authorization or not authorization.startswith("Bearer "):
        if runtime_security.local_visual_request(request):
            return runtime_security.local_visual_principal()
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    token = authorization[len("Bearer "):].strip()
    session = sessions.get_session(token)
    if runtime_security.local_visual_request(request) and (not session or session.get("role") == "device"):
        return runtime_security.local_visual_principal()
    if not session:
        raise HTTPException(status_code=401, detail="Session expired or invalid; please log in again")
    return session


def require_permission(permission: str):
    """Dependency factory: gate an endpoint on one named permission. An
    admin session always passes (admins implicitly hold every permission --
    see auth.get_user_permissions), so this also covers the old "admin
    only" endpoints by picking the permission that matches their action.
    The hidden superadmin role passes too (see require_superadmin below) --
    purely additive, nothing here changes what a regular admin can do."""
    def _check(session: dict = Depends(get_current_session)) -> dict:
        if (
            session.get("role") not in ("admin", "ship_superadmin", "superadmin")
            and permission not in session.get("permissions", [])
        ):
            raise HTTPException(status_code=403, detail=f"Missing permission: {permission}")
        return session
    return _check


def require_superadmin(session: dict = Depends(get_current_session)) -> dict:
    """Gate for the hidden superadmin settings console. Deliberately
    stricter than require_permission's admin bypass -- a regular admin
    cannot reach these endpoints even though it passes every other
    admin-gated route, keeping this surface exclusive to the hidden
    credential (see auth._is_superadmin_username)."""
    if session.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="Not found")
    return session


def require_superadmin_console(session: dict = Depends(get_current_session)) -> dict:
    """Allow Platform Admin and Ship Super Admin into the control room.

    Installation registration, reset and rollback continue to use the stricter
    require_superadmin dependency on the /platform router.
    """
    if session.get("role") not in ("superadmin", "ship_superadmin"):
        raise HTTPException(status_code=403, detail="Not found")
    return session


def require_admin_role(session: dict = Depends(get_current_session)) -> dict:
    """Allow only full administrator accounts, including superadmin."""
    if session.get("role") not in ("admin", "ship_superadmin", "superadmin"):
        raise HTTPException(status_code=403, detail="Administrator access required")
    return session


def require_ship_content(session: dict = Depends(get_current_session)) -> dict:
    """Ship customization (ship_content_api): the registered ship's Ship Super
    Admin, or the Platform Admin. Admins keep their existing narrower
    abilities (e.g. the spares quantity editor) but not this surface."""
    if session.get("role") not in ("ship_superadmin", "superadmin"):
        raise HTTPException(status_code=403, detail="Ship Super Admin access required")
    return session


def _account_policy(session, target_role=None, new_role=None):
    """Who may manage which account (backend-enforced; the UI only mirrors it):

        Platform Admin -> Ship Super Admin, Admin, User
        Ship Super Admin     -> Admin, User
        Admin                -> User (and create Admin, as before)
        users.manage holder  -> User only

    Nobody can create or promote to Platform authority through accounts."""
    actor = session.get("role")
    if new_role is not None and new_role not in auth.ACCOUNT_ROLES:
        raise HTTPException(status_code=422, detail="Invalid role")
    if "ship_superadmin" in (target_role, new_role) and actor != "superadmin":
        raise HTTPException(status_code=403, detail="Only the Platform Admin can manage Ship Super Admin accounts")
    if "admin" in (target_role, new_role) and actor not in ("admin", "ship_superadmin", "superadmin"):
        raise HTTPException(status_code=403, detail="Only an admin can manage administrator accounts")


app.add_middleware(runtime_security.RuntimeSecurity)
app.add_middleware(storage_runtime.StorageBoundary)
app.include_router(platform_api.create_router(require_superadmin))
app.include_router(__import__('import_api').create_router(get_current_session, require_superadmin))
app.include_router(ship_content_api.create_router(require_ship_content))
app.include_router(__import__('combined_library').create_router(get_current_session))


@app.on_event('startup')
def prepare_library_read_index():
    """Build only changed read models before accepting library requests."""
    if storage.operational() and not storage.state()['maintenance']:
        import library_index
        for category in ('tools', 'spares', 'documents', 'logs'):
            library_index.ensure(category, {})
        threading.Thread(target=contextvars.copy_context().run, args=(assistant_resources.warm,),
                         name="picture-index-warm", daemon=True).start()

def _clear_ship_runtime():
    sessions.invalidate_operational()
    with conversation_memory._lock:
        conversation_memory._store.clear()
    with _tts_jobs_lock:
        _tts_jobs.clear()

storage_runtime.register_hook('application', _quiesce_ship_runtime)
storage_runtime.register_after_hook('application', _clear_ship_runtime)
app.include_router(runtime_security.create_router(require_admin_role, get_current_session))

app.include_router(conversation_api.create_router(get_current_session, require_superadmin_console))


def optional_assistant_session(request: Request, authorization: Optional[str] = Header(None)):
    # Legacy runtime callers remain supported; a supplied token must be valid.
    session = get_current_session(request=request, authorization=authorization) if authorization else None
    return session


app.include_router(video_api.create_router(get_current_session, require_admin_role, optional_assistant_session))


def related_videos_for_question(question, session, result):
    if result.get("clarification_required"):
        return []
    try:
        return reference_videos.recommend(question, session)
    except Exception:
        # Library failure must never prevent an answer/history/audio response.
        log.warning("Video recommendations unavailable", exc_info=True)
        return []


def _log_assistant_procedure(question, result, intents, primary, username):
    """Draft Logbook record for a work question answered with steps.

    Known faults already get their draft from auto_log_fault. Any other answer
    that gives the technician ordered steps for work they asked how to do
    (replace, clean, switch off, a fault symptom) gets one too, as maintenance
    or defect. Questions that only ask for a resource ("what tools", "show me
    a diagram"), clarifications and "no information" replies are not work and
    are never logged. A failure here never blocks the answer.
    """
    if result.get("is_fixed_fault") or result.get("clarification_required") or result.get("logbook_ser"):
        return
    try:
        # How-to questions are work; any other question is work only when it
        # reports a problem (a numbered list of AAG components is not work).
        reports_problem = primary == "reference" and work_answer.reports_problem(question)
        if primary != "procedure" and not reports_problem:
            return
        plan = work_answer.build_work_answer({**result, "question_text": result.get("question_text") or question})
        if plan["answer_type"] not in ("procedure", "troubleshooting") or not plan["steps"]:
            return
        steps = "\n".join(f"{step['number']}. {step['instruction']}" for step in plan["steps"])
        entry = logbook.auto_log_procedure(
            plan["title"], steps, plan["work_record"]["record_type"], username,
            question_text=question,
            suggested_spares=spare_parts.find_matching_part_records(result.get("response") or ""),
        )
        if entry:
            result["logbook_ser"] = entry["ser"]
            log.info("Assistant procedure logged as %s draft SER %s: %s", entry["record_type"], entry["ser"], plan["title"])
    except Exception:
        log.exception("Failed to log the Assistant procedure to the Logbook")


def answer_with_resources(question, username, memory_key, session):
    """The answer plus only the related resources the question asked for.

    A request fully answered by a library lookup (pictures, or a spare) is
    answered from that lookup without the language model; everything else
    goes through handle_question as before. Resource lookups never fail the
    answer: on any error the answer is returned without them.
    """
    intents, primary = assistant_intents.classify(question)
    # Read the previous turn before this one is remembered, so a follow-up
    # ("Show me the circuit diagram") is scoped to what was discussed.
    try:
        context = assistant_resources._context(memory_key)
        direct = assistant_resources.direct_answer(question, intents, primary, memory_key, session)
    except Exception:
        log.warning("Library answer unavailable; using the normal answer path.", exc_info=True)
        context, direct = [], None
    if direct:
        language = detect_language(question)
        result = {"animation_trigger": None, "language": language, **direct}
        conversation_memory.remember(memory_key, question, result["response"], language=language)
    else:
        result = handle_question(question, username, memory_key)
        _log_assistant_procedure(question, result, intents, primary, username)
    try:
        tools = work_answer.build_work_answer(result).get("tools") or []
        resources = assistant_resources.related_resources(
            question, intents, primary, memory_key, session, {**result, "work_answer": {"tools": tools}}, context=context)
    except Exception:
        log.warning("Related resources unavailable", exc_info=True)
        resources = {"order": [], "sections": {}}
    for key in ("_pictures", "_spares"):
        result.pop(key, None)
    result["related_resources"] = resources
    # Unity/Quest and older browsers read related_videos directly.
    result["related_videos"] = (resources.get("sections", {}).get("videos") or {}).get("items", [])
    return result


def answer_assistant_question(question, conversation_id, session, username=None, channel="text"):
    if not session or session.get("role") == "device":
        if session:
            username = session["username"]
        conversation_id = conversation_id or uuid.uuid4().hex
        result = answer_with_resources(question, username, "ephemeral:" + conversation_id, None)
        return result, conversation_id
    username = session["username"]
    if not conversation_id:
        conversation_id = conversations.create(username)["id"]
    try:
        message_id = conversations.begin_message(conversation_id, username, question, channel)
    except KeyError:
        raise HTTPException(status_code=404, detail="Conversation not found")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    try:
        result = answer_with_resources(question, username, "saved:" + conversation_id, session)
        guide_metadata = visual_guide_service.guide_summary(result.get("fault_id") if result.get("is_fixed_fault") else None)
        saved_result = {**result, **guide_metadata, "question_text": question,
                        "animation_details": _animation_details(result),
                        "work_answer": work_answer.build_work_answer({**result, **guide_metadata})}
    except Exception:
        try:
            conversations.finish_message(conversation_id, username, message_id)
        except KeyError:
            pass
        raise
    try:
        conversations.finish_message(conversation_id, username, message_id, saved_result)
    except KeyError:
        # A delete during generation must not recreate history or return a deleted chat.
        conversation_memory.clear("saved:" + conversation_id)
        raise HTTPException(status_code=404, detail="Conversation not found")
    return result, conversation_id


@app.get("/site-settings/announcement")
def site_announcement():
    """Public (no auth) -- the normal app shell polls this to show/hide the
    announcement banner superadmin controls (settings_store keys
    "announcement_enabled"/"announcement_text")."""
    return {
        "enabled": bool(settings_store.get("announcement_enabled")),
        "text": settings_store.get("announcement_text") or "",
    }


@app.get("/site-settings/branding")
def site_branding():
    """Public (no auth) -- lets the login/app shell render the
    superadmin-configured site name and logo without requiring a session."""
    return {
        "site_name": settings_store.get("site_name"),
        "logo_path": _versioned_logo_path(settings_store.get("logo_path")),
    }


def _versioned_logo_path(logo_path):
    """Adds ?v=<file modified time> to a /static/branding logo, so replacing
    the file (same name) shows the new logo at once instead of a cached one."""
    if not logo_path or not logo_path.startswith("/static/branding/") or "?" in logo_path:
        return logo_path
    file = storage.path('branding') / Path(logo_path).name
    try:
        return f"{logo_path}?v={int(file.stat().st_mtime)}"
    except OSError:
        return logo_path


@app.get("/site-settings/features")
def site_features():
    """Public (no auth) -- feature on/off switches the app shell checks
    before showing a given screen/nav item."""
    values = settings_store.get_all()
    return {k: v for k, v in values.items() if k.startswith("feature_")}


@app.post("/login", response_model=LoginResponse)
def login(req: LoginRequest, response: Response, request: Request):
    result = verify_login(req.username, req.password, expected_role=req.expected_role,
                          developer_local=runtime_security.developer_local_request(request))
    is_platform_name = (isinstance(req.username, str) and
                        req.username.casefold() == auth.platform_username().casefold())
    if not result.success:
        if is_platform_name:
            audit_log.append(req.username, "superadmin.login_failed")
        return LoginResponse(success=False, message=result.message)
    permissions = get_user_permissions(req.username)
    try:
        token, expires_at = sessions.create_session(req.username, result.role, permissions)
    except storage.StorageError as exc:
        if is_platform_name:
            audit_log.append(req.username, "superadmin.login_failed")
        return LoginResponse(success=False, message=str(exc))
    response.set_cookie(runtime_security.COOKIE, token, httponly=True, samesite="strict", max_age=max(1, int(expires_at - time.time())))
    if is_platform_name and result.role == "superadmin":
        audit_log.append(req.username, "superadmin.login", details={"method": result.auth_method or "provisioned_password"})
    return LoginResponse(
        success=True, message=result.message, role=result.role, token=token, expires_at=expires_at,
        permissions=permissions,
    )


@app.post("/logout", response_model=AdminActionResponse)
def logout(response: Response, session: dict = Depends(get_current_session)):
    response.delete_cookie(runtime_security.COOKIE)
    sessions.invalidate_session(session["_token"])
    return AdminActionResponse(success=True, message="Logged out")


@app.post("/admin/users/list", response_model=AdminUsersResponse)
def admin_list_users(session: dict = Depends(require_permission("users.manage"))):
    success, message, users = list_users(session["username"])
    return AdminUsersResponse(success=success, message=message, users=users)


@app.post("/admin/users/add", response_model=AdminActionResponse)
def admin_add_user(req: AdminAddUserRequest, session: dict = Depends(require_permission("users.manage"))):
    # A non-admin holding only the users.manage permission can create and
    # remove ordinary accounts, but must not be able to mint a new admin --
    # that would be a privilege-escalation path through a permission meant
    # to delegate routine account upkeep, not admin creation. Only the
    # The Platform Admin creates a Ship Super Admin (see _account_policy).
    _account_policy(session, new_role=req.role)
    success, message = add_user(
        session["username"], req.username, req.password, req.full_name, req.role, req.permissions
    )
    if success:
        audit_log.append(session["username"], "users.add", req.username, {
            "full_name": req.full_name.strip(),
            "role": req.role,
            "permissions": [] if auth.is_admin_role(req.role) else sorted(set(req.permissions or [])),
        })
    return AdminActionResponse(success=success, message=message)


@app.post("/admin/users/delete", response_model=AdminActionResponse)
def admin_delete_user(req: AdminUserActionRequest, session: dict = Depends(require_permission("users.manage"))):
    target = next((u for u in list_users(session["username"])[2] if u["username"] == req.target_username), None)
    if target:
        _account_policy(session, target_role=target.get("role"))
    if _is_last_admin(session["username"], req.target_username):
        return AdminActionResponse(success=False, message="The last administrator cannot be removed")
    success, message = delete_user(session["username"], req.target_username)
    if success:
        sessions.invalidate_all_for_user(req.target_username)
        audit_log.append(session["username"], "users.delete", req.target_username)
    return AdminActionResponse(success=success, message=message)


def _is_last_admin(actor, target_username):
    """True when target_username is the only administrator account left.
    NAVIKA always keeps one administrator (the hidden superadmin is not a
    stored account), so removing or demoting that last one is refused.
    A Ship Super Admin counts as an administrator."""
    admins = [u["username"] for u in list_users(actor)[2] if auth.is_admin_role(u.get("role"))]
    return admins == [target_username]


@app.post("/admin/users/permissions", response_model=AdminActionResponse)
def admin_set_permissions(req: AdminSetPermissionsRequest, session: dict = Depends(require_permission("users.manage"))):
    success, message = set_user_permissions(session["username"], req.target_username, req.permissions)
    if success:
        # Bake the change in immediately rather than waiting for the token
        # to expire -- a session created before this call would otherwise
        # keep acting on its old, now-stale permission list.
        sessions.invalidate_all_for_user(req.target_username)
        audit_log.append(session["username"], "users.permissions_update", req.target_username, {
            "permissions": sorted(set(req.permissions or [])),
        })
    return AdminActionResponse(success=success, message=message)


@app.post("/admin/users/update", response_model=AdminActionResponse)
def admin_update_user(req: AdminUserUpdateRequest, session: dict = Depends(require_permission("users.manage"))):
    """Edit a team member from the Admin page: name, access level,
    permissions and (optionally) a new password. For an Admin, other
    administrator accounts are protected and are not edited here; a Ship
    Super Admin may edit its ship's Admins. As when adding an account, only
    an administrator can grant the administrator role, and only the Platform
    Super Admin can grant or change Ship Super Admin (see _account_policy)."""
    users = {u["username"]: u for u in list_users(session["username"])[2]}
    target = users.get(req.target_username)
    if not target:
        return AdminActionResponse(success=False, message="User not found")
    _account_policy(session, target_role=target.get("role"), new_role=req.role)
    if target.get("role") == "admin" and session.get("role") not in ("ship_superadmin", "superadmin"):
        raise HTTPException(status_code=403, detail="Administrator accounts are protected")
    if req.role == "admin" and session.get("role") not in ("admin", "ship_superadmin", "superadmin"):
        raise HTTPException(status_code=403, detail="Only an admin can create another admin account")
    if req.password and len(req.password) < 8:
        return AdminActionResponse(success=False, message="Password must be at least 8 characters")
    success, message = update_user_account(
        session["username"], req.target_username, req.full_name, req.role,
        req.permissions, req.password or None,
    )
    if success:
        sessions.invalidate_all_for_user(req.target_username)
        audit_log.append(session["username"], "users.update", req.target_username, {
            "role": req.role,
            "permissions": [] if auth.is_admin_role(req.role) else sorted(set(req.permissions or [])),
            "password_reset": bool(req.password),
        })
    return AdminActionResponse(success=success, message=message)


@app.post("/superadmin/users/update", response_model=AdminActionResponse)
def superadmin_update_user(req: SuperadminUserUpdateRequest, session: dict = Depends(require_superadmin)):
    if req.password and len(req.password) < 8:
        return AdminActionResponse(success=False, message="Password must be at least 8 characters")
    _account_policy(session, new_role=req.role)
    if not auth.is_admin_role(req.role) and _is_last_admin(session["username"], req.target_username):
        return AdminActionResponse(success=False, message="The last administrator must stay an administrator")
    success, message = update_user_account(
        session["username"], req.target_username, req.full_name, req.role,
        req.permissions, req.password,
    )
    if success:
        sessions.invalidate_all_for_user(req.target_username)
        audit_log.append(session["username"], "superadmin.user_update", req.target_username, {
            "role": req.role,
            "password_reset": bool(req.password),
        })
    return AdminActionResponse(success=success, message=message)


# ==================== SUPERADMIN SETTINGS ====================
# Control-room settings and governance APIs. Platform and Ship Super Admins
# can use these controls; installation registration/reset/rollback stay on the
# separately gated /platform router.

class SuperadminSettingsUpdateRequest(BaseModel):
    updates: dict = Field(default_factory=dict)


@app.get("/superadmin/settings/schema")
def superadmin_settings_schema(session: dict = Depends(require_superadmin_console)):
    return {"success": True, "schema": settings_store.schema()}


@app.get("/superadmin/settings/values")
def superadmin_settings_values(session: dict = Depends(require_superadmin_console)):
    return {"success": True, "values": settings_store.get_all()}


@app.post("/superadmin/settings/values")
def superadmin_settings_update(req: SuperadminSettingsUpdateRequest, session: dict = Depends(require_superadmin_console)):
    try:
        changed, restart_required = settings_store.set_values(req.updates)
    except ValueError as exc:
        return {"success": False, "message": str(exc)}
    if changed:
        audit_log.append(session["username"], "settings.update", None, {"changed": changed})
    return {
        "success": True,
        "message": f"Updated {len(changed)} setting(s)" if changed else "No changes",
        "changed": changed,
        "restart_required": restart_required,
    }


@app.get("/superadmin/audit-log")
def superadmin_audit_log(session: dict = Depends(require_superadmin_console)):
    return {"success": True, "entries": audit_log.read()}


class SuperadminFaultUpsertRequest(BaseModel):
    fault: dict


@app.get("/superadmin/faults")
def superadmin_faults_list(session: dict = Depends(require_superadmin_console)):
    return {"success": True, "faults": fault_data_store.load()}


@app.get("/superadmin/faults/{fault_id}")
def superadmin_faults_get(fault_id: str, session: dict = Depends(require_superadmin_console)):
    fault = fault_data_store.get(fault_id)
    if not fault:
        raise HTTPException(status_code=404, detail="Fault not found")
    return {"success": True, "fault": fault}


@app.post("/superadmin/faults")
def superadmin_faults_upsert(req: SuperadminFaultUpsertRequest, session: dict = Depends(require_superadmin_console)):
    """Creates a new fault or replaces an existing one (matched by
    fault_id). Reloads the in-process fault router immediately afterward
    so the edit is queryable in the same session -- no restart needed."""
    try:
        fault_data_store.upsert(req.fault)
    except ValueError as exc:
        return {"success": False, "message": str(exc)}
    fault_router.reload()
    audit_log.append(session["username"], "fault.upsert", req.fault.get("fault_id"))
    return {"success": True, "message": f"Saved {req.fault.get('fault_id')}"}


@app.delete("/superadmin/faults/{fault_id}")
def superadmin_faults_delete(fault_id: str, session: dict = Depends(require_superadmin_console)):
    removed = fault_data_store.delete(fault_id)
    if removed:
        fault_router.reload()
        audit_log.append(session["username"], "fault.delete", fault_id)
    return {"success": removed, "message": "Deleted" if removed else "Fault not found"}


@app.post("/superadmin/faults/reingest")
def superadmin_faults_reingest(session: dict = Depends(require_superadmin_console)):
    """Re-runs the Excel -> fault_data.json + vector DB ingestion pipeline
    (ingest_excel_faults.py) as a one-off subprocess, then reloads the
    in-process fault router. This is a single, purpose-built action behind
    one button -- not a general script runner."""
    script_path = PROJECT_ROOT / "backend" / "ingest_excel_faults.py"
    try:
        result = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(PROJECT_ROOT / "backend"),
            capture_output=True, text=True, timeout=900,
        )
    except subprocess.TimeoutExpired:
        return {"success": False, "message": "Re-ingestion timed out after 15 minutes"}
    output = ((result.stdout or "") + (result.stderr or ""))[-4000:]
    if result.returncode != 0:
        return {"success": False, "message": "Re-ingestion failed", "output": output}
    fault_router.reload()
    audit_log.append(session["username"], "faults.reingest")
    return {"success": True, "message": "Re-ingested from Consolidated_Faults.xlsx", "output": output}


class SuperadminReferenceWriteRequest(BaseModel):
    content: dict


@app.get("/superadmin/reference/{key}")
def superadmin_reference_get(key: str, session: dict = Depends(require_ship_content)):
    if key not in reference_content_store.CONTENT_PATHS:
        raise HTTPException(status_code=404, detail="Unknown reference content key")
    return {"success": True, "content": reference_content_store.read(key)}


@app.put("/superadmin/reference/{key}")
def superadmin_reference_put(key: str, req: SuperadminReferenceWriteRequest, session: dict = Depends(require_ship_content)):
    try:
        reference_content_store.write(key, req.content)
    except ValueError as exc:
        return {"success": False, "message": str(exc)}
    audit_log.append(session["username"], "reference.update", key)
    return {"success": True, "message": f"Saved {key}"}


class SuperadminMaintenanceWriteRequest(BaseModel):
    maintenance_tasks: dict


@app.get("/superadmin/maintenance/{code}")
def superadmin_maintenance_get(code: str, session: dict = Depends(require_ship_content)):
    try:
        tasks = reference_content_store.read_subsystem_maintenance(code)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"success": True, "code": code.upper(), "maintenance_tasks": tasks}


@app.put("/superadmin/maintenance/{code}")
def superadmin_maintenance_put(code: str, req: SuperadminMaintenanceWriteRequest, session: dict = Depends(require_ship_content)):
    try:
        reference_content_store.write_subsystem_maintenance(code, req.maintenance_tasks)
    except ValueError as exc:
        return {"success": False, "message": str(exc)}
    audit_log.append(session["username"], "maintenance.update", code.upper())
    return {"success": True, "message": f"Saved maintenance tasks for {code.upper()}"}


@app.post("/logbook/list", response_model=LogbookListResponse)
def logbook_list(req: LogbookListRequest):
    record_type = req.record_type if req.record_type in {"maintenance", "defect"} else None
    logbook.enrich_ai_drafts(fault_router.faults, spare_parts.find_matching_part_records)
    entries = logbook.list_entries(record_type)
    summary = logbook.get_summary(req.month, req.year, record_type)
    return LogbookListResponse(success=True, entries=entries, summary=summary)


@app.post("/logbook/add", response_model=LogbookActionResponse)
def logbook_add(req: LogbookAddRequest, session: dict = Depends(require_permission("logbook.write"))):
    fields = req.model_dump()
    success, message, _entry = logbook.add_entry(session["username"], fields)
    warnings = _sync_spares_stock(session["username"]) if success else []
    if success:
        audit_log.append(session["username"], "logbook.write")
    return LogbookActionResponse(success=success, message=message, stock_warnings=warnings)


@app.post("/logbook/update", response_model=LogbookActionResponse)
def logbook_update(req: LogbookUpdateRequest, session: dict = Depends(require_permission("logbook.write"))):
    # Old clients do not know about structured parts/work fields.  Excluding
    # unset values keeps their updates from clearing newer technician data.
    fields = req.model_dump(exclude={"ser"}, exclude_unset=True)
    success, message = logbook.update_entry(session["username"], req.ser, fields)
    warnings = _sync_spares_stock(session["username"]) if success else []
    if success:
        audit_log.append(session["username"], "logbook.write")
    return LogbookActionResponse(success=success, message=message, stock_warnings=warnings)


@app.post("/logbook/delete", response_model=LogbookActionResponse)
def logbook_delete(req: LogbookDeleteRequest, session: dict = Depends(require_permission("logbook.write"))):
    success, message = logbook.delete_entry(session["username"], req.ser)
    if success:
        audit_log.append(session["username"], "logbook.delete", req.ser)
    warnings = _sync_spares_stock(session["username"]) if success else []
    return LogbookActionResponse(success=success, message=message, stock_warnings=warnings)


def _parse_logbook_import_rows(file_bytes, suffix):
    """Reads an uploaded .xlsx/.csv into a list of row dicts keyed by
    column header, matching ENTRY_FIELDS/STRUCTURED_TEXT_FIELDS names
    where the sheet's headers line up with them (extra/unmatched columns
    are harmless -- logbook.import_historical_defects only reads the
    fields it recognizes and ignores the rest)."""
    import pandas as pd
    buffer = io.BytesIO(file_bytes)
    if suffix == ".csv":
        df = pd.read_csv(buffer, dtype=str)
    else:
        df = pd.read_excel(buffer, dtype=str)
    df = df.where(df.notna(), "")
    return df.to_dict(orient="records")


@app.get("/logbook/import/template")
def logbook_import_template(session: dict = Depends(require_admin_role)):
    template_path = MEDIA_DIR / "templates" / "NAVIKA_Historical_Defects_Import_Template.xlsx"
    if not template_path.is_file():
        raise HTTPException(status_code=404, detail="Historical import template is not available")
    return FileResponse(
        str(template_path),
        filename="NAVIKA_Historical_Defects_Import_Template.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@app.post("/logbook/import", response_model=AdminActionResponse)
async def logbook_import(
    import_file: UploadFile = File(...),
    session: dict = Depends(require_admin_role),
):
    """Bulk-import real past defect records (e.g. collected during a TASL/
    fleet site visit) from an uploaded spreadsheet. Each row becomes one
    logbook entry tagged source="historical_import" -- see
    logbook.import_historical_defects for the exact field mapping and
    per-row validation."""
    suffix = Path(import_file.filename or "").suffix.lower()
    if suffix not in (".xlsx", ".csv"):
        raise HTTPException(status_code=400, detail="Only .xlsx or .csv files are supported")
    file_bytes = await import_file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file received")
    try:
        rows = _parse_logbook_import_rows(file_bytes, suffix)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not read the file: {exc}") from exc
    success, message, _result = logbook.import_historical_defects(rows)
    audit_log.append(session["username"], "logbook.historical_import", details={"added": len(_result["added"]), "skipped": len(_result["skipped"])})
    return AdminActionResponse(success=success, message=message)


@app.post("/logbook/acknowledge", response_model=LogbookActionResponse)
async def logbook_acknowledge(
    ser: str = Form(...),
    resolved: bool = Form(...),
    video_url: Optional[str] = Form(None),
    video_file: Optional[UploadFile] = File(None),
    cause: Optional[str] = Form(None),
    undertaken_by: Optional[str] = Form(None),
    dart_no: Optional[str] = Form(None),
    spares_used: Optional[str] = Form(None),
    session: dict = Depends(get_current_session),
):
    """The single call Unity makes after the technician finishes a
    procedure. Requires a browser session or paired device credential.
    Accepts a hosted video URL or a bounded uploaded video in multipart form."""
    if not re.fullmatch(r"[0-9]{1,20}", ser) or not any(e.get("ser") == ser for e in logbook.list_entries()):
        raise HTTPException(status_code=404, detail="Log entry not found")
    if video_url and not valid_video_url(video_url):
        raise HTTPException(status_code=422, detail="Unsupported video URL")
    resolved_video_url = video_url
    stored_path = None
    try:
        if video_file is not None:
            suffix = Path(video_file.filename or "").suffix.lower()
            if suffix not in reference_videos.VIDEO_EXTENSIONS:
                raise HTTPException(status_code=422, detail="Unsupported video type")
            videos_dir = storage.path('logbook_media')
            videos_dir.mkdir(parents=True, exist_ok=True)
            stored_path = contained_file(videos_dir, uuid.uuid4().hex + suffix)
            total = 0
            with stored_path.open("xb") as out:
                while chunk := await video_file.read(1024 * 1024):
                    total += len(chunk)
                    if total > int(os.environ.get("NAVIKA_MAX_UPLOAD_BYTES", str(512 * 1024 * 1024))):
                        raise HTTPException(status_code=413, detail="Video exceeds configured limit")
                    out.write(chunk)
            if not total:
                raise HTTPException(status_code=400, detail="Empty video received")
            resolved_video_url = "/static/logbook_videos/" + stored_path.name
        success, message = logbook.acknowledge_resolution(
            ser, resolved, resolved_video_url, cause, undertaken_by, dart_no, spares_used
        )
        if not success and stored_path:
            stored_path.unlink(missing_ok=True)
    except Exception:
        if stored_path:
            stored_path.unlink(missing_ok=True)
        raise
    audit_log.append(session["username"], "logbook.acknowledge", ser, {"success": success})
    return LogbookActionResponse(success=success, message=message)


@app.get("/documents")
def documents_list():
    uploaded = documents.list_documents()
    faults_path = storage.path('fault_excel')
    return {
        "success": True,
        "files": [
            {"name": "Consolidated Faults Reference (Excel)", "url": "/static/Consolidated_Faults.xlsx",
             "type": "xlsx", "fixed": True,
             "size_bytes": faults_path.stat().st_size if faults_path.is_file() else None,
             "_provenance": {"source": "default"}, "provenance": {"source": "default"}},
        ] + uploaded,
        # The upload dialog shows (and checks) the types the server accepts.
        "allowed_extensions": documents.allowed_extensions(),
    }


@app.get("/reference/gallery/categories")
def reference_gallery_categories():
    return {"success": True, "categories": reference_gallery.list_categories()}


@app.get("/reference/gallery/images")
def reference_gallery_images(category: Optional[str] = None, search: Optional[str] = None):
    return {"success": True, "images": reference_gallery.list_images(category, search)}


@app.post("/reference/gallery/images/upload")
async def reference_gallery_images_upload(
    files: list[UploadFile] = File(...),
    names: str = Form("[]"),
    category: str = Form(""),
    new_category: str = Form(""),
    session: dict = Depends(require_admin_role),
):
    """Add up to 20 named pictures to a manual or topic, or to a new one (Administrators)."""
    try:
        picture_names = json.loads(names)
        if not isinstance(picture_names, list):
            raise ValueError
    except ValueError:
        raise HTTPException(status_code=422, detail="Picture names are missing")
    if len(files) > reference_gallery.MAX_PICTURES_PER_UPLOAD:
        raise HTTPException(status_code=422, detail=f"Add up to {reference_gallery.MAX_PICTURES_PER_UPLOAD} pictures at a time")
    pictures = []
    for index, upload in enumerate(files):
        given = picture_names[index] if index < len(picture_names) and isinstance(picture_names[index], str) else ""
        name = " ".join(given.split()) or Path(upload.filename or "").stem.replace("_", " ")
        pictures.append((name, await upload.read(reference_gallery.MAX_PICTURE_BYTES + 1)))
    try:
        result = reference_gallery.add_pictures(category.strip(), new_category, pictures)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    audit_log.append(session["username"], "reference_pictures.upload", f"{result['category']} ({result['count']})")
    noun = "picture" if result["count"] == 1 else "pictures"
    return {"success": True, "message": f"{result['count']} {noun} added to {result['label']}", **result}


@app.get("/reference/gallery/videos")
def reference_gallery_videos(search: Optional[str] = None, tags: Optional[str] = None,
                             session: Optional[dict] = Depends(optional_assistant_session)):
    return {"success": True, "videos": reference_videos.list_videos(search, (tags or "").split(",") if tags else [], session)}


@app.post("/reference/gallery/videos/upload", response_model=AdminActionResponse)
async def reference_gallery_video_upload(
    display_name: str = Form(...),
    video_file: UploadFile = File(...),
    description: str = Form(""),
    tags: str = Form("[]"),
    folder: str = Form(""),
    session: dict = Depends(require_admin_role),
):
    """Save an administrator-provided video in the reference video folder.

    folder names the library folder it is shown in (created if new)."""
    try:
        display_name, description, tag_names = reference_videos.validate_metadata(display_name, description, json.loads(tags))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    suffix = Path(video_file.filename or "").suffix.lower()
    if suffix not in reference_videos.VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported video type")
    if not reference_videos.safe_file_stem(display_name):
        raise HTTPException(status_code=400, detail="Enter a valid video name")

    try:
        video = await run_in_threadpool(reference_videos.add_video, display_name, description, tag_names, suffix,
                                       lambda target: copy_upload(video_file.file, target), session, folder)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    audit_log.append(session["username"], "reference_video.upload", video["url"])
    return AdminActionResponse(success=True, message=f"Video '{video['name']}' uploaded")


@app.get("/reference/safety")
def reference_safety():
    return {"success": True, "data": reference_gallery.get_safety_precautions()}


@app.get("/reference/tools")
def reference_tools():
    return {"success": True, "data": reference_gallery.get_tools_reference()}


@app.get("/reference/specs")
def reference_specs():
    return {"success": True, "data": reference_gallery.get_system_specifications()}


@app.get("/reference/spares")
def reference_spares():
    return {"success": True, "items": spare_parts.list_spares()}


class SpareQuantityUpdateRequest(BaseModel):
    location: str
    quantity: int = Field(ge=0)


@app.put("/reference/spares/{part_id}/quantity")
def reference_spare_quantity_update(
    part_id: str,
    req: SpareQuantityUpdateRequest,
    session: dict = Depends(require_admin_role),
):
    """The required quantity is a ship value: it is stored as a ship override
    of the catalogue item. The Platform catalogue is changed only by the
    Platform Admin's reference editor."""
    try:
        quantity = ship_overrides.set_spare_quantity(
            spare_parts.company_catalog(), part_id, req.location, req.quantity, session["username"]
        )
    except storage.StorageError as exc:
        raise HTTPException(status_code=409, detail=__import__("lifecycle_errors").operator_message(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    spare_parts.reload()
    audit_log.append(
        session["username"], "spare.quantity.update", part_id,
        {"location": req.location, "quantity": quantity},
    )
    return {"success": True, "quantity": quantity}


@app.get("/reference/spares/analytics")
def reference_spares_analytics():
    # Open, no auth -- read-only aggregate data, matching every other
    # /reference/* GET endpoint's trust level.
    return spare_parts.get_consumption_analytics(logbook.list_entries)


# ---- Spares stock on hand (see spares_stock.py). Any signed-in user can
# read stock and history; only administrators can change it.

def _sync_spares_stock(username=""):
    """Apply Logbook changes to stock; returns warnings, never raises."""
    try:
        return spares_stock.sync_logbook(logbook.list_entries(None), spare_parts.list_spares(), username)
    except spares_stock.StockRecoveryRequired:
        log.error("Spares stock requires recovery; synchronisation blocked")
        return ["Stock requires recovery; no stock changes were applied."]
    except Exception:
        log.exception("Spares stock could not be synchronised with the Logbook")
        return []


class SpareStockAdjustRequest(BaseModel):
    mode: str
    quantity: int
    reason: str
    note: str = ""


@app.get("/spares/stock")
def spares_stock_list(limit: int = 50, session: dict = Depends(get_current_session)):
    # Catches Logbook changes made by other paths (Unity, Maintenance replay).
    _sync_spares_stock()
    snapshot = spares_stock.snapshot(spare_parts.list_spares(), logbook.list_entries(None), max(0, min(limit, 500)))
    return {
        "success": True,
        **snapshot,
        "reasons": spares_stock.REASONS,
        "can_adjust": session.get("role") in ("admin", "ship_superadmin", "superadmin"),
    }


@app.get("/spares/stock/{part_id}/history")
def spares_stock_history(part_id: str, session: dict = Depends(get_current_session)):
    return {"success": True, "movements": spares_stock.history(part_id)}


@app.post("/spares/stock/{part_id}/adjust")
def spares_stock_adjust(part_id: str, req: SpareStockAdjustRequest, session: dict = Depends(require_admin_role)):
    parts = spare_parts.list_spares()
    part = next((row for row in parts if str(row.get("id")) == part_id), None)
    if not part:
        raise HTTPException(status_code=404, detail="Part not found in the approved catalogue")
    try:
        stock, movement = spares_stock.adjust(
            part, req.mode, req.quantity, req.reason, req.note, session["username"],
            entries=logbook.list_entries(None), parts=parts,
        )
    except spares_stock.StockRecoveryRequired:
        raise
    except spares_stock.StockError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    audit_log.append(session["username"], "spare.stock.adjust", part_id, {
        "mode": req.mode, "quantity": req.quantity, "reason": movement["reason"], "stock_after": stock,
    })
    return {"success": True, "stock": stock, "movement": movement}


@app.get("/defect-history")
def defect_history(search: str = "", status: str = "all"):
    return {"success": True, **logbook.get_defect_history(search, status)}


@app.get("/reference/subsystems")
def reference_subsystems_list():
    return {"success": True, "subsystems": subsystem_walkthrough.list_subsystems()}


@app.get("/reference/subsystems/{code}")
def reference_subsystem_detail(code: str):
    data = subsystem_walkthrough.get_subsystem(code)
    if not data:
        raise HTTPException(status_code=404, detail="Subsystem not found")
    return {"success": True, "data": data}


_LOGIN_GALLERY_RE = re.compile(r"^navy_ship_(\d+)\.(jpg|jpeg|png|webp)$", re.IGNORECASE)


@app.get("/reference/login-gallery")
def reference_login_gallery():
    """Extra photos for the login screen's rotating showcase.

    Drop a file named navy_ship_<n>.(jpg|jpeg|png|webp) into web/assets/ to
    add one, or delete it to remove it -- the login screen picks up the
    change on next load, no code change needed either way.
    """
    assets_dir = WEB_DIR / "assets"
    numbered = []
    for entry in (assets_dir.iterdir() if assets_dir.is_dir() else []):
        match = _LOGIN_GALLERY_RE.match(entry.name)
        if match:
            numbered.append((int(match.group(1)), entry.name))
    numbered.sort(key=lambda item: item[0])
    return {"success": True, "images": [name for _, name in numbered]}


def _reconcile_maintenance_logbook(schedule, task_key=None):
    """Backfill completed Maintenance Center work into the technician Logbook.

    Older completion events existed only in the recurring schedule.  Replaying
    its completion history is safe because ``ensure_maintenance_completion``
    keys each Logbook row by task and completed date.
    """
    for task in schedule.get("tasks", []) if isinstance(schedule, dict) else []:
        if task_key and task.get("key") != task_key:
            continue
        history = task.get("completion_history")
        if not isinstance(history, list):
            history = []
        for completion in history:
            if not isinstance(completion, dict):
                continue
            logbook.ensure_maintenance_completion(
                task,
                completed_date=completion.get("completed_date"),
                completed_by=completion.get("completed_by"),
            )


@app.get("/maintenance/schedule")
def maintenance_schedule_status():
    schedule = maintenance_schedule.get_schedule()
    _reconcile_maintenance_logbook(schedule)
    return {"success": True, **schedule}


@app.post("/maintenance/initialize")
def maintenance_schedule_initialize(req: MaintenanceInitializeRequest, session: dict = Depends(get_current_session)):
    success, message = maintenance_schedule.initialize(
        session["username"], req.baseline_date, req.task_dates
    )
    return {"success": success, "message": message, **maintenance_schedule.get_schedule()}


@app.post("/maintenance/complete")
def maintenance_schedule_complete(req: MaintenanceCompleteRequest, session: dict = Depends(get_current_session)):
    success, message = maintenance_schedule.mark_completed(
        session["username"], req.task_key, req.completed_date
    )
    schedule = maintenance_schedule.get_schedule()
    if success:
        completed_task = next((task for task in schedule.get("tasks", []) if task.get("key") == req.task_key), None)
        if completed_task:
            logbook.ensure_maintenance_completion(
                completed_task,
                completed_date=req.completed_date or completed_task.get("last_completed"),
                completed_by=session["username"],
                completion_details=req.completion_details,
            )
        _reconcile_maintenance_logbook(schedule, task_key=req.task_key)
    warnings = _sync_spares_stock(session["username"]) if success else []
    return {"success": success, "message": message, "stock_warnings": warnings, **schedule}


@app.post("/maintenance/skip")
def maintenance_schedule_skip(req: MaintenanceSkipRequest, session: dict = Depends(get_current_session)):
    success, message = maintenance_schedule.skip_reminders(
        session["username"], req.task_keys
    )
    return {"success": success, "message": message, **maintenance_schedule.get_schedule()}


@app.post("/visual/session")
def visual_session(req: VisualSessionRequest = Depends(runtime_security.device_request(VisualSessionRequest)), principal: dict = Depends(get_current_session)):
    if principal.get("role") == "device" and req.device_id != principal["device_id"]:
        raise HTTPException(status_code=403, detail="Device identity mismatch")
    log.info(
        "Visual session HTTP request: device_id=%s app_version=%s transport=%s",
        req.device_id,
        req.app_version,
        req.transport,
    )
    session = visual_transport.open_session(req.device_id, req.app_version, req.transport)
    if session is None:
        log.warning(
            "Visual session HTTP request rejected: device_id=%s transport=%s",
            req.device_id,
            req.transport,
        )
        raise HTTPException(
            status_code=400,
            detail="A device_id and USB transport ('native-adb-reverse') are required",
        )
    rebound_guides = visual_guide_service.rebind_device_session(
        session["device_id"], session["session_id"]
    )
    log.info(
        "Visual session HTTP response ready: device_id=%s session_id=%s rebound_visual_guides=%s",
        session["device_id"],
        session["session_id"],
        rebound_guides,
    )
    return {
        "success": True,
        "session_id": session["session_id"],
        "cursor": "0",
        "rebound_visual_guides": rebound_guides,
    }


def _visual_guide_http_error(status, message):
    status_codes = {
        "guide_unavailable": 404,
        "not_found": 404,
        "wrong_device": 403,
        "invalid_request": 400,
        "invalid_device": 409,
        "stale_step": 409,
        "conflict": 409,
    }
    http_status = status_codes.get(status, 400)
    log.warning(
        "Visual Guide HTTP request failed: service_status=%s http_status=%d detail=%s",
        status,
        http_status,
        message,
    )
    raise HTTPException(status_code=http_status, detail=message)


@app.get("/visual-guides/faults/{fault_id}")
def visual_guide_for_fault(fault_id: str):
    log.info("Visual Guide definition HTTP request: fault_id=%s", fault_id)
    guide = visual_guide_service.get_guide(fault_id)
    if not guide:
        log.warning("Visual Guide definition not found: fault_id=%s", fault_id)
        raise HTTPException(
            status_code=404,
            detail="No Visual Guide is configured for this fixed fault",
        )
    log.info(
        "Visual Guide definition HTTP response ready: fault_id=%s guide_id=%s total_steps=%d",
        fault_id,
        guide["guide_id"],
        guide["total_steps"],
    )
    return {"success": True, "guide": guide}


@app.post("/visual-guides/resolve")
def resolve_visual_guide(req: VisualGuideResolveRequest):
    """Return a guide only when fault routing identifies one exact approved fault.

    This keeps Visual Guide available to grounded LLM responses without ever
    building a Quest procedure from generated prose.
    """
    question = req.question.strip()
    match = fault_router.match(question)
    if not match or match.get("clarification_required"):
        return {"success": True, "available": False}
    guide = visual_guide_service.get_guide(match.get("fault_id"))
    if not guide:
        return {"success": True, "available": False}
    return {
        "success": True,
        "available": True,
        "fault_id": guide["fault_id"],
        "guide_id": guide["guide_id"],
        "title": guide["title"],
        "step_count": guide["total_steps"],
    }


@app.post("/visual-guides/sessions")
def visual_guide_start(req: VisualGuideStartRequest = Depends(runtime_security.device_request(VisualGuideStartRequest))):
    log.info(
        "Visual Guide start HTTP request: fault_id=%s device_id=%s visual_session_id=%s language=%s",
        req.fault_id,
        req.device_id,
        req.visual_session_id,
        req.language,
    )
    active = next(
        (
            item for item in visual_transport.list_active_sessions()
            if item["session_id"] == req.visual_session_id
            and item["device_id"] == req.device_id
        ),
        None,
    )
    if not active:
        log.warning(
            "Visual Guide start HTTP request rejected: device_id=%s visual_session_id=%s reason=inactive_session",
            req.device_id,
            req.visual_session_id,
        )
        raise HTTPException(status_code=409, detail="Selected Quest session is not active")
    status, message, session = visual_guide_service.start_session(
        req.fault_id,
        req.original_question,
        req.username,
        req.device_id,
        req.visual_session_id,
        req.language,
    )
    if status != "ok":
        _visual_guide_http_error(status, message)
    log.info(
        "Visual Guide start HTTP response ready: session_id=%s fault_id=%s current_step=%s",
        session["visual_guide_session_id"],
        session["fault_id"],
        session["current_step"],
    )
    return {"success": True, "message": message, "session": session}


@app.post("/visual-guides/resync")
def visual_guide_resync(req: VisualGuideResyncRequest = Depends(runtime_security.device_request(VisualGuideResyncRequest))):
    """Re-send the current step of the device's unfinished guide.

    Used by the Quest after a 409 conflict or when the Assistant scene is
    re-entered mid-guide. It reuses the reconnect rebind: stale guide events
    are discarded and the authoritative step (or pending query answer) is
    queued again with recovered=true. It never advances or changes a guide.
    """
    active = next(
        (
            item for item in visual_transport.list_active_sessions()
            if item["session_id"] == req.visual_session_id
            and item["device_id"] == req.device_id
        ),
        None,
    )
    if not active:
        raise HTTPException(status_code=409, detail="Selected Quest session is not active")
    resent = visual_guide_service.rebind_device_session(req.device_id, req.visual_session_id)
    log.info(
        "Visual Guide resync: device_id=%s visual_session_id=%s resent=%s",
        req.device_id,
        req.visual_session_id,
        resent,
    )
    return {"success": True, "resent_visual_guides": resent}


@app.post("/visual-guides/sessions/assistant")
def visual_guide_assistant_start(req: VisualGuideAssistantStartRequest = Depends(runtime_security.device_request(VisualGuideAssistantStartRequest))):
    """Send selected Assistant instructions to one active Oculus session.

    The headset receives the same ordered instructions shown in NAVIKA.  The
    event is explicitly instruction-only so an LLM answer never causes an
    unapproved 3D/digital-twin action.
    """
    active = next(
        (
            item for item in visual_transport.list_active_sessions()
            if item["session_id"] == req.visual_session_id
            and item["device_id"] == req.device_id
        ),
        None,
    )
    if not active:
        raise HTTPException(status_code=409, detail="Selected Quest session is not active")
    status, message, session = visual_guide_service.start_ad_hoc_session(
        req.title,
        [step.model_dump() for step in req.steps],
        req.original_question,
        req.username,
        req.device_id,
        req.visual_session_id,
        req.language,
    )
    if status != "ok":
        _visual_guide_http_error(status, message)
    return {"success": True, "message": message, "session": session}


@app.get("/visual-guides/sessions/{visual_guide_session_id}")
def visual_guide_status(visual_guide_session_id: str):
    session = visual_guide_service.get_session(visual_guide_session_id)
    if not session:
        log.warning("Visual Guide status not found: session_id=%s", visual_guide_session_id)
        raise HTTPException(status_code=404, detail="Visual Guide session not found")
    log.info(
        "Visual Guide status: session_id=%s status=%s current_step=%s total_steps=%s",
        visual_guide_session_id,
        session.get("status"),
        session.get("current_step"),
        session.get("total_steps"),
    )
    return {"success": True, "session": session}


@app.post("/visual-guides/sessions/{visual_guide_session_id}/next")
def visual_guide_next(visual_guide_session_id: str, req: VisualGuideNextRequest = Depends(runtime_security.device_request(VisualGuideNextRequest))):
    status, message, session = visual_guide_service.advance(
        visual_guide_session_id,
        req.device_id,
        req.expected_step,
        req.request_id,
    )
    if status != "ok":
        _visual_guide_http_error(status, message)
    log.info(
        "Visual Guide next HTTP response ready: session_id=%s status=%s current_step=%s request_id=%s",
        visual_guide_session_id,
        session.get("status"),
        session.get("current_step"),
        req.request_id,
    )
    return {"success": True, "message": message, "session": session}


def _guide_query_response(session, answer):
    pending = session.get("pending_query") or {}
    return {
        "success": True,
        "visual_guide_session_id": session["visual_guide_session_id"],
        "query_id": pending.get("query_id"),
        "guide_step": pending.get("step_number"),
        "resume_step": pending.get("resume_step"),
        **answer,
    }


def _run_visual_guide_query(
    visual_guide_session_id,
    device_id,
    expected_step,
    request_id,
    question,
    defer_audio,
):
    log.info(
        "Visual Guide query processing started: session_id=%s device_id=%s expected_step=%s request_id=%s defer_audio=%s",
        visual_guide_session_id,
        device_id,
        expected_step,
        request_id,
        defer_audio,
    )
    status, message, session, duplicate = visual_guide_service.begin_query(
        visual_guide_session_id,
        device_id,
        expected_step,
        request_id,
        question,
    )
    if status != "ok":
        _visual_guide_http_error(status, message)
    pending = session.get("pending_query") or {}
    if duplicate and pending.get("answer"):
        log.info(
            "Visual Guide duplicate query returning recorded answer: session_id=%s query_id=%s request_id=%s",
            visual_guide_session_id,
            pending.get("query_id"),
            request_id,
        )
        return _guide_query_response(session, pending["answer"])

    query_id = pending.get("query_id")
    try:
        # visual_guide_session_id is already a fresh, per-fault-procedure id
        # (visual_guide_service.start_session mints a new one for every guide
        # walkthrough) sent on every in-guide query, so it doubles as an
        # already-correct conversation-memory key with no Unity-side change
        # needed: "Interlock key kyu nikalte hain?" mid-TXPS-replacement then
        # "Okay, aage kya?" now resolves against the same guide's context,
        # and a later, unrelated guide starts with none of it carried over.
        result = handle_question(
            question, session.get("username"), conversation_id=visual_guide_session_id
        )
        answer = build_response(result, defer_audio=defer_audio).model_dump()
        visual_guide_service.record_query_answer(
            visual_guide_session_id, query_id, answer
        )
        refreshed = visual_guide_service.get_session(visual_guide_session_id)
        log.info(
            "Visual Guide query response ready: session_id=%s query_id=%s request_id=%s",
            visual_guide_session_id,
            query_id,
            request_id,
        )
        return _guide_query_response(refreshed, answer)
    except Exception:
        log.exception(
            "Visual Guide query processing failed: session_id=%s query_id=%s request_id=%s",
            visual_guide_session_id,
            query_id,
            request_id,
        )
        visual_guide_service.cancel_query(visual_guide_session_id, query_id)
        raise


@app.post("/visual-guides/sessions/{visual_guide_session_id}/query")
def visual_guide_query(
    visual_guide_session_id: str,
    req: VisualGuideQueryRequest = Depends(runtime_security.device_request(VisualGuideQueryRequest)),
):
    """Answer inside Quest without adding a message to the browser chat."""
    return _run_visual_guide_query(
        visual_guide_session_id,
        req.device_id,
        req.expected_step,
        req.request_id,
        req.question,
        req.defer_audio,
    )


@app.post("/visual-guides/sessions/{visual_guide_session_id}/query-audio", dependencies=[Depends(runtime_security.authorize_device_form)])
async def visual_guide_query_audio(
    visual_guide_session_id: str,
    audio_file: UploadFile = File(...),
    device_id: str = Form(...),
    expected_step: int = Form(...),
    request_id: str = Form(...),
    defer_audio: bool = Form(True),
):
    question_text = await _transcribe_uploaded_audio(audio_file)
    return await run_in_threadpool(
        _run_visual_guide_query,
        visual_guide_session_id,
        device_id,
        expected_step,
        request_id,
        question_text,
        defer_audio,
    )


@app.post("/visual-guides/sessions/{visual_guide_session_id}/query-complete")
def visual_guide_query_complete(
    visual_guide_session_id: str,
    req: VisualGuideQueryCompleteRequest = Depends(runtime_security.device_request(VisualGuideQueryCompleteRequest)),
):
    status, message, session = visual_guide_service.complete_query(
        visual_guide_session_id,
        req.device_id,
        req.query_id,
        req.request_id,
    )
    if status != "ok":
        _visual_guide_http_error(status, message)
    log.info(
        "Visual Guide query-complete HTTP response ready: session_id=%s status=%s current_step=%s query_id=%s",
        visual_guide_session_id,
        session.get("status"),
        session.get("current_step"),
        req.query_id,
    )
    return {"success": True, "message": message, "session": session}


@app.get("/usb/bridge/status")
def usb_bridge_status():
    """Compatibility facade for older UI/Visual Guide polling.

    New callers use /quest-gateway/status. Returning the gateway status here
    prevents an old browser WebUSB heartbeat from claiming a stale connection.
    """
    return {"success": True, **quest_gateway.get_status()}


@app.get("/quest-gateway/status")
def quest_gateway_status():
    return {"success": True, **quest_gateway.get_status()}


@app.post("/quest-gateway/connect")
def quest_gateway_connect():
    return {"success": True, **quest_gateway.connect()}


@app.post("/quest-gateway/disconnect")
def quest_gateway_disconnect():
    return {"success": True, **quest_gateway.disconnect()}


@app.post("/quest-gateway/stream/stop")
def quest_gateway_stop_streaming():
    return {"success": True, **quest_gateway.stop_streaming()}


@app.post("/quest-gateway/stream/start")
def quest_gateway_start_streaming():
    return {"success": True, **quest_gateway.start_streaming()}


# ---------------------------------------------------------------- NAVIKA Cast (/quest/*)
# Production casting: the headset's MediaProjection app -> H.264 over USB (adb forward) ->
# local gateway -> this API and the /screen-cast/cast/ viewer. The /quest-gateway/* routes above
# serve only the legacy scrcpy viewer, kept as a rollback path (NAVIKA_CAST_PIPELINE=scrcpy).

# Below this much free space a recording could fill the disk (~90 MB per minute at 12 Mbps).
QUEST_RECORDING_MIN_FREE_BYTES = 2 * 1024 ** 3


class QuestCastStartRequest(BaseModel):
    mode: str = "widescreen"


class QuestScreenshotRequest(BaseModel):
    save_to_library: bool = False
    name: str = ""


class QuestRecordingSaveRequest(BaseModel):
    name: str
    tags: str = ""


def _quest_http_error(error):
    return HTTPException(status_code=error.status, detail={"code": error.code, "message": error.message})


@app.get("/quest/viewer")
def quest_viewer():
    """The website's cast panel. NAVIKA_CAST_PIPELINE=scrcpy switches back to the legacy viewer."""
    legacy = os.environ.get("NAVIKA_CAST_PIPELINE", "navika").strip().lower() == "scrcpy"
    return RedirectResponse("/screen-cast/?v=quest-live-view13" if legacy else "/screen-cast/cast/?v=navika-cast-3", status_code=307)


@app.get("/quest/status")
def quest_status():
    return {"success": True, **quest_gateway.get_status()}


@app.post("/quest/connect")
def quest_connect():
    return {"success": True, **quest_gateway.connect()}


@app.post("/quest/start-cast")
def quest_start_cast(req: Optional[QuestCastStartRequest] = None):
    mode = (req.mode if req else "widescreen").strip().lower()
    if mode == "cinematic":
        raise HTTPException(status_code=422, detail={
            "code": "cinematic_unavailable",
            "message": "Cinematic 16:9 is a Meta system casting feature and is not exposed through the supported third-party MediaProjection API.",
        })
    if mode != "widescreen":
        raise HTTPException(status_code=422, detail={"code": "invalid_mode", "message": "Unknown view mode."})
    try:
        return {"success": True, **quest_gateway.start_cast()}
    except quest_gateway.GatewayError as error:
        raise _quest_http_error(error)


@app.post("/quest/stop-cast")
def quest_stop_cast():
    try:
        return {"success": True, **quest_gateway.stop_cast()}
    except quest_gateway.GatewayError as error:
        raise _quest_http_error(error)


@app.post("/quest/screenshot")
def quest_screenshot(req: Optional[QuestScreenshotRequest] = None, session: dict = Depends(get_current_session)):
    req = req or QuestScreenshotRequest()
    try:
        result = quest_capture.take_screenshot(session["username"], req.save_to_library, req.name)
    except quest_capture.CaptureError as error:
        raise _quest_http_error(error)
    audit_log.append(session["username"], "quest.screenshot", result["file"], {"width": result["width"], "height": result["height"]})
    return {"success": True, **result}


@app.post("/quest/start-recording")
def quest_start_recording(session: dict = Depends(get_current_session)):
    quest_gateway.RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(quest_gateway.RECORDINGS_DIR).free < QUEST_RECORDING_MIN_FREE_BYTES:
        raise HTTPException(status_code=507, detail={"code": "low_disk", "message": "Less than 2 GB of disk space is free; recording was not started."})
    try:
        result = quest_gateway.start_recording()
    except quest_gateway.GatewayError as error:
        raise _quest_http_error(error)
    audit_log.append(session["username"], "quest.recording_started", result.get("id", ""), {})
    return {"success": True, "recording_id": result.get("id"), "started_at": result.get("started_at")}


@app.post("/quest/stop-recording")
def quest_stop_recording(session: dict = Depends(get_current_session)):
    try:
        result = quest_gateway.stop_recording()
    except quest_gateway.GatewayError as error:
        raise _quest_http_error(error)
    return {"success": True, "recording": {**result, "url": f"/quest/recordings/{result.get('id')}/file" if result.get("file") else None}}


@app.get("/quest/recordings")
def quest_recordings(session: dict = Depends(get_current_session)):
    return {"success": True, "recordings": quest_capture.list_recordings()}


@app.get("/quest/recordings/{recording_id}/file")
def quest_recording_file(recording_id: str):
    """Preview of an unsaved recording for the save dialog (the API listens on 127.0.0.1 only,
    like /static/uploaded_documents). Supports HTTP Range so the video can seek."""
    try:
        return FileResponse(str(quest_capture.recording_file(recording_id)), media_type="video/mp4")
    except quest_capture.CaptureError as error:
        raise _quest_http_error(error)


@app.post("/quest/recordings/{recording_id}/save")
def quest_save_recording(recording_id: str, req: QuestRecordingSaveRequest, session: dict = Depends(get_current_session)):
    try:
        result = quest_capture.save_recording(recording_id, session["username"], req.name, req.tags)
    except quest_capture.CaptureError as error:
        raise _quest_http_error(error)
    audit_log.append(session["username"], "quest.recording_saved", recording_id, {"name": req.name})
    return {"success": True, **result}


@app.delete("/quest/recordings/{recording_id}")
def quest_discard_recording(recording_id: str, session: dict = Depends(get_current_session)):
    try:
        quest_capture.discard_recording(recording_id)
    except quest_capture.CaptureError as error:
        raise _quest_http_error(error)
    return {"success": True}


@app.post("/usb/bridge/status")
def usb_bridge_report(req: UsbBridgeStatusRequest):
    # Legacy browser WebUSB callers are intentionally unable to change the
    # authoritative status. This endpoint remains a non-mutating compatibility
    # response until dependent APK/UI versions have been migrated.
    return {"success": True, **quest_gateway.get_status(), "legacy_ignored": True}


@app.websocket("/usb/tunnel")
async def usb_reverse_tunnel(websocket: WebSocket):
    """Retired browser WebUSB tunnel compatibility endpoint.

    The production Quest Gateway installs native ``adb reverse tcp:8030
    tcp:8030`` and sends Quest TCP directly into FastAPI. This route is not
    used by NAVIKA production Screen Cast and cannot update gateway state.
    """
    await websocket.accept()
    await websocket.close(
        code=1008,
        reason="Retired: NAVIKA Quest Gateway owns native ADB reverse.",
    )


@app.post("/visual/scan", status_code=202)
def visual_scan(req: VisualScanRequest = Depends(runtime_security.device_request(VisualScanRequest))):
    status, event = visual_transport.scan(
        req.device_id, req.session_id, req.marker_id
    )
    if status == "invalid_session":
        raise HTTPException(status_code=404, detail="Visual session not found")
    if status == "unknown_marker":
        raise HTTPException(status_code=404, detail="Unknown QR marker")
    return {
        "success": True,
        "queued": True,
        "event_id": event["id"],
        "sequence": event["sequence"],
    }


@app.get("/visual/events")
def visual_events(device_id: str, session_id: str, cursor: str = "0"):
    result = visual_transport.get_events(device_id, session_id, cursor)
    if result is None:
        raise HTTPException(status_code=404, detail="Visual session not found")
    return result


@app.get("/visual/sessions")
def visual_sessions():
    return {"success": True, "sessions": visual_transport.list_active_sessions()}


@app.post("/visual/sessions/{session_id}/ai-question")
def visual_ai_question(session_id: str, req: VisualAIQuestionRequest = Depends(runtime_security.device_request(VisualAIQuestionRequest))):
    result = handle_question(req.question, req.username)
    payload = _mixed_reality_payload(result)
    event = _queue_mixed_reality_response(session_id, result)
    return {
        "success": True,
        "session_id": session_id,
        "event_id": event["id"],
        "sequence": event["sequence"],
        **payload,
    }


@app.get("/validation/workflows/{workflow_id}")
def validation_workflow(workflow_id: str):
    workflow = validation_service.get_workflow(workflow_id)
    if not workflow:
        raise HTTPException(status_code=404, detail="Validation workflow not found")
    return {"success": True, "workflow": workflow}


@app.post("/validation/session")
def validation_start(req: ValidationStartRequest = Depends(runtime_security.device_request(ValidationStartRequest))):
    success, message, session = validation_service.start_session(
        req.fault_id,
        req.workflow_id,
        req.started_by,
        req.device_id,
        req.visual_session_id,
    )
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "message": message, **session}


@app.get("/validation/sessions/{validation_session_id}")
def validation_state(validation_session_id: str):
    session = validation_service.get_session(validation_session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Validation session not found")
    return {"success": True, **session}


@app.post("/validation/sessions/{validation_session_id}/pause")
def validation_pause(validation_session_id: str):
    success, message, session = validation_service.set_paused(
        validation_session_id, True
    )
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "message": message, **session}


@app.post("/validation/sessions/{validation_session_id}/resume")
def validation_resume(validation_session_id: str):
    success, message, session = validation_service.set_paused(
        validation_session_id, False
    )
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "message": message, **session}


@app.post("/validation/sessions/{validation_session_id}/evidence", dependencies=[Depends(runtime_security.authorize_device_form)])
async def validation_evidence(
    validation_session_id: str,
    image_file: UploadFile = File(...),
    step_number: int = Form(...),
    device_id: str = Form(""),
    visual_session_id: str = Form(""),
    captured_at_utc: str = Form(""),
    camera_id: str = Form(""),
):
    image_bytes = await image_file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Empty evidence image")
    if len(image_bytes) > 12 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Evidence image exceeds 12 MB")
    success, message, result = await run_in_threadpool(
        validation_service.submit_evidence,
        validation_session_id,
        step_number,
        image_bytes,
        image_file.filename or "evidence.jpg",
        camera_id,
    )
    if not success:
        raise HTTPException(status_code=400, detail=message)
    return {"success": True, "message": message, **result}


@app.post("/documents/upload", response_model=AdminActionResponse)
async def documents_upload(
    display_name: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    subsystem: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    doc_file: UploadFile = File(...),
    session: dict = Depends(require_permission("documents.manage")),
):
    try:
        success, message, _entry = await run_in_threadpool(
            documents.add_document_stream, session["username"], display_name, doc_file.filename,
            doc_file.file, tags, subsystem, source,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if success:
        audit_log.append(session["username"], "document.upload", str(_entry["id"]))
    return AdminActionResponse(success=success, message=message)


@app.post("/documents/rename", response_model=AdminActionResponse)
def documents_rename(req: DocumentRenameRequest, session: dict = Depends(require_permission("documents.manage"))):
    success, message = documents.rename_document(session["username"], req.id, req.name)
    if success:
        audit_log.append(session["username"], "document.rename", str(req.id))
    return AdminActionResponse(success=success, message=message)


@app.post("/documents/delete", response_model=AdminActionResponse)
def documents_delete(req: DocumentDeleteRequest, session: dict = Depends(require_permission("documents.manage"))):
    success, message = documents.delete_document(session["username"], req.id)
    if success:
        audit_log.append(session["username"], "document.delete", str(req.id))
    return AdminActionResponse(success=success, message=message)


_LOGO_ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".svg", ".webp"}
_LOGO_MAX_BYTES = 2 * 1024 * 1024  # shown to the Super Admin as "up to 2 MB"


@app.post("/superadmin/branding/logo")
async def superadmin_branding_logo(
    logo_file: UploadFile = File(...),
    session: dict = Depends(require_superadmin_console),
):
    """Replaces the site logo -- saved into Logo/, the same folder already
    served publicly at /static/branding (see the app.mount above), and
    points the "logo_path" setting at it so the change is live immediately."""
    suffix = Path(logo_file.filename or "").suffix.lower()
    if suffix not in _LOGO_ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported image type: {suffix or 'unknown'}")
    file_bytes = await logo_file.read(_LOGO_MAX_BYTES + 1)
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file received")
    if len(file_bytes) > _LOGO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="The logo is larger than 2 MB")

    logo_path = BRANDING_DIR / f"CustomLogo{suffix}"
    logo_path.parent.mkdir(parents=True, exist_ok=True)
    logo_path.write_bytes(file_bytes)

    public_path = f"/static/branding/{logo_path.name}"
    settings_store.set_values({"logo_path": public_path})
    audit_log.append(session["username"], "branding.logo_update", public_path)
    return {"success": True, "message": "Logo updated", "logo_path": _versioned_logo_path(public_path)}


@app.post("/superadmin/branding/reset")
def superadmin_branding_reset(session: dict = Depends(require_superadmin_console)):
    """Restore the shipped NAVIKA logo and remove only prior CustomLogo files."""
    logo_dir = BRANDING_DIR
    removed = []
    for candidate in logo_dir.glob("CustomLogo.*"):
        if candidate.suffix.lower() in _LOGO_ALLOWED_EXTENSIONS and candidate.is_file():
            try:
                candidate.unlink()
                removed.append(candidate.name)
            except OSError:
                # The setting can still be restored even if an old file is
                # locked by another process; report the operational result.
                pass
    default_path = "/static/branding/NavikaLogo.png"
    settings_store.set_values({"logo_path": default_path})
    audit_log.append(session["username"], "branding.logo_reset", default_path, {"removed": removed})
    return {"success": True, "message": "NAVIKA default logo restored", "logo_path": _versioned_logo_path(default_path)}


@app.post("/screen-recordings/upload", response_model=AdminActionResponse)
async def screen_recording_upload(
    display_name: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    source: Optional[str] = Form(None),
    video_file: UploadFile = File(...),
    session: dict = Depends(get_current_session),
):
    """Save a browser-recorded Quest screen view for any signed-in technician.

    The clip goes into the shared reference video library (Pictures & Videos >
    Videos), the place the recording dialog promises. It is limited to the WebM
    captures this feature produces, so it does not grant standard users general
    upload rights.
    """
    if Path(video_file.filename or "").suffix.lower() != ".webm":
        return AdminActionResponse(success=False, message="Quest recordings must be saved as WebM video files")
    name = (display_name or "").strip() or f"Quest recording {time.strftime('%Y-%m-%d %H:%M')}"
    tag_names = [tag.strip() for tag in (tags or "").split(",") if tag.strip()][:20]
    description = f"{(source or 'Quest live screen recording').strip()}, saved by {session['username']} on {time.strftime('%Y-%m-%d %H:%M')}."
    try:
        video = await run_in_threadpool(reference_videos.add_video, name, description, tag_names, ".webm",
                                       lambda target: copy_upload(video_file.file, target), session, "Quest recordings")
    except ValueError as exc:
        return AdminActionResponse(success=False, message=str(exc))
    audit_log.append(session["username"], "quest.recording_saved", video["url"])
    return AdminActionResponse(success=True, message=f"Saved '{video['name']}' to Pictures & Videos.")


@app.post("/ask", response_model=AskResponse)
def ask(req: QuestionRequest, session: Optional[dict] = Depends(optional_assistant_session)):
    # A caller that never sends one still gets one back on the response, so
    # a client that starts tracking it later just has to echo it forward.
    result, conversation_id = answer_assistant_question(req.question, req.conversation_id, session, req.username)
    response = build_response(result, defer_audio=req.defer_audio)
    response.conversation_id = conversation_id
    _queue_mixed_reality_response(req.visual_session_id, result)
    return response


@app.post("/tts/synthesize", response_model=RuntimeTTSResponse)
def synthesize_runtime_tts(req: RuntimeTTSRequest):
    """Generate the local NAVIKA voice for a Unity/runtime instruction.

    This endpoint does not create or advance a Visual Guide session. A client
    can therefore recover narration for a valid text step whose optional
    pre-generated clip is absent, while the server remains authoritative for
    the guide itself.
    """
    text = req.text.strip()
    requested_language = (req.language or "en").strip().lower()
    if requested_language not in {"en", "hi", "hinglish"}:
        raise HTTPException(
            status_code=422,
            detail="language must be one of: en, hi, hinglish",
        )

    # Hindi and Hinglish intentionally share the Maya route used by /ask.
    language = "hi" if requested_language in {"hi", "hinglish"} else "en"
    digest = hashlib.sha256(
        ("runtime-tts-v2\0" + TTS_NORMALIZATION_VERSION + "\0" + _backend_id(language)
         + "\0" + language + "\0" + text).encode("utf-8")
    ).hexdigest()[:24]
    audio_id = "runtime-tts-" + digest

    try:
        audio_base64 = text_to_speech_base64(text, language=language)
    except Exception as exc:  # Defensive: the TTS module normally absorbs errors.
        log.exception("Runtime TTS failed for %s", audio_id)
        return RuntimeTTSResponse(
            success=False,
            audio_id=audio_id,
            language=language,
            audio_available=False,
            error=str(exc),
        )

    if not audio_base64:
        return RuntimeTTSResponse(
            success=False,
            audio_id=audio_id,
            language=language,
            audio_available=False,
            error="NAVIKA TTS did not return playable audio",
        )

    return RuntimeTTSResponse(
        success=True,
        audio_id=audio_id,
        language=language,
        audio_available=True,
        audio_base64=audio_base64,
    )


@app.get("/tts/jobs/{job_id}", response_model=TTSJobResponse)
def tts_job_status(job_id: str, after: int = 0):
    _prune_tts_jobs()
    with _tts_jobs_lock:
        job = _tts_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="TTS job not found or expired")
        after = max(0, min(after, len(job["audio_chunks"])))
        return TTSJobResponse(
            status=job["status"],
            audio_base64=job["audio_base64"],
            audio_chunks=job["audio_chunks"][after:],
            next_chunk_index=len(job["audio_chunks"]),
            error=job["error"],
        )


@app.post("/rag/query", response_model=RAGToolResponse)
def rag_query(req: RAGToolRequest, session: Optional[dict] = Depends(optional_assistant_session)):
    """Text-only endpoint for external voice agents (e.g. Dograh) that
    already handle their own STT/TTS -- unlike /ask, this returns no audio."""
    result, conversation_id = answer_assistant_question(req.question, req.conversation_id, session, req.username)
    _queue_mixed_reality_response(req.visual_session_id, result)
    guide_metadata = (
        visual_guide_service.guide_summary(result.get("fault_id"))
        if result.get("is_fixed_fault")
        else visual_guide_service.guide_summary(None)
    )
    return RAGToolResponse(
        answer=result["response"],
        related_videos=result.get("related_videos", []),
        related_resources=result.get("related_resources") or {},
        language=result.get("language", "en"),
        animation_trigger=result.get("animation_trigger"),
        logbook_ser=result.get("logbook_ser"),
        is_fixed_fault=result.get("is_fixed_fault", False),
        fault_id=result.get("fault_id"),
        validation_available=result.get("validation_available", False),
        validation_workflow_id=result.get("validation_workflow_id"),
        clarification_required=result.get("clarification_required", False),
        clarification_options=result.get("clarification_options", []),
        clarification_fault_name=result.get("clarification_fault_name"),
        clarification_question=result.get("clarification_question"),
        animation_details=_animation_details(result),
        work_answer=work_answer.build_work_answer({**result, **guide_metadata}),
        conversation_id=conversation_id,
        **guide_metadata,
    )


async def _transcribe_uploaded_audio(audio_file):
    suffix = os.path.splitext(audio_file.filename or "")[1] or ".webm"
    audio_bytes = await audio_file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio file received")

    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        stt_started_at = time.perf_counter()
        log.info("Transcribing uploaded audio: %s", audio_file.filename)
        try:
            question_text = await run_in_threadpool(transcribe_audio, tmp_path)
            # Whisper may correctly emit Hindi speech in Devanagari. NAVIKA's
            # chat contract is English/Hinglish in Latin script only, so
            # normalize the transcript before it is routed, stored, returned,
            # or rendered as the user's message bubble.
            question_text = await run_in_threadpool(
                transliterate_to_hinglish, question_text
            )
        except Exception as error:
            log.exception("STT failed for uploaded audio: %s", error)
            raise HTTPException(
                status_code=500, detail="Speech transcription failed"
            ) from error
        log.info("STT took %.2fs.", time.perf_counter() - stt_started_at)
    finally:
        os.remove(tmp_path)

    if not question_text.strip():
        raise HTTPException(
            status_code=400,
            detail="Could not detect speech in the recording",
        )
    return question_text


@app.post("/ask_audio", response_model=AskResponse)
async def ask_audio(
    audio_file: UploadFile = File(...),
    username: Optional[str] = Form(None),
    defer_audio: bool = Form(False),
    visual_session_id: Optional[str] = Form(None),
    conversation_id: Optional[str] = Form(None),
    session: Optional[dict] = Depends(optional_assistant_session),
):
    if session and conversation_id:
        try:
            conversations.get(conversation_id, session["username"])
        except KeyError:
            raise HTTPException(status_code=404, detail="Conversation not found")
    question_text = await _transcribe_uploaded_audio(audio_file)
    result, conversation_id = await run_in_threadpool(
        answer_assistant_question, question_text, conversation_id, session, username, "voice"
    )
    result["question_text"] = question_text
    response = await run_in_threadpool(build_response, result, defer_audio)
    response.conversation_id = conversation_id
    _queue_mixed_reality_response(visual_session_id, result)
    return response


@app.get("/server-time")
def server_time():
    """Public display clock; authentication never derives credentials from it."""
    now = time.localtime()
    # The same machine clock's date, e.g. "Friday, 23 October 2026" (shown under the time).
    date = f"{time.strftime('%A', now)}, {now.tm_mday} {time.strftime('%B %Y', now)}"
    return {"success": True, "time": server_time_of_day(), "date": date}


_HEALTH_TTS_REFRESH_SECONDS = 60
_health_tts_lock = threading.Lock()
_health_tts = {"english": None, "checked_at": 0.0, "refreshing": False}


def _refresh_health_tts_counts():
    # Checking the voice cache for every fault answer takes about two seconds,
    # so it runs here, off the request; /health reports the last count.
    try:
        english_total = english_cached = 0
        for fault in fault_router.faults:
            english_answer = (fault.get("fixed_answer") or "").strip()
            if english_answer:
                english_total += 1
                english_cached += int(get_cached_tts_path(english_answer, "en") is not None)
        counts = {"cached": english_cached, "total": english_total}
    except Exception:
        log.exception("Could not count the cached fault-answer audio")
        counts = None
    with _health_tts_lock:
        _health_tts.update(english=counts or _health_tts["english"], checked_at=time.monotonic(), refreshing=False)


@app.get("/health")
def health():
    # The launcher and the site's start-up screen both wait on this, so it
    # must answer at once (the launcher gives up on a call after 5 seconds).
    with _health_tts_lock:
        english = _health_tts["english"]
        stale = time.monotonic() - _health_tts["checked_at"] > _HEALTH_TTS_REFRESH_SECONDS
        if stale and not _health_tts["refreshing"]:
            _health_tts["refreshing"] = True
            threading.Thread(target=_refresh_health_tts_counts, name="health-tts-count", daemon=True).start()
    return {
        "status": "ok",
        "chunks_in_db": retriever.collection.count(),
        "faults_loaded": len(fault_router.faults),
        "tts": maya3_tts.status(),
        "fixed_tts_cache": {
            # None until the first background count finishes.
            "english": english,
            "hindi": {"mode": "live_maya_streaming"},
        },
    }


async def _serve_navika():
    """Serve the standalone milestone application on the local laptop."""
    host = "127.0.0.1"
    http_port = 8030
    log.info("Standalone laptop mode listening on http://%s:%s", host, http_port)
    await uvicorn.Server(uvicorn.Config(app, host=host, port=http_port)).serve()


if __name__ == "__main__":
    asyncio.run(_serve_navika())
