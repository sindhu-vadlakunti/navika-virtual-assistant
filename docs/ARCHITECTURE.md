# 3D ASR RAG Backend — Architecture & Development Flow

This document explains **how the backend is built** (system architecture, module
responsibilities, runtime data flow) from the developer's side. It's the
counterpart to the Unity/Quest client's own `ARCHITECTURE.md` — that repo
covers the AR/VR app; this one covers the AI server it talks to over HTTP.

## 1. What This Backend Is

This is the **AI/RAG server** that powers the web interface, the RadarAssist
Unity/Quest client, and (via a text-only endpoint) the Dograh voice agent.
It runs on local infrastructure — language understanding, retrieval, and
answer generation are local processes with no cloud LLM call anywhere in the
pipeline. Speech synthesis runs fully in-process: English uses the exact
Windows OneCore Heera voice, while Hindi/Hinglish uses the locally cached
AI4Bharat Indic Parler-TTS model with the fixed Rani conversational profile.
There is no network call at request time and no alternate voice fallback. Speech recognition
runs directly in-process through cached **faster-whisper** weights,
with offline mode and local-only model loading enforced, so there is no STT
service dependency.

The server is the **single source of truth**: all three clients (web, AR/VR,
Dograh) are thin front ends over the same FastAPI backend, the same
knowledge base, and the same fault-matching logic.

## 2. Tech Stack

| Layer | Technology | Why this one |
|---|---|---|
| API Server | **FastAPI** + Uvicorn (Python) | Async-capable, typed request/response models via Pydantic, minimal boilerplate for a REST surface this size |
| LLM Inference | **Ollama**, running `qwen2.5-14b-radar` (a domain-adapted Qwen2.5-14B) | Local inference server with a simple HTTP API — no cloud LLM call anywhere in the pipeline; the model is prompted/tuned toward radar maintenance phrasing and procedural answer formatting |
| Embeddings | **sentence-transformers**, `BAAI/bge-base-en-v1.5` | Strong general-purpose English embedding model; same model used at ingestion time and query time (a hard requirement — vectors from different models aren't comparable) |
| Retrieval | **ChromaDB + exact cosine + local BM25-style lexical index** | ChromaDB persists embeddings; startup creates a cleaned, deduplicated in-memory corpus and lexical index. Queries fuse semantic and lexical candidates, then apply subsystem consistency, authority/intent boosts, near-duplicate removal, source diversity, and relevance refusal. |
| Speech-to-Text | **Trelis/whisper-hinglish-preview** (Whisper-large-v3 fine-tuned for Hindi-English code-switching), converted to CTranslate2, in-process on CUDA | Fully offline with local-only model loading; replaces stock faster-whisper-small, which could not transcribe this app's actual Hinglish speech at all in testing (turned "FSU antenna kharab ho gaya hai" into unrelated word salad); Hindi/English/mixed speech auto-detection; `DOMAIN_TRANSCRIPT_FIXES` regex cleanup (not a decoding prompt -- see below) biases toward domain acronyms |
| Text-to-Speech | **Microsoft Heera** via Windows OneCore for English; **AI4Bharat Indic Parler-TTS Rani** on CUDA for Hindi/Hinglish | Strict offline language routing with no alternate voices. Romanized Hindi/Hinglish is converted to Devanagari before Rani synthesis; both outputs are encoded to MP3 and cached. The two supplied files under `Desktop/voice_samples` are listening references, not loadable model weights. |
| Auth | **bcrypt** password hashing + custom role-based access control | No external auth provider needed for a small, admin-provisioned account set; bcrypt specifically because the system originally stored plaintext passwords and needed an in-place, zero-downtime migration path |
| Data Storage | Flat JSON files (`users.json`, `logbook.json`, `documents.json`, `fault_data.json`) | Appropriate at this scale (a few hundred logbook entries, a handful of accounts) — no database server to operate; each file is owned by exactly one module |

## 3. Project Layout

```
3d_asr_agent_rag/
  backend/                  All Python modules — entry point: rag_server.py
    rag_server.py             FastAPI app, routes, request/response models
    auth.py                    Login, admin credential checks, password hashing
    fault_router.py            Deterministic known-fault matching
    retrieval.py                Vector search over the knowledge base
    generation.py               Prompting + calling the LLM, output validation
    stt_module.py                Offline in-process faster-whisper speech-to-text
    tts_module.py                Strict Heera English + Indic Parler Rani Hindi TTS, MP3 encoding, and audio caching
    warm_tts_cache.py            Resumable pre-generation of deterministic fault-answer audio
    hindi_transliteration.py     Devanagari transliteration for Hindi/Hinglish TTS (LLM-based, curated word-list fallback)
    language_detect.py           English vs. Hindi vs. Hinglish detection + translation
    query_correction.py          Typo correction before retrieval
    logbook.py                   Maintenance logbook CRUD + auto-fill
    documents.py                 Uploaded reference document management
    reference_gallery.py         Diagram/photo gallery, safety/tools/specs data
    subsystem_walkthrough.py     Per-subsystem structured reference data
    ingest_excel_faults.py       Builds fault_data.json + vector DB from the Excel sheet
    ingest_reference_json.py     Adds subsystem/spec JSON data into the vector DB
    cleanup_low_value_chunks.py  Removes low-information chunks from the vector DB
    translate_fixed_answers.py   One-time batch translation of fixed answers to Hindi
  data/                      users.json, logbook.json, fault_data.json, vector_db/, Processed_Dataset/
  web/                       index.html, script.js (browser client)
  media/                     uploaded_documents/, logbook_videos/, tts_cache/
  docs/                      This file, project documentation, PDFs
```

## 4. Runtime Architecture (Module Components)

```mermaid
flowchart TB
    subgraph Clients
        WebUI["Web Client"]
        Quest["RadarAssist\n(Unity/Quest)"]
    end

    subgraph API["rag_server.py — FastAPI app"]
        Routes["Routes:\n/login /ask /ask_audio /rag/query\n/logbook/* /documents/*\n/reference/* /admin/*"]
    end

    subgraph Auth["Access Control"]
        AuthMod["auth.py"]
    end

    subgraph Understand["Language Understanding"]
        LangDetect["language_detect.py"]
        QueryCorrect["query_correction.py"]
    end

    subgraph Answer["Answer Path"]
        FaultRouter["fault_router.py\n(deterministic)"]
        Retrieval["retrieval.py\n(vector search)"]
        Generation["generation.py\n(LLM call + validation)"]
    end

    subgraph Speech["Speech I/O"]
        STT["stt_module.py\n(offline faster-whisper)"]
        TTS["tts_module.py\n(Heera + offline Rani)"]
    end

    subgraph Data["Data Modules"]
        Logbook["logbook.py"]
        Documents["documents.py"]
        RefGallery["reference_gallery.py"]
        Subsystems["subsystem_walkthrough.py"]
    end

    WebUI --> Routes
    Quest --> Routes
    Routes --> AuthMod
    Routes -- "text or audio question" --> STT
    STT --> LangDetect
    LangDetect --> QueryCorrect
    QueryCorrect --> FaultRouter
    FaultRouter -- "no match" --> Retrieval
    Retrieval --> Generation
    FaultRouter -- "match" --> Logbook
    Generation --> TTS
    FaultRouter --> TTS
    Routes --> Documents
    Routes --> RefGallery
    Routes --> Subsystems
```

### Module responsibilities

| Module | Responsibility |
|---|---|
| **`rag_server.py`** | The only entry point. Defines every route, request/response schema, wires the other modules together, and owns the static file mounts (scoped to specific public folders, not the whole project directory). Also runs an Ollama warm-up call at startup, before "ready to serve" is logged. |
| **`auth.py`** | Verifies login credentials (bcrypt), enforces per-username lockout after repeated failures, and exposes the shared `verify_admin_credentials()` that every admin-gated action (documents, logbook) calls into — one hashing/lockout implementation, not three. |
| **`fault_router.py`** | The deterministic path: matches a question against ~200 curated faults via exact-phrase check → keyword rules (typo-tolerant) → subsystem disambiguation → semantic-similarity fallback confirmed by an LLM intent check. Never calls the generative model for the answer text itself — that's what guarantees identical output for a known fault regardless of phrasing. |
| **`retrieval.py`** | Loads Chroma embeddings into a cleaned in-memory corpus, removes low-value and duplicate rows without rewriting the DB, builds a BM25-style lexical index, fuses lexical and exact-cosine candidates, applies subsystem/intent/authority controls, and returns up to eight grounded chunks. Earlier pages are added only for genuine procedural questions. |
| **`generation.py`** | Builds the grounded prompt, calls Ollama, and validates the output — every response (English or Hindi) is checked for non-Latin script corruption and retried before falling back to a safe static message. |
| **`language_detect.py`** | Decides English vs. Hindi/Hinglish via script detection + a marker-word list, and translates Hindi questions to English for routing purposes only (generation still sees the original phrasing). |
| **`query_correction.py`** | Fixes obvious typos before retrieval, using a reference list of valid domain acronyms pulled from `fault_data.json` so it can distinguish a garbled acronym from an unfamiliar-but-real one. |
| **`stt_module.py` / `tts_module.py`** | Speech input uses an offline in-process Whisper fine-tune for Hindi-English code-switching. Speech output uses only OneCore Heera for English and local Indic Parler Rani for Hindi/Hinglish. Neither path requires a network service. TTS caches synthesized audio by (voice, exact text) hash. |
| **`logbook.py`** | Auto-creates a logbook entry the moment a fault is matched (defect, cause, action pre-filled from data already on hand), and handles the later acknowledge call that records resolution. |
| **`documents.py` / `reference_gallery.py` / `subsystem_walkthrough.py`** | Serve the document library, the diagram/photo gallery, and per-subsystem structured data respectively — all read-only for technicians, admin-gated for uploads/edits. |

## 5. Main Runtime Flow (Sequence)

```mermaid
sequenceDiagram
    actor Tech as Technician
    participant Client as Web / Quest Client
    participant Server as rag_server.py
    participant Lang as language_detect.py
    participant Router as fault_router.py
    participant Retr as retrieval.py
    participant Gen as generation.py
    participant TTS as tts_module.py
    participant LB as logbook.py

    Tech->>Client: Ask a question (voice or text)
    Client->>Server: POST /ask or /ask_audio
    Server->>Lang: detect_language(question)
    Lang-->>Server: "en", "hi", or "hinglish" (+ translated routing text if not en)
    Server->>Router: match(routing_text)
    alt Known fault matched
        Router-->>Server: fixed answer + animation_trigger
        Server->>LB: auto_log_fault(...)
        LB-->>Server: logbook_ser
    else No fault match
        Server->>Retr: retrieve(routing_text)
        Retr-->>Server: top-8 grounded chunks
        Server->>Gen: generate_answer(question, chunks, language)
        Gen-->>Server: validated answer text
    end
    Server->>TTS: text_to_speech_base64(answer, language)
    TTS-->>Server: base64 MP3
    Server-->>Client: {response, animation_trigger, audio_base64, logbook_ser}
    Client-->>Tech: Displays text, plays audio, (Quest) plays 3D animation
```

## 6. Web UI (Browser Client)

The web client (`web/index.html` + `web/script.js`) is a single-page app with **no framework and no build step** — plain HTML/CSS/JavaScript, served directly by `rag_server.py`. One ~1,450-line script drives every screen. This is a deliberate choice at this scale: a fixed, known set of screens, no routing library, no component framework — just DOM element references (`document.getElementById`) captured once at load and manipulated directly.

### 6.1 Screen Architecture

Every screen exists in the DOM at all times; only one is visible, toggled via `showScreen()` setting `style.display` on whichever screen container is active. There is no client-side router and no URL change between screens — navigation is pure in-memory state.

```mermaid
flowchart TD
    Loading["Loading Screen\n(health check)"] --> RoleSelect["Role Select\n(Admin / User)"]
    RoleSelect --> Login["Login"]
    Login -- "success" --> Hub["Hub"]
    Login -- "failure" --> Login
    Hub --> Assistant["Assistant\n(chat + voice)"]
    Hub --> Logbook["Logbook"]
    Hub --> Documents["Documents"]
    Hub --> Reference["Technical Reference\n(Gallery / Safety / Tools / Specs tabs)"]
    Hub --> Subsystems["Subsystem Walkthrough"]
    Hub -- "admin role only" --> Admin["Admin Panel\n(user management)"]
    Assistant --> Hub
    Logbook --> Hub
    Documents --> Hub
    Reference --> Hub
    Subsystems --> Hub
    Admin --> Hub
    Hub -- "Logout" --> RoleSelect
```

### 6.2 Client-Side State

There is no session token — the UI mirrors the backend's own per-request credential design:

- `currentUser = { username, password, role }` — held **only in memory** (a plain JS variable, never written to `localStorage`/cookies), set once at login and re-sent as `admin_username`/`admin_password` on every subsequent admin-gated request (add/delete user, edit logbook, upload/delete document). If the tab is closed, it's gone — there's nothing to steal from storage because nothing is stored.
- `selectedLoginRole` — which login path (Admin vs. User) was picked on the role-select screen; sent as `expected_role` so the backend can reject a technician account attempting the admin path even with correct credentials.
- Per-screen caches, populated lazily and only fetched again when explicitly reloaded: `logbookEntriesCache`, `safetyDataCache`, `toolsDataCache`, `galleryCurrentImages`, `currentSubsystemData`. The Reference screen's four tabs (Gallery/Safety/Tools/Specs) each load their data once, on first visit to that tab (`refDataLoaded` tracks this), not on every tab switch.
- Theme (dark/light) is the one piece of state persisted client-side, in `localStorage`, and deliberately **defaults to dark rather than following OS preference** — existing users have only ever seen the dark theme and shouldn't be silently switched on their next visit.

### 6.3 Assistant (Chat) Flow — UI Side

```mermaid
sequenceDiagram
    actor Tech as Technician
    participant UI as script.js
    participant API as Backend

    Tech->>UI: Type question / click Mic
    alt Voice input
        UI->>UI: MediaRecorder captures audio,\npicks best supported mime type
        UI->>API: POST /ask_audio (multipart)
    else Text input
        UI->>API: POST /ask (JSON)
    end
    API-->>UI: {response, animation_trigger, audio_base64, logbook_ser}
    UI->>UI: addBotMessage() — render text,\nauto-play audio_base64 via <audio> data URI
    opt logbook_ser present
        UI->>Tech: Show "RESOLVED / NOT RESOLVED" buttons
        Tech->>UI: Click one
        UI->>API: POST /logbook/acknowledge (multipart,\nundertaken_by auto-filled from currentUser)
        API-->>UI: success/failure message
    end
```

Voice recording (`toggleRecording()`) picks the first browser-supported MIME type from a candidate list (`audio/webm;codecs=opus` → `audio/webm` → `audio/mp4` → `audio/ogg;codecs=opus`), since Safari and Chrome don't agree on what `MediaRecorder` can encode, and names the uploaded file to match (`.webm`/`.m4a`/`.ogg`) so the backend's STT module gets a correctly-typed file.

### 6.4 Notable UI Design Decisions

- **No component framework.** Screen-swapping via `display: none/flex` and direct `getElementById` references is enough for a fixed set of ~9 screens with no nested routing — introducing React/Vue-style state management would be solving a problem this app doesn't have.
- **Credentials never touch persistent storage.** Deliberately kept in a plain JS variable rather than `localStorage`/`sessionStorage` — there's no token to protect, but persisting a plaintext password client-side would itself be a new risk the current design avoids entirely.
- **Chat message list is append-only DOM**, not a virtual-DOM diff — appropriate given a maintenance session is a handful to a few dozen messages, not a high-frequency stream.
- **Debounced search** (250ms) on the reference gallery search box, to avoid firing a network request on every keystroke.
- **Lightbox keyboard navigation** (`Escape`/`ArrowLeft`/`ArrowRight`) reuses the same `galleryCurrentImages` array whether the images came from the gallery tab or a subsystem walkthrough's filmstrip — one lightbox implementation, two entry points.

## 7. Fault Matching Algorithm (Deep Dive)

`fault_router.py` is the most heavily-iterated piece of logic in the system, because it has to satisfy two competing requirements: catch the many ways a technician might phrase a known fault, while never confidently returning the *wrong* fault. It runs as an ordered sequence of passes, each one only running if the previous one didn't resolve the question:

```mermaid
flowchart TD
    Q["Normalized question"] --> Exact{"Exact match to a fault's\nname or example phrasing?"}
    Exact -- "yes" --> R1["Return immediately —\nno ambiguity to resolve"]
    Exact -- "no" --> KW{"Matches any fault's\nkeyword rule(s)?"}
    KW -- "no" --> Sem{"Semantic similarity\n≥ 0.86 to a fault?"}
    Sem -- "no" --> RAG["Fall through to\ngeneral retrieval"]
    Sem -- "yes" --> LLM2["LLM intent check\n(full prompt, no fast path)"]
    LLM2 -- "confirmed" --> R2["Return matched fault"]
    LLM2 -- "rejected" --> RAG
    KW -- "yes (1+ candidates)" --> Pref["Prefer exact full-phrase\nkeyword over generic '+' combo"]
    Pref --> SubCheck{"Does question name a\nsubsystem explicitly?"}
    SubCheck -- "named subsystem has\na matching candidate" --> Narrow["Narrow to that\nsubsystem's candidate(s)"]
    SubCheck -- "named subsystem has\nNO matching candidate" --> Discard["Discard all candidates —\ndon't confidently return the\nwrong subsystem's answer"]
    Discard --> RAG
    SubCheck -- "no subsystem named" --> AsIs["Keep candidates as-is"]
    Narrow --> LLM1["LLM intent check\n(fast-path shortcut first)"]
    AsIs --> LLM1
    LLM1 -- "confirmed" --> R3["Return matched fault"]
    LLM1 -- "rejected, try next candidate" --> LLM1
```

**Why keyword-first, not semantic-first**: an earlier, semantic-only version of this router was removed because it produced confident false positives — a question asking what an abbreviation stood for matched an unrelated repair procedure at over 75% similarity, purely because both texts shared radar jargon. Semantic matching is now only a fallback, gated by a high similarity threshold (`SEMANTIC_SIMILARITY_THRESHOLD = 0.86`) *and* an LLM confirmation before it's trusted.

**Typo tolerance**: keyword matching allows a single-character edit (insert/delete/substitute/transposition) per word, but only for words 5+ letters long — short words like "FSU" vs "PSU" require an exact match, since fuzzy tolerance on short tokens risks false positives.

**Two different intent-check code paths**: `_has_fast_procedure_intent()` is a cheap, deterministic check (does the question start with an info-only prefix like "what is"/"where is"; does it contain an obvious action word like "fix"/"replace"/"broken") that resolves most questions without an LLM call at all. Only when that fast check is inconclusive does it fall back to an actual Ollama call with a YES/NO intent-classification prompt.

## 8. Retrieval Pipeline (Deep Dive)

The current pipeline is: clean and exact-deduplicate the persisted rows in memory; normalize source metadata; build an exact-cosine index and a BM25-style lexical index; retrieve 80 candidates from each; fuse and intent-rerank them; enforce named-subsystem consistency; remove cross-source near-duplicates; reserve safety evidence for safety questions; apply a relevance threshold; and return at most eight chunks. Preceding pages are fetched only for procedural requests. The persisted Chroma database is not destructively rewritten by this runtime cleanup.

The notes below describe the earlier vector-only design and are retained as failure history; they are superseded by the current pipeline above.

`retrieval.py` widens, filters, and augments the raw similarity search results before they ever reach the LLM — this exists because three concrete failure modes were observed in early testing:

| Problem observed | Fix applied |
|---|---|
| The same procedure exists near-verbatim in multiple manuals (Technical Manual, Comp Maint Schedule, User Handbook), so a narrow top-6 result set was often 3 near-duplicate chunks from different files | **Source-diversity cap**: at most `MAX_PER_SOURCE = 2` chunks kept per source document after ranking |
| The first page of a procedure uses generic language ("turn off", "open door") that scores *lower* in similarity than later, jargon-dense pages — so the model would see steps 8–22 but miss steps 1–7 | **Preceding-page fetch**: for any retrieved chunk whose earliest visible step number is > 1, the immediately preceding page is fetched directly by metadata lookup and prepended to the context |
| Pages from test reports, drawings, and annexures share enough radar vocabulary to consume result slots without containing any procedure content | **Wider candidate pool** (`TOP_K = 12`) before filtering, so there's room to discard noise without losing the real content |
| A ~13k-chunk knowledge base included near-empty slide-title fragments (some as short as 15 characters, e.g. just a classification marking and slide number) that scored deceptively high on short, keyword-repetitive queries, crowding out substantive content | **Corpus cleanup**: chunks matching a specific low-information pattern were identified and removed from the vector database entirely (`cleanup_low_value_chunks.py`) |

Final pipeline order: raw top-`TOP_K` search → source-diversity filter → preceding-page augmentation (prepended) → final cap at `MAX_FINAL = 8` chunks sent to the LLM.

**Why exact search, not ChromaDB's default HNSW index**: confirmed in testing that a chunk with cosine distance 0.28 to a real query never appeared in the approximate index's results, which were all ≥0.34. At ~12k chunks × 768 dimensions (~38MB), loading everything into memory and computing exact cosine similarity via a single matrix multiply is fast enough that there's no accuracy/speed tradeoff to make.

## 9. Multilingual Handling (Deep Dive)

Two separate problems had to be solved independently — conflating them was an early source of bugs:

1. **Routing needs English.** Fault matching and retrieval embeddings are English-only (`bge-base-en-v1.5` isn't properly multilingual), so a Hindi/Hinglish question is translated to English *purely for routing purposes* before it reaches `fault_router.py` or `retrieval.py`.
2. **Generation needs the original phrasing.** Showing the LLM an English-translated question tends to make it answer in English even with an explicit "respond in Hindi" instruction — the visible question language dominates the model's behavior. So generation is shown the technician's *original* Hindi/Hinglish phrasing, not the translation.

**Language detection** (`language_detect.py`) returns one of three values, using signals checked cheaply and locally (no LLM call): `hi` for Devanagari-only text, `hinglish` for mixed Devanagari+Latin text or Roman-script text containing common Hindi function words ("hai", "kaise", "kharab", etc.), and `en` otherwise — with an explicit-request carve-out (`\bhindi\b`) that forces `hi` for English-phrased requests like "explain this in Hindi."

**Output validation applies regardless of detected language.** `generation.py`'s script-corruption check (Devanagari/Hangul/CJK/Telugu/Arabic/Cyrillic detection) and retry-then-fallback behavior runs on every response, not just ones routed as Hindi/Hinglish — because an English-routed question can still trigger a non-Latin-script reply, and the display client (Quest/web) can't render those scripts regardless of why they appeared. This is also why both the `hi` and `hinglish` generation prompts (`generation.py`'s `HINDI_INSTRUCTION` / `HINGLISH_INSTRUCTION`) explicitly require Romanized output, not Devanagari.

**TTS pronunciation still needs the transliteration workaround.** Raw Romanized Hindi/Hinglish is mispronounced using English letter-reading rules. The latency-sensitive Rani path therefore uses `transliterate_for_speech_fast()`, a deterministic curated conversion that takes effectively zero seconds and preserves technical English terms and acronyms. The older LLM-assisted transliterator remains available for offline quality experiments but is not called during live TTS.

## 10. Speech Interface (Deep Dive)

**STT** (`stt_module.py`) loads a cached CTranslate2 conversion of `Trelis/whisper-hinglish-preview` (Whisper-large-v3 fine-tuned for Hindi-English code-switching) directly in-process on the first audio request, from `media/stt_models/whisper-hinglish-preview-ct2/`. To rebuild that directory: download the HF model's files (safetensors + config/tokenizer files) into a local folder, then run `ct2-transformers-converter`/`python -m ctranslate2.converters.transformers --model <local_folder> --output_dir media/stt_models/whisper-hinglish-preview-ct2 --quantization float16 --copy_files preprocessor_config.json tokenizer_config.json vocab.json merges.txt normalizer.json added_tokens.json special_tokens_map.json`. If that fails with `TypeError: ...__init__() got an unexpected keyword argument 'dtype'`, it's a version mismatch between the installed `ctranslate2` and `transformers` packages (the converter passes `dtype`, older `transformers` only accepts `torch_dtype`) -- monkey-patch `ctranslate2.converters.transformers.TransformersConverter.load_model` to rename that kwarg before calling the real converter, rather than changing installed package versions. `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, and `local_files_only=True` prevent network model downloads. Whisper auto-detects Hindi/English/mixed speech.

**Required extra step after every rebuild: `python scripts/build_stt_tokenizer.py`.** The `--copy_files` list above copies only the legacy slow-tokenizer files -- `ct2-transformers-converter` never generates the single fast-tokenizer file `tokenizer.json` that `faster-whisper`'s `WhisperModel` actually loads. When `tokenizer.json` is absent, `ctranslate2.models.Whisper.__init__` silently falls back to `tokenizers.Tokenizer.from_pretrained("openai/whisper-tiny")` -- a Hugging Face Hub call that `HF_HUB_OFFLINE=1` correctly refuses, surfacing as `Could not load cached offline Whisper model ... LocalEntryNotFoundError`, indistinguishable at a glance from a genuinely missing/corrupt model. (This is why STT can silently work during development on a machine that has ever been online -- the hub call succeeds and caches quietly -- and then fail outright the moment it runs somewhere truly offline.) `scripts/build_stt_tokenizer.py` builds `tokenizer.json` locally, purely from the `vocab.json`/`merges.txt`/`added_tokens.json`/`special_tokens_map.json` already copied into the model directory -- Whisper's BPE vocabulary is identical across every checkpoint size and fine-tune, so this needs no network access and produces a byte-for-byte equivalent to what the stock checkpoint would provide. Re-run it any time the model directory is rebuilt or `tokenizer.json` goes missing; the media/ bundle distributed to new workstations (Step 4 of setup) should include it going forward so this doesn't need to be regenerated on every machine.

**Prompt conditioning is disabled for this model** (`STT_USE_DOMAIN_PROMPT` defaults to `"0"`). Testing found the Trelis fine-tune enters a degenerate repetition-loop hallucination when given *any* prompt-style conditioning -- the radar-acronym `initial_prompt`, a natural-sentence rephrasing of it, the `hotwords` parameter instead, even combined with `repetition_penalty`/`no_repeat_ngram_size` safety nets -- every variant produced garbage (one hallucinated unrelated German words) on audio that transcribes correctly with no prompt at all. `DOMAIN_TRANSCRIPT_FIXES` (regex cleanup after transcription, not decoder conditioning) is the fallback for acronym accuracy instead, and picked up a new entry for this model's specific "FSU" -> "if issue" mishearing. Re-enable `STT_USE_DOMAIN_PROMPT` only if `STT_MODEL` is pointed back at a stock Whisper checkpoint.

**TTS** (`tts_module.py`) has two fixed language routes and deliberately no voice fallback. English uses only the OneCore token `Microsoft Heera - English (India)` through Windows SAPI (COM). OneCore voices are not visible through classic SAPI enumeration, so `_get_onecore_token()` reads the OneCore registry category directly. Heera requires the English (India) Text-to-speech Windows component and a sign-out/sign-in after installation.

Hindi and Hinglish use only the locally cached `ai4bharat/indic-parler-tts` checkpoint on `cuda:0`, loaded in BF16 with a fixed Rani conversational description. The incompatible T5 encoder and DAC audio encoder use eager attention, while Parler's expensive autoregressive decoder uses PyTorch SDPA. `local_files_only=True`, `HF_HUB_OFFLINE=1`, and `TRANSFORMERS_OFFLINE=1` prevent runtime downloads. Rani is loaded synchronously before the server reports readiness or binds the UI port. Startup therefore pays the roughly 41-second GPU load once, but no accepted request can accidentally arrive halfway through preload. Per-chunk audio-token bounds prevent short prompts from running to the checkpoint's default ~30-second ceiling.

Rani remains autoregressive, so the browser sends `defer_audio=true`. `/ask` and `/ask_audio` wait only until the first playable MP3 chunk exists, then return the complete grounded text and that first audio together with an unguessable `audio_job_id`. The page starts playback immediately and polls `GET /tts/jobs/{job_id}?after=<chunk-index>` for every remaining sentence. No summary or answer truncation is used. In a real warm-model test, “PCR kya hai” returned all 368 text characters plus a non-empty first audio chunk together in 10.03 seconds; five additional chunks streamed afterward, for six complete chunks with no error. Old Unity clients remain compatible because synchronized streaming is opt-in; without it, the endpoints retain inline `audio_base64` behavior.

The supplied files `microsoft_english_heera.mp3` and `hi_rani_conversational.wav` are reference recordings, not executable voice-model checkpoints. The implementation selects the matching installed Heera engine and cached Indic Parler Rani profile; it does not attempt voice cloning from those files. English answers bypass transliteration and are spoken directly by Heera.

Output is cached on disk by a hash of normalization version, canonical language, strict backend identity, and exact text. `warm_tts_cache.py` pre-generates Heera-English audio for all 203 deterministic faults and can resume safely with `--start`/`--limit`. English fixed-fault request handling performs a cached-only lookup and never starts a TTS engine. Hindi/Hinglish batch generation is intentionally disabled: fixed faults and general RAG answers both use live synchronized Rani streaming while the question is answered. `/health` reports English fixed-audio coverage and identifies Hindi as `live_rani_streaming`; `warm_tts_cache.py --status` checks the English cache while the server is stopped.

## 11. Knowledge Base Ingestion Pipeline (Deep Dive)

Three scripts build and maintain the knowledge base, each independently re-runnable and idempotent (safe to run again without duplicating existing entries):

- **`ingest_excel_faults.py`** — reads the consolidated fault spreadsheet and produces two outputs: `fault_data.json` (every row with a defined remedy becomes a curated fault, with auto-generated keyword rules — full name as an exact phrase, subsystem + first content word, first two content words, subsystem + acronym, etc.), and a set of vector-DB chunks (subsystem description, safety warnings, tools required per row) for general search.
- **`ingest_reference_json.py`** — embeds structured subsystem/specification JSON data (per-subsystem `data.json`, `system_specifications.json`) into the same vector database, using a recursive flattening scheme: a scalar field becomes one chunk (`"key: value"`); a list becomes one chunk per item (`"key #1:"`, `"key #2:"`); a dict is recursed into its own children if anything in its subtree is a list, otherwise dumped as a single combined chunk. Skips any source file that already has any existing coverage, so it only ever fills genuine gaps rather than risking a second, differently-shaped copy of something already ingested.
- **`cleanup_low_value_chunks.py`** — identifies and removes chunks that are near-empty (a specific length + classification-marker pattern matching slide-title-only fragments) from the vector database.

All three write directly to the ChromaDB files on disk — because the running server loads the full embedding set into memory once at startup, any of these scripts must be run while the server is stopped (its process holds the index files open), and the server must be restarted afterward to pick up the changes.

## 12. Security Model

- **Credentials**: bcrypt-hashed (`bcrypt.hashpw` / `bcrypt.checkpw`), never stored or compared in plaintext. A migration function runs at import time, re-hashing any legacy plaintext entry found on disk in place — existing accounts keep working with their existing password.
- **Lockout**: a shared, in-memory, per-username lockout (`auth._authenticate`) applies to `/login` *and* every admin-credentialed action — 5 failed attempts within a 15-minute window blocks further attempts on that username without even checking the password. Process-local, resets on restart.
- **Authorization**: role-based (`admin` / `user`), stored per account. The login screen's Admin/User path selection isn't cosmetic — if the account's actual role doesn't match the path chosen, login is rejected even with correct credentials. Every admin-gated mutation (accounts, documents, logbook) independently re-verifies admin credentials on that specific request via the shared `verify_admin_credentials()` — no session token that could be intercepted and replayed.
- **File exposure**: `rag_server.py` mounts only specific public directories (`media/uploaded_documents`, `media/logbook_videos`, `data/Processed_Dataset`, plus two individual public files) — never the project root, which also holds `users.json`, `logbook.json`, and the source code.
- **Offline enforcement**: `HF_HUB_OFFLINE=1` / `TRANSFORMERS_OFFLINE=1` are set unconditionally, and Whisper is loaded with `local_files_only=True`. Embeddings, STT, LLM generation, and TTS all run locally without cloud calls or separate speech services.
- **Upload handling**: document uploads are restricted to an explicit file-extension allow-list, empty uploads rejected, and every stored file renamed to a server-generated id+timestamp — never the uploader's original filename.



## 13. Configuration Reference

| Variable | Default | Purpose |
|---|---|---|
| `RADAR_VECTOR_DB_PATH` | `data/vector_db` | Where the ChromaDB collection lives |
| `RAG_SERVER_LOG_PATH` | `<project root>/media/logs/rag_server.log` | Server log file location |
| `STT_MODEL` | `media/stt_models/whisper-hinglish-preview-ct2` (local path) | Cached faster-whisper model name or local CTranslate2 model path |
| `STT_USE_DOMAIN_PROMPT` | `0` | Set to `1` only when `STT_MODEL` is a stock Whisper checkpoint -- the default Hinglish fine-tune hallucinates when given prompt conditioning (see Section 10) |
| `STT_DEVICE` | `cuda` | Device used for offline transcription |
| `STT_COMPUTE_TYPE` | `float16` | CTranslate2 compute type for Whisper |
TTS voices are intentionally not environment-configurable: English is fixed to `Microsoft Heera - English (India)`, and Hindi/Hinglish is fixed to the offline `ai4bharat/indic-parler-tts` Rani profile on CUDA.

 
## 14. Development Notes

The system was built in layers, each one solving a problem found by testing the previous layer against real questions:

1. **Data pipeline first** — the Excel fault sheet and manual set had to become a structured knowledge base before anything else could work.
2. **Deterministic fault routing**, added specifically because an early semantic-only matching approach produced false positives (unrelated questions matching a fault at high confidence purely on shared radar vocabulary) — replaced with keyword-first matching, semantic similarity only as a fallback, and an LLM intent check before ever trusting a fallback match.
3. **Retrieval tuning**, driven by three concrete failure modes found in testing: duplicate content across manuals crowding out useful results, procedures missing their own first step, and low-information noise (test reports, slide-title fragments) outranking real content.
4. **Multilingual support**, requiring two separate fixes — routing needs an English translation, but generation needs the original phrasing, or the model answers in English regardless of instruction.
5. **Speech interface**, added once the text pipeline was reliable enough to build voice on top of.
6. **Security and reliability hardening** — credential hashing, login lockout, scoped file serving, and startup warm-up — added as the system moved from prototype toward something reviewable.

## 15. Notable Design Decisions

- **Fault routing never calls the generative model for the answer itself.** This is the single most important design choice in the system — it's what makes ~200 known faults return byte-identical answers regardless of phrasing, which matters both for technician trust and for reliably triggering the correct 3D animation.
- **Exact vector search instead of ChromaDB's default approximate (HNSW) index.** Found in testing that the approximate index could miss the genuinely best-matching chunk; at this corpus size, loading everything into memory and doing brute-force cosine similarity costs no meaningful time and removes the risk entirely.
- **A subsystem-conflict guard in fault matching.** A short fault name (e.g. "Cleaning of Air Filters") can generate a generic keyword match with no subsystem tag, while a longer name for the same kind of fault in a different subsystem doesn't — without a guard, a question naming one subsystem explicitly could silently return a different subsystem's procedure. The router now discards a keyword match if the question names a subsystem the match doesn't belong to, falling through to broader search instead of confidently returning the wrong answer.
- **Generation temperature is 0.** A maintenance assistant that gives a different-sounding answer to the same question each time erodes trust; consistency was prioritized over variety.
- **Script-corruption checking applies to every answer, not just Hindi ones.** Originally only ran for responses already routed as Hindi — but an English-routed question could still trigger a non-Latin-script reply (e.g. one that happens to contain the word "hindi"). The guard, and the retry/fallback behind it, now runs unconditionally.
- **Ollama is warmed up at server startup**, not left to the first real question. Cold-start latency was measured at several seconds on the first LLM call after being idle; moving that cost to startup means no technician's first question of the day pays for it.
- **STT's domain prompt is built dynamically from `fault_data.json`** at load time, rather than a hardcoded acronym list — it stays current automatically as faults are added or edited.
- **TTS output is cached by (voice, format, exact text) hash.** Repeated fixed-fault answers — the most common case — don't get re-synthesized.
- **STT and TTS run in-process and offline.** STT uses a cached CTranslate2 Whisper fine-tune; TTS uses fixed Heera English and cached Indic Parler Rani Hindi/Hinglish, eliminating cloud speech and separate speech-server dependencies.
- **TTS selection is strict by language.** English cannot fall through to Rani, Hindi/Hinglish cannot fall through to Heera, and unsupported language codes raise an error instead of silently selecting another voice.
- **Passwords are bcrypt-hashed with an automatic, in-place migration.** The system originally stored plaintext credentials; the migration runs once at import time, re-hashing any legacy entry in place, so existing accounts keep working without a manual reset step.
- **Static file serving is scoped to specific public folders**, not the project root — the same directory that holds `users.json` and `logbook.json` is never reachable by any route, regardless of whether someone could guess a filename.

## 16. Where to Look Next

- Fault-matching logic: `backend/fault_router.py`
- Retrieval tuning and the reasoning behind each fix: `backend/retrieval.py`
- Prompting and output validation: `backend/generation.py`
- Full route surface and request/response contracts: `backend/rag_server.py`
- Credential handling and admin authorization: `backend/auth.py`
- Knowledge base ingestion: `backend/ingest_excel_faults.py`, `backend/ingest_reference_json.py`
- Web UI screens, state, and the chat/voice flow: `web/script.js`
