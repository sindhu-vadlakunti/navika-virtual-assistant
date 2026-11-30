# NAVIKA — 3D ASR Virtual Assistant

**NAVIKA** is a 100 % offline, multilingual maintenance assistant for the 3D Air Surveillance Radar.  
It combines a FastAPI backend, local RAG knowledge base, Ollama language model, in-process speech models (English + Hindi/Hinglish), a browser interface, interactive 3D subsystem models, camera-based action validation, and a wired Meta Quest AR/VR integration.

> **Deployment model:** All AI inference (language model, speech, retrieval, computer vision) runs locally — no internet connection is required at runtime.

---

## Project Layout

| Path | Purpose |
| --- | --- |
| `backend/` | FastAPI server, RAG pipeline, speech modules, validation, ingestion scripts, and tests |
| `data/` | Fault catalogue, subsystem specifications, processed knowledge images, and vector database |
| `media/` | AI model weights (not in Git — see §5), uploaded documents, TTS cache, and logs |
| `web/` | Browser frontend (HTML / CSS / Vanilla JS) and built 3D viewer bundle |
| `screen_copy_web/` | Quest cast viewer (`cast/`) and local USB gateway (Node.js); see [docs/QUEST_CAST.md](docs/QUEST_CAST.md) |
| `3D ASR 3D Models/` | glTF binary (.glb) subsystem models (one self-contained file per subsystem) |
| `Subsystem Logo/` | Subsystem card artwork |
| `evaluation/` | Reproducible evaluation dataset and runner |
| `scripts/` | Setup verification utilities |
| `Tools/` | Windows launchers (C#), PowerShell helpers, and Quest gateway binaries |
| `docs/` | Architecture document, Quest/Unity integration guides, and PDF references |

---

## System Requirements

Install these on every workstation before cloning.

| Requirement | Minimum | Notes |
| --- | --- | --- |
| **OS** | Windows 10 / 11 (64-bit) | Required for Heera TTS and launcher EXEs |
| **GPU** | NVIDIA RTX 3060 (12 GB VRAM) | CUDA 12.x driver must be installed |
| **Python** | 3.13 (64-bit) | Tick *"Add Python to PATH"* during install |
| **Node.js** | LTS v18 or newer | Required for Quest screen-cast gateway |
| **Ollama** | Latest stable | Runs the local 14-B language model |
| **Git** | Any recent version | For cloning; GitHub Desktop is fine |

Download links:
- Python 3.13 → <https://www.python.org/downloads/release/python-3130/>
- Node.js LTS → <https://nodejs.org/>
- Ollama for Windows → <https://ollama.com/download/windows>
- Git for Windows → <https://git-scm.com/>

---

## First-Time Setup (New Workstation)

Follow every step in order. Do not skip the verification step.

### Step 1 — Clone the Repository

Using **GitHub Desktop**:
1. Open GitHub Desktop → **File → Clone Repository**.
2. Select the **URL** tab and paste your Gitea remote URL, e.g. `http://192.168.0.219:3000/your-org/navika-virtual-assistant`.
3. Set the **Local path** to wherever you want the project, e.g. `C:\Users\<you>\Development\navika-virtual-assistant`.
4. Click **Clone** and wait for it to finish.

Using **PowerShell** (alternative):
```powershell
git clone http://192.168.0.219:3000/your-org/navika-virtual-assistant.git
cd navika-virtual-assistant
```

---

### Step 2 — Create the Python Virtual Environment

**Double-click `Setup_NAVIKA.bat`** in the project folder. It finds Python 3.13,
creates `.venv`, installs every pinned dependency, installs the Quest gateway's
Node packages, and finishes by running the verification in §5.

Or do the same by hand in **PowerShell** inside the project folder:

```powershell
# Create an isolated Python 3.13 environment
py -3.13 -m venv .venv

# Upgrade pip
.\.venv\Scripts\python.exe -m pip install --upgrade pip

# Install all pinned dependencies (includes PyTorch with CUDA 12.8)
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

> This will download roughly 8–12 GB of Python packages the first time.  
> Make sure you are on a reliable network connection.

---

### Step 3 — Install Quest Screen-Cast Gateway

```powershell
cd screen_copy_web
npm.cmd ci
cd ..\..
```

---

### Step 4 — Place the AI Model Packages

The AI model weights are **not stored in Git** because they are several gigabytes in size.  
Download the `media/` bundle from the shared network drive (ask your team lead for the path) and copy the folders into the project so the structure looks exactly like this:

```
navika-virtual-assistant\
└── media\
    ├── cv_models\
    │   └── navika-yoloworld-poc-v2.pt          ← 313 MB
    ├── huggingface\
    │   ├── bge-base-en-v1.5\                   ← 418 MB
    │   ├── indic-parler-tts\                   ← 3.6 GB
    │   └── flan-t5-large-tokenizer\            ← small
    ├── kokoro_model\
    │   ├── kokoro-v1.0.onnx                    ← 310 MB
    │   └── voices-v1.0.bin                     ← small
    ├── ollama_models\
    │   ├── blobs\                              ← 8.6 GB
    │   └── manifests\
    └── stt_models\
        └── whisper-hinglish-preview-ct2\
            └── model.bin                       ← 2.9 GB
```

---

### Step 5 — Verify the Setup

Run the built-in verification script.  
It checks every required file, Python package, and system executable in one pass:

```powershell
.\.venv\Scripts\python.exe scripts\verify_setup.py
```

Expected output:
```
Setup verification passed.
Project assets, Python imports, Node.js, npm, and Ollama are available.
```

If any item fails, re-read the error message — it will tell you exactly which asset is missing.

---

### Step 6 — Confirm the Ollama Model

Open a **new** PowerShell window and run:

```powershell
$env:OLLAMA_MODELS = (Resolve-Path "media\ollama_models")
ollama list
```

You should see `qwen2.5-14b-radar:latest` in the list.  
If it is missing, confirm that the full `media\ollama_models\blobs\` folder was copied correctly (it should be ≈ 8.6 GB).

---

## Starting NAVIKA

### One-Click Launcher (Recommended)

**Double-click `Start_NAVIKA.exe`** in the project root folder.

The launcher will:
1. Open your default browser immediately to a NAVIKA loading screen — this is a small page the launcher itself serves, so it appears at once instead of leaving the browser with nothing to show while the backend is still starting.
2. Point Ollama at the bundled model directory automatically.
3. Start the Ollama model server in the background.
4. Start the FastAPI Python backend.
5. Wait for the backend health check to pass, updating the loading screen with what it's doing and how long it's taken (may take 3–5 minutes on the first cold start while models load into GPU memory).
6. Redirect that same browser tab to `http://127.0.0.1:8030` once the backend is ready, landing on the NAVIKA login screen.

If NAVIKA is already running, double-clicking the launcher again just opens the browser straight to it — no loading screen needed.

When you are finished, **double-click `Stop_NAVIKA.exe`** to shut everything down cleanly.

> **Tip:** Do not open Ollama Desktop separately while NAVIKA is running — it can interfere with the bundled model directory setting.

---

### Opening the App in the Browser

After the launcher opens the browser, you will see the NAVIKA login screen.  
Use the credentials provisioned by your admin.  
The default admin account is created during first setup — ask your system administrator for login details.

---

## Meta Quest VR / AR Connection (Optional)

1. Put the Meta Quest headset into **Developer Mode** (enable via Meta mobile app → Devices → Developer Mode).
2. Connect the Quest to the laptop using a **USB-C data cable** (not a charge-only cable).
3. Put the headset on and **accept the "Allow USB Debugging" prompt** that appears.
4. In the NAVIKA browser UI, open **Screen Cast**. The built-in Quest Gateway connects the headset and
   handles ADB reverse tunnelling for the Unity app automatically.
5. Select **Start Cast** to show the headset view (single 16:9 view with passthrough and MR content);
   the wearer approves screen sharing ("Entire view") once per session. Recording and screenshots
   are in the same panel. Details, build steps and troubleshooting: [docs/QUEST_CAST.md](docs/QUEST_CAST.md).

---

## Moving NAVIKA to Another PC (Folder Copy)

The whole project folder is portable. Nothing inside it stores the path it
currently sits at: every backend module resolves its files from the project
root (`Path(__file__).parent.parent`), the launchers resolve from their own
location, and path settings in `data/site_settings.json` are stored relative
to the project root. The folder can therefore be copied anywhere, under any
name, on any user account.

Two folders **cannot** be copied, because they hardcode absolute paths of the
machine that built them:

| Folder | Why it can't travel | Fix on the new PC |
| --- | --- | --- |
| `.venv/` | `pyvenv.cfg` records the absolute path of the Python install that created it, and every `Scripts\*.exe` shim embeds the absolute path it was created at | Rebuilt by `Setup_NAVIKA.bat` |
| `node_modules/` | npm records absolute paths and platform-specific binaries | Reinstalled by `Setup_NAVIKA.bat` (`npm ci`) |

**Procedure:**

1. Copy the whole `navika-virtual-assistant` folder to the new PC. Deleting
   `.venv\` and `*\node_modules\` before copying makes it several GB smaller —
   they are rebuilt either way.
2. Install the prerequisites from *System Requirements* on the new PC
   (Python 3.13, Node.js LTS, Ollama, NVIDIA driver).
3. **Double-click `Setup_NAVIKA.bat`** in the copied folder. It detects a
   `.venv` belonging to another machine, asks before removing it, rebuilds it,
   reinstalls dependencies, and verifies the result.
4. **Double-click `Start_NAVIKA.exe`.**

The model weights under `media/` (≈ 15 GB) are ordinary data files with no
absolute paths inside them — copying them across is safe and saves a
re-download.

> Stale C# build output in `Tools/NavikaLauncher/obj/` and `bin/` still
> references the machine it was built on. These are regenerated build
> artefacts, not inputs — `Start_NAVIKA.exe` never reads them. Delete both
> folders before rebuilding the launcher with `dotnet publish` on a new PC.

---

## Configuration Overrides

All paths resolve from the project root automatically.  
Environment variables and superadmin path settings may be given relative to
the project root — they are resolved against it, never against the working
directory of whoever started the server.  
Override individual settings with environment variables if needed:

| Variable | Default | Purpose |
| --- | --- | --- |
| `NAVIKA_LLM_MODEL` | `qwen2.5-14b-radar` | Ollama model name to use |
| `NAVIKA_OLLAMA_URL` | `http://localhost:11434` | Ollama server address |
| `NAVIKA_MAYA_URL` | `http://127.0.0.1:8080` | Local Maya speech service; see [Maya setup](docs/MAYA_TTS.md) |
| `NAVIKA_MAYA_CHECKPOINT` | `maya-research/maya2-native` | Cached Maya checkpoint in Ubuntu |
| `NAVIKA_EMBEDDING_MODEL` | `media/huggingface/bge-base-en-v1.5` | Sentence-transformer model path |
| `NAVIKA_INDIC_PARLER_MODEL` | `media/huggingface/indic-parler-tts` | Hindi TTS model path |
| `NAVIKA_DESCRIPTION_TOKENIZER_MODEL` | `media/huggingface/flan-t5-large-tokenizer` | Tokenizer used by Indic TTS |
| `RADAR_VECTOR_DB_PATH` | `data/vector_db` | ChromaDB collection path |
| `STT_MODEL` | `media/stt_models/whisper-hinglish-preview-ct2` | Faster-Whisper model path |
| `STT_DEVICE` | `cuda` | `cuda` or `cpu` |
| `STT_COMPUTE_TYPE` | `float16` | CTranslate2 compute type |
| `VALIDATION_CV_MODEL` | `media/cv_models/navika-yoloworld-poc-v2.pt` | YOLO-World checkpoint |
| `RAG_SERVER_LOG_PATH` | `media/logs/rag_server.log` | Server log file location |

---

## Rebuilding Optional Frontend Dependencies

The browser's 3D viewer bundles only need rebuilding if you edit `web/subsystem-model-viewer.source.js` (subsystem tour) or `web/radar-map-viewer.source.js` (Radar System Map mast hero + live focus preview):

```powershell
cd web
npm ci
npm run build   # both bundles; or build:subsystem-viewer / build:radar-map-viewer individually
cd ..
```

To rebuild the Quest screen-cast bundle after changing its source:

```powershell
cd screen_copy_web
npm ci
npm run build
cd ..\..
```

Do not copy `node_modules` between machines — always run `npm ci` fresh.

---

## Running the Evaluation Suite

```powershell
# Install dev dependencies (adds pytest)
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Run all unit tests
.\.venv\Scripts\python.exe -m pytest backend evaluation
```

---

## Security Notes

- `data/users.json` is excluded from Git — it contains bcrypt-hashed credentials for this specific deployment. Create a fresh one on each workstation using the admin panel after first login.
- Uploaded documents, logbook videos, and validation evidence are excluded from Git — they are machine-specific runtime data.
- All AI inference is local. No questions, answers, audio, or telemetry leave the machine.

---

## Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Start_NAVIKA.exe` says *"Python 3.13 environment not found"* | `.venv` was not created, or the folder was copied from another PC (a copied `.venv` never works) | Double-click `Setup_NAVIKA.bat` |
| Anything fails right after copying the folder from another PC | Machine-specific `.venv` / `node_modules` came along with the copy | Double-click `Setup_NAVIKA.bat` — see *Moving NAVIKA to Another PC* |
| Launcher waits and then says *"NAVIKA did not become ready within five minutes"* | Model loading or VRAM issue | Check `media\logs\rag_server.log` for the error |
| Browser shows a blank page or connection refused | You opened `http://127.0.0.1:8030` yourself before the launcher's loading screen reached it | Use `Start_NAVIKA.exe` and let its loading screen redirect you once the backend is ready |
| `ollama list` does not show `qwen2.5-14b-radar` | Model blobs missing or wrong path | Re-copy `media\ollama_models` from the shared drive |
| `verify_setup.py` fails with *"missing asset: media/kokoro_model/kokoro-v1.0.onnx"* | `media/` bundle not placed | Follow §4 and copy the model packages |
| Quest gateway shows *"adb_bundle_missing"* | `Tools/quest-gateway/bin/adb.exe` missing | Copy platform-tools bundle from shared drive into `Tools/quest-gateway/bin/` |
| Quest Cast shows an error code | See the troubleshooting table | [docs/QUEST_CAST.md](docs/QUEST_CAST.md) §7 |

---

## Further Reading

| Document | Location |
| --- | --- |
| Backend architecture deep-dive | `docs/ARCHITECTURE.md` |
| Unity / Quest integration guide | `docs/UNITY_META_QUEST_MILESTONE_APK_REQUIREMENTS.md` |
| Subsystem startup procedures | `docs/ALL_SUBSYSTEM_STARTUP_PROCEDURES.md` |
| Validation mode implementation | `docs/UNITY_VALIDATION_MODE_IMPLEMENTATION_GUIDE.md` |
| Oculus subsystem details API | `docs/OCULUS_DIRECT_SUBSYSTEM_DETAILS_API.md` |
