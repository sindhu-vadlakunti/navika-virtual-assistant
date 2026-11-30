# NAVIKA Meta Quest Unity APK Requirements - Milestone Version 3.0

**Updated:** 11 August 2026  
**Send this single document to:** Meta Quest 3 / Quest 3S Unity development team  
**Status:** Website and backend implementation complete; Unity implementation required  
**Deployment:** One operator, one Windows laptop, one Quest headset  
**Transport:** Direct wired USB only; fully offline at runtime  
**Excluded:** Tablet, router, LAN server dependency, internet dependency, validation mode and every `/validation/*` API

---

## 1. What the Unity team must deliver

Build the standalone NAVIKA Quest APK so it can:

1. communicate with NAVIKA running locally on the connected laptop entirely through USB;
2. register itself as an active Quest application session;
3. poll the server for Visual Guide events;
4. display and animate exactly one procedure step at a time;
5. provide **Next** and **Query** buttons inside the Quest;
6. submit typed or recorded queries independently of the browser chat;
7. display the query answer and play its MP3 audio;
8. continue with the exact next procedure step after query playback finishes;
9. prevent duplicate Next/Query operations;
10. recover the authoritative step after USB disconnection; and
11. show completion after the final step.

The laptop website, FastAPI server, RAG, STT, TTS, logbook, guide-session
state machine, gateway-owned USB transport, structured step conversion, step audio and browser
screen casting are already implemented. APK creation, Quest UI, animation
mapping and Unity networking are owned by the Unity team.

---

## 2. Final user workflow

```text
User asks a fixed-fault question in the browser Assistant
  -> Browser receives normal answer
  -> Browser shows Read Aloud + Resolve Issue + Visual Guide
  -> User selects Visual Guide
  -> Browser opens Screen Cast without another login
  -> Previously authorized Quest reconnects automatically
     OR operator selects Connect Quest and approves RSA inside the headset
  -> Browser starts the guide for the registered Quest APK
  -> Backend sends Step 1 only

Inside Quest:
  Step 1 -> Next -> Step 2 -> Query
  -> query answer text and audio
  -> query-complete
  -> Step 3 -> Next -> ... -> Completed

The PC browser Screen Cast shows everything visible inside the Quest.
```

Visual Guide is available only for fixed-fault answers. General RAG answers do
not start Visual Guides.

---

## 3. Wired USB architecture

```text
Standalone Unity APK on Quest 3 / Quest 3S
        |
        | HTTP to http://127.0.0.1:8030
        v
ADB reverse tcp:8030 over USB
        |
        v
NAVIKA Quest Gateway (native ADB reverse)
        |
        v
NAVIKA FastAPI server on the same laptop, loopback port 8030

Quest display
        |
| Scrcpy video through NAVIKA Quest Gateway
        v
NAVIKA Screen Cast page
```

Unity must use this exact base URL:

```text
http://127.0.0.1:8030
```

Do not use:

- a PC LAN address;
- a router address;
- Wi-Fi discovery;
- a wireless fallback; or
- `Application.internetReachability` as a connection gate.

There is no tablet in this milestone architecture. The laptop browser and the
Quest are connected directly by one USB data cable. Internet and ship LAN must
not be required during normal operation.

NAVIKA Quest Gateway owns native ADB, ADB reverse and Scrcpy. The browser only
renders the view-only cast. Unity must not implement WebUSB, ADB reverse or
Scrcpy. Unity only sends normal HTTP requests to localhost port 8030.

### Responsibility boundary

| Component | Responsibility |
| --- | --- |
| Laptop browser | Login, browser question, fixed-fault eligibility, starting the Visual Guide and displaying Screen Cast |
| NAVIKA Quest Gateway | Sole native ADB owner; `adb reverse tcp:8030 tcp:8030`; view-only Scrcpy H.264 relay; reconnect and conflict reporting |
| Laptop backend | RAG, fixed-fault matching, authoritative guide state, step sequencing, structured step conversion, English/Hindi selection, STT/TTS, audio and logbook data |
| Unity APK | Register/poll, render the received step, map the received machine/part/action to an animation, implement Next and Query, play supplied MP3 audio and recover after USB interruption |

Unity must not call `/usb/tunnel`, implement `adb reverse`, open WebUSB, launch
Scrcpy, connect to a LAN IP, or start a Visual Guide on its own. The laptop
browser starts the guide only after the user selects **Visual Guide** for an
eligible fixed-fault answer. The APK receives Step 1 through event polling.

The APK must not show another login screen. Browser authentication is the
operator login for this milestone. Logbook and maintenance screens remain on
the laptop; the backend creates/updates applicable records through the existing
laptop workflow.

---

## 4. Android manifest

The merged Quest manifest must include:

```xml
<uses-permission android:name="android.permission.INTERNET" />
```

The application must allow the local cleartext HTTP connection:

```xml
<application android:usesCleartextTraffic="true">
```

Merge these into the existing Meta XR manifest. Do not replace existing Unity,
OpenXR, or Meta activities and permissions.

---

## 5. Unity startup and permanent event connection

Create one persistent networking GameObject in the first scene:

```text
NAVIKA_WIRED_VISUAL_GUIDE_CLIENT
```

Use `DontDestroyOnLoad`. There must be only one instance.

Generate the stable device ID using:

```csharp
SystemInfo.deviceUniqueIdentifier
```

Startup sequence:

```text
1. Repeatedly call GET /health until the laptop Quest Gateway reverse channel is ready.
2. POST /visual/session.
3. Save session_id and cursor.
4. Poll GET /visual/events every second.
5. Re-register after a 404, APK restart, or USB reconnection.
```

The APK may start before the browser connects the USB bridge. In that case,
`GET /health` fails normally and the APK remains in a visible **Waiting for
NAVIKA USB connection** state. It must retry without crashing or requiring an
APK restart.

Mandatory APK endpoint set:

| Purpose | Endpoint |
| --- | --- |
| Server readiness | `GET /health` |
| Register/re-register APK | `POST /visual/session` |
| Receive guide events | `GET /visual/events` |
| Reconcile guide state | `GET /visual-guides/sessions/{visual_guide_session_id}` |
| Request next step | `POST /visual-guides/sessions/{visual_guide_session_id}/next` |
| Submit typed query | `POST /visual-guides/sessions/{visual_guide_session_id}/query` |
| Submit recorded query | `POST /visual-guides/sessions/{visual_guide_session_id}/query-audio` |
| Receive deferred query audio | `GET /tts/jobs/{audio_job_id}` |
| Resume after query playback | `POST /visual-guides/sessions/{visual_guide_session_id}/query-complete` |

Use sensible request timeouts (recommended: 10 seconds for readiness/event
requests and 120 seconds for query/STT requests). A timeout is not permission
to advance the procedure locally.

### Register the Quest APK

```http
POST /visual/session
Content-Type: application/json
```

```json
{
  "device_id": "stable-device-id",
  "app_version": "3.0.0",
  "transport": "native-adb-reverse"
}
```

Response:

```json
{
  "success": true,
  "session_id": "session-abc123",
  "cursor": "0",
  "rebound_visual_guides": []
}
```

Store `device_id`, `session_id`, and `cursor` in the networking controller.

`transport` must be `native-adb-reverse` for the milestone build. The backend
temporarily accepts legacy labels for already-installed APKs, but new APK logs
must identify the NAVIKA Quest Gateway connection accurately.

An active visual session expires when Unity stops polling for approximately
120 seconds. Poll continuously while the APK is active, including when no guide
is currently running.

The browser includes the original `/ask` response language when it starts the
guide. Unity does not choose the guide language and does not translate steps.

### Poll events

```http
GET /visual/events?device_id={device_id}&session_id={session_id}&cursor={cursor}
```

Example empty response:

```json
{
  "cursor": "7",
  "events": []
}
```

After each successful response:

1. process new events in ascending `sequence` order;
2. de-duplicate every event using its stable `id`;
3. save the returned cursor; and
4. poll again after one second.

Ignore unknown event `type` values safely. Do not fail the permanent polling
loop because the backend also supports other event families outside this APK's
milestone scope.

---

## 6. Visual Guide step event

The backend sends only one current step:

```json
{
  "type": "visual_guide_step",
  "id": "event-unique-id",
  "sequence": 8,
  "visual_guide_session_id": "visual-guide-session-id",
  "guide_id": "vg_fault_001",
  "fault_id": "fault_001",
  "original_question": "The FSU is dead",
  "username": "technician1",
  "step_number": 1,
  "total_steps": 3,
  "title": "Step 1",
  "instruction": "Check the SCG / PCR cabinet.",
  "language": "en",
  "machine": "PCR",
  "part": "SCG",
  "action": "",
  "catalog_match": "machine_part",
  "parts": [
    {"part": "SCG", "action": "", "catalog_match": "machine_part"}
  ],
  "animation_id": "fault_1_step_1",
  "fault_animation_trigger": "fault_1",
  "recovered": false,
  "audio_id": "fault_001:1:en",
  "audio_available": true,
  "audio_format": "mp3",
  "audio_mime_type": "audio/mpeg",
  "audio_encoding": "base64",
  "audio_base64": "BASE64_MP3_FOR_ONLY_THIS_STEP"
}
```

When Unity receives this event:

1. confirm the event ID has not already been processed;
2. save `visual_guide_session_id`;
3. set the displayed step to the received `step_number`;
4. display `instruction` exactly as received;
5. use the exact `machine`, `part`, and `action` values to select a Unity
   animation when `catalog_match` is `full`; when the step names more than
   one catalog part, iterate `parts` instead (see below) so every named part
   highlights and animates, not only the primary one;
6. Base64-decode `audio_base64` and play it as MP3 when
   `audio_available` is `true`;
7. use `animation_id` only as a legacy fallback if the approved Unity build
   still requires it;
8. display `Step X of Y`;
9. enable **Next** and **Query** only after the step is ready; and
10. never calculate the next step locally.

The structured instruction contract is:

```json
{
  "instruction": "Open the SCG.",
  "machine": "PCR",
  "part": "SCG",
  "action": "open"
}
```

The backend reads these values from the approved root-level `parts.json`
catalog. Unity must compare them as case-sensitive catalog values and must not
rename or translate them.

The `action` value is the canonical action name supplied by the Unity team's
catalog (for example `open`, `on`, `off`, `start` or `stop`). Its capitalization
must not be inferred from the natural-language instruction. Empty strings are
valid and mean that no safe catalog mapping was found.

`catalog_match` has four possible values:

| Value | Meaning | Unity behavior |
|---|---|---|
| `full` | Machine, part, and action are approved | Play the mapped action animation |
| `machine_part` | Machine and part matched, but no allowed action matched | Show text/audio; do not invent an action |
| `machine_only` | Only the machine is safely known | Show text/audio; do not invent a part or action |
| `none` | No safe catalog machine/part/action mapping exists | Show text/audio only and log the unmapped instruction |

`parts` carries every catalog part the step's instruction actually names, each
with its own resolved `action` and `catalog_match`, ordered the way the parts
are mentioned in the text. `part`/`action`/`catalog_match` above are kept
exactly as before — the single most authoritative match, always equal to
`parts[0]` when `parts` is non-empty — purely so an older Unity build that
only reads the singular fields keeps working unchanged. A build that supports
multiple simultaneous parts should highlight and animate every entry in
`parts` rather than only the singular fields; `parts` is never empty when
`catalog_match` is not `none`. For example, a step reading "remove the ECBU,
LOSU, and Frequency Synthesizer Unit" resolves:

```json
"part": "ECBU",
"action": "remove",
"catalog_match": "full",
"parts": [
  {"part": "ECBU", "action": "remove", "catalog_match": "full"},
  {"part": "LOSU", "action": "remove", "catalog_match": "full"},
  {"part": "FSU", "action": "remove", "catalog_match": "full"}
]
```

Cross-machine operations are supported per step; the event's `machine` can
therefore differ from the fixed fault's subsystem. All parts named in one
step must belong to that same step's `machine`.

Step narration is pre-generated on the server. Unity must not call a TTS API
for a normal procedure step. Each event contains only the MP3 clip for that
event's `step_number`; it never contains the whole procedure audio. Unity may
cache the decoded clip using `audio_id`, but must not reuse it for a different
audio ID.

If `audio_available` is `false` or `audio_base64` is empty, Unity must continue
with text and animation and log the missing `audio_id`. It must not block the
Next or Query controls indefinitely.

Server operators generate and verify the English cache with:

```powershell
.\.venv\Scripts\python.exe backend\generate_visual_guide_step_audio.py
.\.venv\Scripts\python.exe backend\generate_visual_guide_step_audio.py --status
```

Generate and verify Hindi/Hinglish step audio with:

```powershell
.\.venv\Scripts\python.exe backend\generate_visual_guide_step_audio.py --language hi
.\.venv\Scripts\python.exe backend\generate_visual_guide_step_audio.py --language hi --status
```

The generator is resumable. The server does not synthesize missing procedure
step audio while a technician is using the Visual Guide.

The expected animation naming contract is:

```text
{fault_animation_trigger}_step_{step_number}
```

Examples:

```text
fault_1_step_1
fault_1_step_2
fault_1_step_3
```

The Unity team must create an explicit mapping from these IDs to approved
Animator triggers, timelines, or animation controllers. If an animation is not
available, show the instruction and log the missing ID without crashing.

### Guide language rule

The language is inherited from the original browser `/ask` response:

```text
Browser result.language = en       -> guide instructions are English
Browser result.language = hi       -> guide instructions are Hindi
Browser result.language = hinglish -> guide instructions are Hinglish/Hindi
```

The backend stores the selected language for the complete guide session and
sends one already-selected instruction:

```json
{
  "instruction": "SCG / PCR cabinet ko check karein.",
  "language": "hi"
}
```

Unity must display and speak this `instruction`; it must not perform its own
translation. Machine, part, action, IDs, and request values remain
language-neutral. An in-guide query answer uses the language detected for that
query. After the query finishes, the next procedure step returns to the
original browser guide language.

English (`en`) and Hindi/Hinglish procedure steps use separate pre-generated
audio entries. Both browser languages `hi` and `hinglish` consume the same
Hindi step MP3 and therefore receive an `audio_id` ending in `:hi`. Unity must
always obey `audio_available` while a resumable cache-generation job is still
filling missing Hindi clips. Query-answer audio continues to use the
query-audio workflow in Sections 8 and 9.

---

## 7. Next button

When the user presses **Next**:

1. immediately disable Next and Query;
2. keep displaying the current step;
3. generate one stable request GUID;
4. send the request below; and
5. wait for the next server event.

```http
POST /visual-guides/sessions/{visual_guide_session_id}/next
Content-Type: application/json
```

```json
{
  "device_id": "stable-device-id",
  "expected_step": 1,
  "request_id": "next-operation-guid"
}
```

Important:

- An HTTP success does not mean Unity should increment its local step.
- Unity changes the displayed step only after receiving another
  `visual_guide_step` event.
- If an HTTP response is lost, retry using the same `request_id`.
- Do not generate another request ID for the retry.
- Repeated button presses must not create multiple requests.
- HTTP `409` means the local step is stale or an operation is already active.

To recover from `409`, fetch:

```http
GET /visual-guides/sessions/{visual_guide_session_id}
```

Then reconcile Unity with the returned server state.

---

## 8. Query button and guide ordering

The ordering rule is mandatory:

```text
Step 1 -> Step 2 -> Query -> answer/audio -> Step 3
```

If Query is selected while Step 2 is displayed:

- the backend marks the guide as `answering_query`;
- Step 3 is reserved as `resume_step`;
- Next and Query remain disabled;
- Unity plays the query answer;
- Unity reports query completion only after audio playback finishes; and
- the backend then sends Step 3.

Unity must never return to Step 1, repeat Step 2, skip Step 3, or calculate the
resume step itself.

### Text query

```http
POST /visual-guides/sessions/{visual_guide_session_id}/query
Content-Type: application/json
```

```json
{
  "device_id": "stable-device-id",
  "expected_step": 2,
  "request_id": "query-operation-guid",
  "question": "Which connector should I inspect?",
  "defer_audio": true
}
```

Response:

```json
{
  "success": true,
  "visual_guide_session_id": "visual-guide-session-id",
  "query_id": "guide-query-id",
  "guide_step": 2,
  "resume_step": 3,
  "response": "Inspect connector CN1...",
  "language": "en",
  "audio_base64": "",
  "audio_job_id": "tts-job-id",
  "audio_pending": true,
  "animation_trigger": null
}
```

Display `response` immediately. This query uses the same NAVIKA question-answer
pipeline but remains independent of the browser Assistant chat.

### Recorded query

```http
POST /visual-guides/sessions/{visual_guide_session_id}/query-audio
Content-Type: multipart/form-data
```

Fields:

| Field | Required | Value |
| --- | --- | --- |
| `audio_file` | yes | Audio bytes with correct filename extension |
| `device_id` | yes | Stable registered device ID |
| `expected_step` | yes | Step currently displayed |
| `request_id` | yes | Stable query-operation GUID |
| `defer_audio` | no | Send `true` |

The response uses the same answer contract as the text query. The current
endpoint does not return the recognized transcript as a separate
`question_text` field, so Unity must not require that field.

Recommended recording format: WAV PCM. Other supported formats must use the
correct extension in the uploaded filename.

---

## 9. Query audio and TTS polling

When `audio_pending` is true, poll:

```http
GET /tts/jobs/{audio_job_id}?after={next_chunk_index}
```

Response:

```json
{
  "status": "running",
  "audio_base64": "",
  "audio_chunks": ["BASE64_MP3_CHUNK"],
  "next_chunk_index": 1,
  "error": null
}
```

Unity must:

1. start with `after=0`;
2. poll every 0.5-1 second;
3. decode every Base64 string as MP3;
4. queue chunks in returned order;
5. update `after` to `next_chunk_index`;
6. stop polling when status is `complete` or `failed`;
7. finish playing every queued chunk; and
8. call query-complete only after playback truly finishes.

For Base64 MP3 playback, Unity may write decoded bytes to an application-cache
file and load it with `UnityWebRequestMultimedia.GetAudioClip(...,
AudioType.MPEG)`, or use an approved runtime MP3 decoder. Do not label MP3 bytes
as WAV and do not send the supplied narration back to the server for TTS.

On TTS failure, keep the text answer visible. Allow the user to acknowledge
text completion rather than leaving the guide permanently paused.

---

## 10. Query-complete

After the answer audio finishes:

```http
POST /visual-guides/sessions/{visual_guide_session_id}/query-complete
Content-Type: application/json
```

```json
{
  "device_id": "stable-device-id",
  "query_id": "guide-query-id",
  "request_id": "query-complete-operation-guid"
}
```

Do not locally open Step 3 after this response. Wait for the server's
`visual_guide_step` event for Step 3.

If the query occurred on the last procedure step, the server sends completion
instead of another step.

---

## 11. Completion event

```json
{
  "type": "visual_guide_completed",
  "id": "event-unique-id",
  "sequence": 12,
  "visual_guide_session_id": "visual-guide-session-id",
  "guide_id": "vg_fault_001",
  "fault_id": "fault_001",
  "total_steps": 3,
  "message": "Visual guide completed"
}
```

Unity must:

1. stop the current guide animation safely;
2. hide or disable Next and Query;
3. show `Visual Guide Completed`;
4. provide a Close/Back action; and
5. not call any validation endpoint.

---

## 12. USB disconnection and recovery

On request failure or cable removal:

```text
1. Show USB DISCONNECTED / RECONNECTING.
2. Preserve the visible instruction and local guide identity.
3. Disable Next and Query.
4. Retry GET /health every three seconds.
5. Re-register POST /visual/session after connectivity returns.
6. Resume event polling with the new session.
```

The backend rebinds an unfinished guide using the same stable `device_id`.

For an active guide, Unity receives only the authoritative current step with:

```json
{
  "type": "visual_guide_step",
  "recovered": true
}
```

It does not receive the historical Step 1-to-current sequence again.

If disconnection occurred during a query, Unity can receive:

```text
visual_guide_query_answer
```

This contains the saved query identity, answer state, and resume step. Restore
the answer/audio flow before sending query-complete.

---

## 13. Required Unity models

The event model must include at least:

```csharp
[Serializable]
public sealed class NavikaVisualEvent
{
    public string type;
    public string id;
    public int sequence;

    public string visual_guide_session_id;
    public string guide_id;
    public string fault_id;
    public string original_question;
    public string username;

    public int step_number;
    public int total_steps;
    public string title;
    public string instruction;
    public string language;
    public string machine;
    public string part;
    public string action;
    public string catalog_match;
    public List<NavikaVisualGuidePart> parts;
    public string animation_id;
    public string fault_animation_trigger;
    public bool recovered;

    public string audio_id;
    public bool audio_available;
    public string audio_format;
    public string audio_mime_type;
    public string audio_encoding;
    public string audio_base64;

    // Used by visual_guide_query_answer recovery events.
    public string query_id;
    public int? resume_step;
    public NavikaAnswer answer;

    public string message;
}

[Serializable]
public sealed class NavikaVisualGuidePart
{
    public string part;
    public string action;
    public string catalog_match;
}

[Serializable]
public sealed class NavikaAnswer
{
    public string response;
    public string language;
    public string audio_base64;
    public string audio_job_id;
    public bool audio_pending;
    public string animation_trigger;
}

[Serializable]
public sealed class VisualSessionRequest
{
    public string device_id;
    public string app_version;
    public string transport = "native-adb-reverse";
}

[Serializable]
public sealed class VisualSessionResponse
{
    public bool success;
    public string session_id;
    public string cursor;
    public List<string> rebound_visual_guides;
}

[Serializable]
public sealed class VisualEventPollResponse
{
    public string cursor;
    public List<NavikaVisualEvent> events;
}

[Serializable]
public sealed class VisualGuideQueryResponse
{
    public bool success;
    public string visual_guide_session_id;
    public string query_id;
    public int guide_step;
    public int? resume_step;
    public string response;
    public string language;
    public string audio_base64;
    public string audio_job_id;
    public bool audio_pending;
    public string animation_trigger;
}

[Serializable]
public sealed class TtsJobResponse
{
    public string status;
    public string audio_base64;
    public List<string> audio_chunks;
    public int next_chunk_index;
    public string error;
}
```

Add `using System.Collections.Generic;` for the list fields. These DTOs contain
the fields required by the milestone flow; the backend may include additional
backward-compatible fields, which Unity should ignore safely.

The recovery event contains a nested `answer` object. Unity's built-in
`JsonUtility` is insufficient for flexible/nullable API payloads in several
places. Use Newtonsoft Json.NET for Unity or another approved JSON parser that
correctly supports nested objects, missing optional fields and null values.

Next request:

```csharp
[Serializable]
public sealed class VisualGuideNextRequest
{
    public string device_id;
    public int expected_step;
    public string request_id;
}
```

Query request:

```csharp
[Serializable]
public sealed class VisualGuideQueryRequest
{
    public string device_id;
    public int expected_step;
    public string request_id;
    public string question;
    public bool defer_audio = true;
}
```

Query-complete request:

```csharp
[Serializable]
public sealed class VisualGuideQueryCompleteRequest
{
    public string device_id;
    public string query_id;
    public string request_id;
}
```

Generate operation request IDs with:

```csharp
Guid.NewGuid().ToString("N")
```

---

## 14. Required Unity state machine

```text
Disconnected
  -> Registering
  -> WaitingForGuideEvent
  -> ShowingStep
       | Next
       |   -> SendingNext
       |   -> WaitingForGuideEvent
       |
       | Query
       |   -> RecordingOrEnteringQuery
       |   -> SendingQuery
       |   -> ShowingQueryAnswer
       |   -> PlayingQueryAudio
       |   -> SendingQueryComplete
       |   -> WaitingForGuideEvent
       |
       -> Completed
```

Only these events can change the displayed guide step/state:

```text
visual_guide_step
visual_guide_completed
visual_guide_query_answer   (recovery only)
```

A button press or successful HTTP response must not increment the displayed
step directly.

---

## 15. Existing assistant and logbook APIs

The following existing APIs remain available over the same wired base URL, but
they are not required APK screens in this milestone because the normal question,
Resolve Issue, logbook and maintenance workflows run on the laptop browser:

```text
POST /ask
POST /ask_audio
GET  /tts/jobs/{job_id}
POST /logbook/list
POST /logbook/acknowledge
```

Visual Guide queries must use the dedicated `/visual-guides/.../query` or
`query-audio` endpoint so guide state is paused and resumed correctly. Do not
use the browser chat to submit an in-guide query.

Do not add `/login`, general `/ask`, maintenance or logbook calls to the APK
unless NAVIKA provides a separately approved scope change. In-guide Query is
mandatory and must use only the dedicated Visual Guide endpoints.

---

## 16. Error and duplicate protection

Unity must log:

```text
endpoint path
HTTP status
UnityWebRequest error
safe response body
visual_guide_session_id
step number
request_id
```

Do not log credentials, Base64 audio, or audio/video bytes.

The required Unity endpoints do not require account credentials or a bearer
token. Do not embed a NAVIKA username or password in the APK.

Expected handling:

| Result | Unity action |
| --- | --- |
| `2xx` | Wait for the appropriate event or continue audio processing |
| `400` | Payload/request ID problem; show controlled error |
| `403` | Wrong device ID; stop the guide locally |
| `404` | Session not found; re-register/reconcile |
| `409` | Stale step or operation conflict; fetch authoritative guide state |
| response code `0` | USB unavailable; start reconnection state |

Never generate a new request ID while retrying the same operation.

---

## 17. Unity delivery package expected

Return all of the following:

- updated standalone Quest APK;
- a reproducible Unity project/build configuration targeting Meta Quest 3 and Quest 3S;
- Unity source for the wired API/event client;
- Unity source for the Visual Guide state controller;
- Next and Query UI implementation;
- microphone recording and query upload implementation;
- MP3 decoding/playback implementation;
- explicit `machine + part + action` animation mapping table, with any legacy animation-ID fallback identified separately;
- reconnection and event de-duplication implementation;
- Android manifest used by the APK; and
- filtered Android/Unity logs from the acceptance test.

---

## 18. Acceptance checklist

- [ ] Quest communicates only through `http://127.0.0.1:8030`.
- [ ] Wi-Fi/router can be disabled without breaking the workflow.
- [ ] APK sends `transport: "native-adb-reverse"` when registering.
- [ ] APK does not implement WebUSB, ADB reverse, Scrcpy or `/usb/tunnel`.
- [ ] APK shows no second login screen.
- [ ] APK registers `/visual/session` and continuously polls `/visual/events`.
- [ ] Fixed-fault Visual Guide starts with Step 1 only.
- [ ] Every English step event contains its matching pre-generated MP3.
- [ ] Every Hindi/Hinglish step displays the server-selected instruction and plays its matching Hindi MP3.
- [ ] Unity uses the exact received `machine`, `part`, `action` and `catalog_match` values without translating or inventing values.
- [ ] A step whose `parts` has more than one entry highlights and animates every named part, not only the singular `part`/`action`.
- [ ] Unity plays only the MP3 belonging to the received `audio_id`.
- [ ] Next sends exactly one request and waits for the next event.
- [ ] Double-tapping Next does not skip a step.
- [ ] Query at Step 2 pauses the guide.
- [ ] Query answer text appears inside Quest.
- [ ] Query answer MP3 plays inside Quest.
- [ ] Browser chat receives no in-guide query message.
- [ ] Query completion continues with Step 3 exactly.
- [ ] Final step produces `visual_guide_completed`.
- [ ] Screen Cast shows the complete Quest interaction.
- [ ] No second browser/Quest login is shown.
- [ ] Cable removal disables controls and shows reconnecting.
- [ ] Reconnection restores only the authoritative current step.
- [ ] Missing animation IDs do not crash the APK.
- [ ] No `/validation/*` endpoint is called.

The implementation is accepted only after this checklist is demonstrated on a
physical Meta Quest 3 or Quest 3S with the production USB data cable while
internet and Wi-Fi are disabled.
