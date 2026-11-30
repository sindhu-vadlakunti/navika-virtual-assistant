# Assistant conversation history

Assistant history is stored in `data/conversations.json`, independently of
`data/logbook.json`. The file is created automatically on first use and excluded
from Git. Include it in workstation data backups. No database migration or new
runtime dependency is required.

Each conversation has a server-issued ID, owner (`user_id`, using the existing
unique username), concise first-query title, creation/update timestamps, and
ordered messages. Messages include their role, text, UTC timestamp, and Assistant
action/context metadata. Assistant replies refer to the original query with
`reply_to`. Audio blobs and temporary TTS job IDs are excluded from saved history;
Listen regenerates speech when a saved answer is reopened.

Queries are saved before generation. A failed/interrupted generation keeps the
query, with no fabricated reply. Reopened chats display a note for queries with
no saved response. Successful turns rehydrate the existing bounded conversation
memory before the next question, so restarting the backend does not lose the
context needed to continue a saved chat. The existing conversation-memory setting
still controls whether context is used for generation.

## API and authorization

All history endpoints require the existing `Authorization: Bearer <token>` session:

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/assistant/conversations` | List the signed-in user's conversations, most recently updated first |
| POST | `/assistant/conversations` | Create an empty conversation; return its server-issued ID |
| GET | `/assistant/conversations/{id}` | Return the owner's conversation and messages |
| DELETE | `/assistant/conversations/{id}` | Permanently remove the owner's conversation and messages; Admin/Super Admin only |

Admin status grants deletion, without granting access to other users' private
conversations. Technician permissions such as `users.manage` or `logbook.write`
do not grant conversation deletion. Unknown, deleted, or another owner's IDs
return 404. Missing/invalid/expired sessions return 401; non-admin deletion returns
403. Conversation ownership always comes from the session, never a request username.

The web Assistant creates a record before sending its first text/voice question,
then sends the ID and bearer token with `/ask` or `/ask_audio`. Authenticated
`/rag/query` uses the same persistence path. Authenticated callers without an ID
receive a newly created conversation ID; supplied IDs must be obtained from the
history API and belong to that caller. Legacy unauthenticated runtime requests
remain ephemeral and use a separate memory namespace, which cannot read or append
to saved account history.

## Interface and operational records

New Conversation immediately opens a fresh saved record. Previous chats remain
in Conversation History, opened from the top History button in a modal drawer.
The main chat uses one centered column with a compact composer; microphone setup
and input selection are available through its settings control.
The history list supports title search, reopening,
refresh, current-chat highlighting, and admin deletion with a native modal styled
using the existing design tokens. Account changes clear presented messages and
invalidate outstanding requests. The active conversation ID is kept per user in
session storage; saved history survives browser closure and re-login on the server.

Logbook presents All records, Maintenance, and Defect history with the existing
filters, monthly summary, work forms, details, import, and completion workflows.
Existing operational data is retained. Known-fault operational draft creation
continues to use the fault catalogue. New drafts no longer store the user's query;
legacy query metadata is excluded from the Logbook listing API. General Assistant
answers are not copied into the operational work form. Work and verification must
be supplied by the technician. Unconfirmed guidance text is not displayed as
completed work in Logbook.

## Verification

Run the backend checks from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m pytest test_conversations.py test_logbook.py test_maintenance_schedule.py test_work_answer.py -q
```

The history tests use real FastAPI routes, session dependencies, and storage in
temporary directories, while bypassing heavyweight AI model imports. They cover
ownership, role authorization, text/voice/RAG persistence, reopening after a fresh
session, restored context, failed generation, concurrent writes, and deletion
during generation.

Run the DOM interaction checks from the project root with a test-only jsdom install:

```powershell
$historyTestDeps = Join-Path $env:TEMP 'navika-history-dom-check'
npm.cmd install --prefix $historyTestDeps jsdom --no-save --package-lock=false --ignore-scripts --no-audit --no-fund
$env:JSDOM_MODULE = Join-Path $historyTestDeps 'node_modules\jsdom'
node scripts\test_assistant_history.cjs
node --check web\script.js
```

DOM checks validate the real page/script interactions with a deterministic API
fixture. They do not replace visual checks at desktop/mobile widths or real
microphone/headset testing. Restart the local backend after deployment and reload
the browser to load the updated assets.
