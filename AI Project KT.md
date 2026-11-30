# NAVIKA AI Server and Web Portal — Knowledge Transfer

> **Audit basis:** source, config and complete Git metadata inspected 2026-11-05. **NEEDS CONFIRMATION** means the checkout cannot prove the claim. Secrets are deliberately omitted.

## Contents

1. [Overview](#1-overview)
2. [Environment and setup](#2-environment-and-setup)
3. [Structure and architecture](#3-structure-and-architecture)
4. [AI pipelines](#4-ai-pipelines)
5. [APIs and Unity contract](#5-apis-and-unity-contract)
6. [Data, security and operations](#6-data-security-and-operations)
7. [Run, build, test and deploy](#7-run-build-test-and-deploy)
8. [Git history and current status](#8-git-history-and-current-status)
9. [Risks, troubleshooting and next steps](#9-risks-troubleshooting-and-next-steps)

---

## 1. Overview

NAVIKA is a Windows-hosted, offline maintenance/training product for 3D ASR radar. This repository holds the FastAPI backend, local RAG/LLM/speech/CV services, browser portal, Quest casting gateway, APK installer, technical libraries, logbook, maintenance, spares, ship lifecycle and administration.

| Client | Connection | Purpose |
|---|---|---|
| Browser portal | FastAPI static/API service | Assistant, operational pages, administration, library, casting and installer control. |
| Unity Quest app | `127.0.0.1:8030` over `adb reverse tcp:8030 tcp:8030` | Visual guide registration/polling, step navigation, queries, TTS and subsystem lookup. |

`backend/rag_server.py` is the composition root. It creates FastAPI, applies `runtime_security.authorize_request`, adds routers, warms Ollama, preloads TTS and exposes all portal/Unity routes. The implementation is local-first; no cloud AI integration is evidenced by source.

## 2. Environment and setup

| Requirement | Evidence |
|---|---|
| Windows 10/11, NVIDIA CUDA-capable GPU | `README.md`; CUDA 12.8 PyTorch wheel index in `requirements.txt`. |
| Python 3.13 | README and pinned requirements. |
| Node.js 18+ | `screen_copy_web` gateway. |
| Ollama | local model server; default model `qwen2.5-14b-radar`. |
| ADB/Android platform tools | USB Quest bridge, installer and casting. |
| Git LFS | APK and launcher artifacts. |

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
cd screen_copy_web; npm.cmd ci; cd ..
.\.venv\Scripts\python.exe scripts\verify_setup.py
```

`Setup_NAVIKA.bat` automates setup. Model bundles are not committed: `media/` must contain local Ollama, embedding, Whisper, TTS and CV assets described in `README.md`. Never commit models, private data, recordings, credentials, tokens or signing files.

| Configuration area | Environment-variable names found |
|---|---|
| AI | `NAVIKA_OLLAMA_URL`, `NAVIKA_LLM_MODEL`, `NAVIKA_EMBEDDING_MODEL`, `NAVIKA_INDIC_PARLER_MODEL`, `NAVIKA_DESCRIPTION_TOKENIZER_MODEL`, `OLLAMA_MODELS` |
| Speech/vector DB | `STT_MODEL`, `STT_DEVICE`, `STT_COMPUTE_TYPE`, `STT_USE_DOMAIN_PROMPT`, `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, `RADAR_VECTOR_DB_PATH` |
| Storage/import | `NAVIKA_DATA_ROOT`, `NAVIKA_LEGACY_ROOT`, `NAVIKA_IMPORT_STAGING_ROOT`, `NAVIKA_IETM_ROOT`, `NAVIKA_MAX_UPLOAD_BYTES` |
| Quest | `NAVIKA_ADB_PATH`, `NAVIKA_NODE_PATH`, `NAVIKA_QUEST_GATEWAY_PORT`, `NAVIKA_CAST_PIPELINE`, `NAVIKA_VISUAL_GUIDE_APK_DIR`, `NAVIKA_VISUAL_GUIDE_PACKAGE` |
| Browser QA | `NAVIKA_PREVIEW_URL`, `NAVIKA_BROWSER`, `PLAYWRIGHT_MODULE`, `JSDOM_MODULE`, `NAVIKA_SHOTS`, `NAVIKA_QA_DIR` |

## 3. Structure and architecture

```text
backend/             FastAPI, domain modules, ingestion and unittest suites
web/                 vanilla HTML/JavaScript/CSS portal
data/                catalog/reference/vector-data location
media/               ignored model weights, uploads, audio and recordings
screen_copy_web/     Node ADB/Quest casting gateway and viewer
navika-cast-android/ Android casting app source
visual_guide_apk/    distributed Unity APK and installer readme
scripts/             setup, migration, QA, benchmark and fixture scripts
Tools/               launcher source/binaries and PowerShell utilities
docs/                deployment, casting, import and audit documentation
state/, NAVIKA_DATA/ runtime/operational state; inspect before mutation
```

| Module | Responsibility |
|---|---|
| `rag_server.py` | FastAPI assembly, schemas, static app, route handlers and lifecycle. |
| `generation.py`, `work_answer.py` | Grounded answer construction and local Ollama invocation. |
| `retrieval.py`, `fault_router.py` | BGE/Chroma retrieval and fault/intent routing. |
| `stt_module.py`, `tts_module.py`, `visual_guide_audio.py` | Offline speech input/output and guide narration. |
| `visual_guide_service.py`, `visual_transport.py`, `subsystem_detail_*` | Unity guide state/events and subsystem contract. |
| `auth.py`, `sessions.py`, `runtime_security.py`, `settings_store.py` | Identity, authorization, device/session policy and editable runtime settings. |
| `conversations.py`, `conversation_api.py` | Owner-scoped history and Super Admin access policy. |
| `platform_*`, `ship_*`, `import_*`, `storage_*` | Lifecycle, import/export, recovery and storage boundaries. |
| `quest_gateway.py`, `usb_bridge.py`, `quest_capture.py`, `visual_guide_app.py` | USB, cast, recording and Unity APK installation. |

```mermaid
flowchart LR
  Web[Browser portal] --> API[FastAPI rag_server.py]
  Unity[Unity Quest] -->|ADB reverse :8030| API
  API --> Security[auth sessions runtime_security]
  API --> Answer[work_answer / fault_router]
  Answer --> RAG[SentenceTransformers + ChromaDB]
  Answer --> LLM[Local Ollama]
  API --> Speech[Whisper / Kokoro / Indic Parler]
  API --> Visual[visual-guide service + transport]
  Visual --> Unity
  API --> Operations[logbook libraries ships spares maintenance]
  API --> Quest[cast gateway / installer]
```

## 4. AI pipelines

| Capability | Source | Behaviour |
|---|---|---|
| Generation | `generation.py` | Builds grounded prompt (`build_prompt()`), calls local Ollama, and has an unsupported-claim review path. Model/base URL are settings/env configurable. |
| Retrieval | `retrieval.py` | `BAAI/bge-base-en-v1.5` SentenceTransformer with persistent ChromaDB. Ingestion: `ingest_excel_faults.py`, `ingest_rag_chunks.py`, `ingest_reference_json.py`. |
| Routing | `fault_router.py`, `assistant_intents.py` | Uses catalog/deterministic checks and local-model classification where necessary. |
| History/resources | `conversations.py`, `conversation_memory.py`, `assistant_resources.py` | Durable owner-scoped history, bounded prompt context, resource/recommendation links. |
| STT | `stt_module.py`, faster-whisper | Local Hinglish/Hindi CTranslate2 model. Domain prompt defaults off for the fine-tune because it caused repetition/hallucination. |
| TTS | `tts_module.py` | Kokoro English/Hinglish and Indic Parler Hindi paths; deferred jobs/chunks are used by Unity. |
| Vision | `validation_service.py`, `quest_capture.py` | Ultralytics/Pillow/NumPy local validation. Production acceptance workflow is **NEEDS CONFIRMATION**. |

The LLM prompt logic is server-owned. Unity never sends a direct provider prompt: it requests visual-guide queries through FastAPI.

## 5. APIs and Unity contract

Route decorators in `rag_server.py` and `subsystem_detail_api.py` are authoritative. Apply role/session/device dependencies; never rely on a hidden browser control as authorization.

| Family | Paths (representative) | Contract |
|---|---|---|
| Health/auth/admin | `/health`, `/login`, `/logout`, `/admin/users/*`, `/superadmin/*`, `/server-time` | Service health, sessions, roles, settings and audit. |
| Assistant | `/ask`, `/ask_audio`, `/rag/query`, `/tts/synthesize`, `/tts/jobs/{job_id}` | RAG answer, STT, diagnostics and runtime narration. |
| Unity visual | `/visual/session`, `/visual/events`, `/visual-guides/sessions/*`, `/visual-guides/resync`, `/visual/subsystem-names`, `/visual/subsystem-details` | Headset event/session protocol and lookup. |
| Quest/casting | `/usb/bridge/status`, `/quest-gateway/*`, `/quest/*`, `/quest/viewer` | USB state, casting, screenshot/recording. |
| Operations | `/logbook/*`, `/documents/*`, `/reference/*`, `/spares/*`, `/maintenance/*` | Operational and reference-domain workflows. |
| Lifecycle/import | router-created platform/import/ship-content/combined-library endpoints | Ship registration, recovery, package isolation, export/import. |

### Unity guide sequence

1. Unity POSTs `/visual/session` with `{device_id, app_version, transport}`.
2. It polls `/visual/events?device_id&session_id&cursor`.
3. A guide event contains guide/session identifiers, step number, instruction, machine, part/action, `component_id`, `component_source`, `guide_mode`, optional `parts`, and optional audio fields.
4. Unity POSTs `next`, `query`, `query-complete`, or `resync` under `/visual-guides/sessions/{id}/...`; the backend remains authoritative.
5. Unity uses stable technical identity to resolve exact/proxy/subsystem/text-only visual output. Update both projects and their tests for every contract change.

`/health` establishes reachability, not visual authorization/readiness. The active device-auth model requires deployment verification: older credential documentation and later loopback trust changes coexist in historical sources.

## 6. Data, security and operations

- `runtime_security.authorize_request` is FastAPI's global dependency; individual endpoints layer role/device checks.
- `auth.py`, `sessions.py`, `audit_log.py` own accounts, sessions, role actions and auditability.
- Conversation history is owner-scoped; Super Admin history access is explicit in `conversation_api.py`/`conversations.py`.
- `storage_resolver.py`, `storage_runtime.py`, `content_registry.py`, `shared_defaults.py` and migrations separate default/reference/imported/operational content. Imported material must remain read-only and source-attributed.
- Lifecycle actions must use official preview/execute/cancel/rollback APIs, manifest checks and recoverable paths—not ad-hoc deletion scripts.
- `visual_guide_app.py` installs the LFS-tracked Unity APK from `visual_guide_apk/`; `quest_gateway.py` and `usb_bridge.py` manage physical transport.

## 7. Run, build, test and deploy

Use `Start_NAVIKA.exe` for normal operation; it controls local startup/model setup and portal opening. `Stop_NAVIKA.exe` stops it. Manual backend startup is normally `python backend/rag_server.py`; inspect launcher arguments before changing host/port.

```powershell
cd screen_copy_web
npm.cmd run build
cd ..\backend
..\.venv\Scripts\python.exe -m unittest test_visual_transport test_visual_guide_service test_subsystem_detail_api
cd ..
node --check web/script.js
```

Browser QA is in `scripts/test_*.cjs` (Playwright/JSDOM). Use isolated fixtures/temp storage for lifecycle or imported-content tests. There is no checked-in CI configuration; release evidence is manual. Build/test the backend and portal, use Git LFS for `visual_guide_apk/`, then test the guarded installer on a real USB-connected Quest. Signing and release secret storage are **NEEDS CONFIRMATION**.

## 8. Git history and current status

At audit time, `main` tracks `origin/main` and is clean: no staged, unstaged, deleted or untracked files; no `git diff`. HEAD is `7a7a4cc` (04 Nov 2026), **Update NavikaV0.2.apk**.

There are 142 commits. For the complete, chronological record—including every message, author, date and changed file—use the repository source of truth:

```powershell
git log --all --reverse --date=iso-strict --pretty=fuller --stat
```

Chronological changelog summary:

| Date | Change series inferred from commit messages/files |
|---|---|
| 21 Aug–01 Sep | Base import; portal/logbook/UI/branding; technical library; radar map; assistant UX; offline STT; conversation memory and fault/language corrections. |
| 05 Sep–07 Oct | Images/videos, bulk importer, history/video suggestions; Quest Cast audit, Android app, Node gateway, MP4 recording and portal control. |
| 09–12 Oct | Portal updates and automated checkpoints; visual guidance phases 0–7: diagnostics, trust/animation gates, identity, generated catalog, resync. |
| 19–23 Oct | Command-center/sidebar; logbook/maintenance/assistant UI; spares/documents/tools/safety/visual libraries; sign-in/startup/Super Admin UX. |
| 24–29 Oct | Security/storage phases, headset trust, ship registration/import/recovery/admin, safe clearing/default preservation, pagination and platform-admin controls. |
| 30 Oct–02 Nov | Library/history, subsystem navigation, assistant resources, procedure logbook drafts, default guide identity/audit, startup/branding and Super Admin history. |
| 03–04 Nov | Dark theme, APK installer, radar map refinement, sidebar dark-theme fixes and current `NavikaV0.2.apk` update. |

Early vague messages (for example “Updated a lot”) and agent-host checkpoints do not state sufficient intent; use `git show <hash>` before claiming a rationale.

## 9. Risks, troubleshooting and next steps

### Known risks

1. **Cross-repo API drift (high):** Unity/AI DTOs are shared by convention, not generated schema/version negotiation.
2. **Auth deployment drift (high):** backend, Unity source, device-trust documentation and installed APK must be verified as one release unit.
3. **No CI (medium):** tests/builds are manual.
4. **Hardware-only paths (medium):** Quest USB, casting, installer, QR, audio and Unity runtime need physical proof.
5. **Large local dependencies (medium):** GPU driver, model bundles, Ollama, Node and ADB are external to Git.
6. **Imported-data boundaries (medium):** do not mix imported/read-only packages into stock/logbook/maintenance mutation stores.
7. **Git LFS (medium):** without LFS, APK/EXE files are pointers and installer work fails.
8. **Theme debt (medium):** regenerate/inspect dark-theme output after UI stylesheet changes.

### Common checks

| Symptom | Check/fix |
|---|---|
| Portal does not start | Run `scripts/verify_setup.py`; check Ollama, Python environment, backend log and `/health`. |
| First answer slow | Ollama warmup/model load may be cold; confirm local model and GPU availability. |
| Unity says connected but guide fails | Inspect `/visual/session` and `/visual/events`, not only `/health`; verify ADB reverse and current auth contract. |
| Quest installer/cast fails | Confirm Git LFS artifact, ADB/USB debugging, `/usb/bridge/status`, gateway status and package/version. |
| Browser test fails | Use the required Playwright/JSDOM module env variable and isolated fixture URL; do not test destructive flows against live data. |

### Recommended next steps

| Priority | Action |
|---|---|
| P0 | Contract-test `/visual/session`, one guide event, resync, query and TTS across the AI and Unity repositories. |
| P0 | Record a release manifest with backend commit, Unity APK hash/version and successful physical Quest smoke test. |
| P0 | Add CI for Python tests, Node build/syntax, fixture browser checks and clean startup. |
| P1 | Publish versioned OpenAPI/JSON fixtures for Unity DTOs. |
| P1 | Keep lifecycle/import validation isolated from live operational stores. |
| P2 | Publish supported model/version/GPU/disk requirements with release bundles. |

## Quick reference

| Need | Where to work |
|---|---|
| Add API | `rag_server.py` or dedicated router; add security, test and client contract. |
| Change LLM | Super Admin `settings_store.py` settings or `NAVIKA_LLM_MODEL` / `NAVIKA_OLLAMA_URL`. |
| Re-ingest RAG | `ingest_excel_faults.py`, `ingest_rag_chunks.py`, `ingest_reference_json.py`; use isolated DB for tests. |
| Change guide logic | `visual_guide_service.py`, `visual_transport.py`; update Unity DTO/resolver tests. |
| Change portal UI | `web/index.html`, `web/script.js`, `web/assets`; run relevant browser QA and theme generation. |
| Diagnose Quest | `/health`, `/usb/bridge/status`, `/quest-gateway/status`, `/visual/session`, `/visual/events`, backend logs. |

## Open questions

1. Which production device-auth model and backend/APK hashes were last validated together?
2. What is the approved signing, deployment, rollback and secrets-vault process?
3. Which development/staging/production environments exist and how is data segregated?
4. Which CV/model bundles are formally production-supported?
5. Which endpoints are public, loopback-only, device-authenticated or role-authenticated in the deployed middleware/proxy topology?
