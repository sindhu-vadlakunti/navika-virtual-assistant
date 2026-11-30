# NAVIKA Unity/Quest Validation Mode — Implementation Guide

## 1. Purpose

This document is the implementation contract for adding the NAVIKA
step-by-step maintenance validation proof of concept (POC) to the existing
Unity/Quest project.

The POC demonstrates the complete production pipeline:

1. A user asks a fixed-fault question in NAVIKA.
2. The website displays **Start Validation**.
3. NAVIKA creates a validation session for that fixed fault.
4. Unity receives one procedure step at a time.
5. Quest displays the instruction and corresponding animation.
6. The technician performs the physical action.
7. Quest captures camera evidence.
8. The server validates the evidence.
9. Unity advances, requests another capture, or opens contextual NAVIKA help.
10. The completed workflow and evidence results are saved.

Actual radar fault images and a radar-trained CV model are not yet available.
The first implementation therefore uses a blue marker pen and removable cap
as the physical validation object. All application screens remain
radar-maintenance themed and must display **POC — Simulated Procedure**.

The server-side POC detector is **YOLO-World V2**, configured with an offline
custom vocabulary for marker/pen objects and initial radar component labels.
YOLO-World identifies the object; task-specific geometric validators determine
whether the cap is separated, connected, or inside the holder region. Future
radar deployment should fine-tune/reparameterize this detector with approved
radar-component images while retaining the same validation API.

> Licensing gate: the current integration uses the Ultralytics distribution
> for the POC. Before any proprietary or operational deployment, the project
> owner must review the applicable AGPL/Enterprise terms and either obtain the
> required license or replace the detector behind `validation_service.py`.

The pen workflow is replaceable test data. Do not hard-code the validation
engine around a pen; Unity must render steps and results received from the
server.

---

## 2. POC Fault

### Fault identity

```text
Fault ID: poc_service_marker_unsecured
Workflow ID: validation_poc_service_marker_v1
Subsystem: RADAR SERVICE CONSOLE — TRAINING MODE
Title: Service Marker Securing Procedure
```

### Fixed-fault question

```text
How do I rectify the unsecured maintenance marker condition on the radar
service console?
```

### Fixed-fault response

```text
The radar service marker is not secured correctly. Start Validation Mode to
perform and verify the marker identification, opening, closing and placement
procedure.
```

The website must show **Start Validation** only when the backend response
contains:

```json
{
  "is_fixed_fault": true,
  "fault_id": "poc_service_marker_unsecured",
  "validation_available": true,
  "validation_workflow_id": "validation_poc_service_marker_v1"
}
```

---

## 3. Four POC Steps

Unity must not contain the procedure as authoritative hard-coded text. The
server sends the following step structure, and Unity renders it.

### Step 1 — Identify marker

```text
Locate the blue radar maintenance marker and hold it within the validation
frame.
```

Expected state:

- Blue marker is visible.
- Marker is inside the capture guide.

Animation ID:

```text
poc_marker_identify
```

### Step 2 — Remove cap

```text
Remove the marker cap and hold the marker and cap separately within the
validation frame.
```

Expected state:

- Marker is visible.
- Cap is visible as a separate object.

Animation ID:

```text
poc_marker_remove_cap
```

### Step 3 — Close marker

```text
Refit the cap completely onto the radar maintenance marker.
```

Expected state:

- Marker is visible.
- Cap is fitted to the marker.
- Cap is not detected as a separate object.

Animation ID:

```text
poc_marker_close_cap
```

### Step 4 — Return marker

```text
Place the secured marker inside the designated radar service-console holder.
```

Expected state:

- Capped marker is visible.
- Marker is inside the printed holder region.
- Position remains stable for the required confirmation period.

Animation ID:

```text
poc_marker_place_holder
```

---

## 4. Supported Quest Hardware and Camera

Target hardware:

```text
Meta Quest 3 or Quest 3S
Horizon OS v74 or later
```

Unity requirements should follow the current Meta Passthrough Camera API
sample requirements used by the Unity project. At the time of this contract,
the official sample specifies:

```text
Unity 6000.0.38f1 or newer
Meta MRUK v81 or newer
Passthrough enabled
horizonos.permission.HEADSET_CAMERA
Physical Quest 3/3S for final camera testing
```

The Android manifest must request:

```xml
<uses-permission android:name="horizonos.permission.HEADSET_CAMERA" />
```

Request permission at runtime before entering camera validation. If the user
denies permission, show a clear error and allow returning to chat.

Use Meta's `PassthroughCameraAccess` component from MRUK. Do not use the screen
casting/WebUSB implementation as the CV camera source.

Official reference:

```text
https://github.com/oculus-samples/Unity-PassthroughCameraApiSamples
```

---

## 5. Existing Server Transport

The current NAVIKA server already provides:

```text
POST /visual/session
POST /visual/scan
GET  /visual/events
GET  /visual/sessions
POST /visual/sessions/{session_id}/ai-question
```

Use the same visual `session_id`, `device_id`, USB transport selection, and
polling cursor for validation events. Ship deployment is wired USB only.

### Open visual session

```http
POST /visual/session
Content-Type: application/json
```

```json
{
  "device_id": "stable-device-id-from-unity",
  "app_version": "1.0.0",
  "transport": "usb-reverse"
}
```

Response:

```json
{
  "success": true,
  "session_id": "session-123",
  "cursor": "0"
}
```

### Poll events

```http
GET /visual/events?device_id=stable-device-id-from-unity&session_id=session-123&cursor=0
```

Always preserve the latest returned cursor. Event IDs are stable; Unity must
ignore an event ID it has already applied.

### Wired USB deployment (required ship configuration)

The Quest standalone APK calls:

```text
http://127.0.0.1:8030
```

Required conditions:

1. Connect the Quest to the NAVIKA PC with a USB data cable.
2. Enable Developer Mode and USB debugging; approve the headset RSA prompt.
3. Start FastAPI on port `8030`.
4. Run `.\Tools\QuestVisualUsbBridge.ps1`.
5. Open NAVIKA Screen Cast in Chrome/Edge and select **Connect Quest**.
6. Keep the WebUSB connection active during Assistant and validation.
7. Open `POST /visual/session` with `"transport": "usb-reverse"`.
8. Poll `/visual/events` continuously. Polling remains the Unity heartbeat; a
   Quest not seen for 120 seconds is removed from the web device list.

The PC web browser must not request or display the Quest camera. Unity owns the
Quest camera, captures the JPEG locally, and uploads it to the validation
evidence endpoint. The web page only starts/monitors the validation session and
shows the returned CV decision.

The embedded Screen Cast page owns the USB ADB interface and exposes the
reverse API bridge. Do not run native desktop `adb reverse` at the same time.
For API-only development with no Screen Cast, run:

```powershell
.\Tools\QuestVisualUsbBridge.ps1 -Mode NativeApiOnly
```

---

## 6. Validation API Contract

The endpoints in this section are implemented in the NAVIKA backend. Unity
should still keep the API calls behind an interface so mock responses can be
used during Editor-only development when the server is unavailable.

### 6.1 Start validation

```http
POST /validation/session
Content-Type: application/json
```

Request:

```json
{
  "device_id": "stable-device-id-from-unity",
  "visual_session_id": "session-123",
  "fault_id": "poc_service_marker_unsecured",
  "workflow_id": "validation_poc_service_marker_v1",
  "started_by": "technician-username"
}
```

Response:

```json
{
  "success": true,
  "validation_session_id": "validation-123",
  "status": "active",
  "current_step": 1,
  "total_steps": 4
}
```

Starting a session must enqueue the first `validation_step` event for the
specified visual session.

### 6.2 Validation-step event

Unity receives this through `GET /visual/events`:

```json
{
  "type": "validation_step",
  "id": "event-21",
  "sequence": 21,
  "validation_session_id": "validation-123",
  "workflow_id": "validation_poc_service_marker_v1",
  "fault_id": "poc_service_marker_unsecured",
  "step_number": 1,
  "total_steps": 4,
  "title": "Identify the maintenance marker",
  "instruction": "Locate the blue radar maintenance marker and hold it within the validation frame.",
  "animation_id": "poc_marker_identify",
  "validation_method": "camera_cv",
  "capture_required": true,
  "safety_critical": false,
  "camera_guidance": "Keep the complete marker visible inside the guide.",
  "minimum_confidence": 0.85
}
```

### 6.3 Submit evidence

Use multipart upload. Do not base64-encode full camera images inside JSON.

```http
POST /validation/sessions/{validation_session_id}/evidence
Content-Type: multipart/form-data
```

Fields:

```text
device_id
visual_session_id
step_number
captured_at_utc
camera_id
image_file
```

Recommended image format:

```text
JPEG
1280 × 960 or the closest supported camera resolution
Quality 80–90
Correct orientation
```

Immediate response:

```json
{
  "success": true,
  "evidence_id": "evidence-45",
  "status": "processing"
}
```

The final decision is returned through a `validation_result` event.

### 6.4 Validation-result event

Passed:

```json
{
  "type": "validation_result",
  "id": "event-22",
  "sequence": 22,
  "validation_session_id": "validation-123",
  "evidence_id": "evidence-45",
  "step_number": 1,
  "status": "passed",
  "confidence": 0.94,
  "message": "Blue maintenance marker detected inside the validation frame.",
  "next_step": 2
}
```

Retry:

```json
{
  "type": "validation_result",
  "id": "event-22",
  "sequence": 22,
  "validation_session_id": "validation-123",
  "evidence_id": "evidence-45",
  "step_number": 1,
  "status": "inconclusive",
  "confidence": 0.43,
  "message": "The complete marker is not visible. Move closer and capture again.",
  "retry_allowed": true
}
```

Failed:

```json
{
  "type": "validation_result",
  "id": "event-22",
  "sequence": 22,
  "validation_session_id": "validation-123",
  "evidence_id": "evidence-45",
  "step_number": 2,
  "status": "failed",
  "confidence": 0.91,
  "message": "The cap is still attached. Remove it and capture again.",
  "retry_allowed": true
}
```

Allowed statuses:

```text
passed
failed
inconclusive
processing_error
```

Unity must advance only after `status = passed`. Do not infer success locally
from the immediate upload response.

### 6.5 Pause and resume

```http
POST /validation/sessions/{validation_session_id}/pause
POST /validation/sessions/{validation_session_id}/resume
```

Resume response must contain the saved current step. Unity must never restart
at Step 1 unless the backend reports a new session.

### 6.6 Get current state

```http
GET /validation/sessions/{validation_session_id}
```

Expected response:

```json
{
  "success": true,
  "validation_session_id": "validation-123",
  "status": "active",
  "fault_id": "poc_service_marker_unsecured",
  "current_step": 2,
  "total_steps": 4,
  "completed_steps": [1],
  "latest_result": "passed"
}
```

---

## 7. Unity Components to Implement

Use equivalent names if the Unity project has an established naming
convention.

### `ValidationApiClient.cs`

Responsibilities:

- Start validation.
- Upload evidence with multipart form data.
- Pause and resume validation.
- Fetch current validation state.
- Apply timeouts and cancellation.
- Convert non-200 responses into typed errors.

### `ValidationSessionController.cs`

Responsibilities:

- Own the current validation session ID.
- Track fault ID, workflow ID, current step and completed steps.
- Consume `validation_step`, `validation_result`, and
  `validation_completed` events.
- Prevent multiple evidence submissions for the same processing attempt.
- Preserve state when the user opens NAVIKA help.

Suggested state machine:

```text
Inactive
Starting
WaitingForStep
ShowingInstruction
WaitingForUser
Capturing
Uploading
Processing
Passed
RetryRequired
Paused
Completed
Error
```

### `QuestEvidenceCapture.cs`

Responsibilities:

- Request/check headset-camera permission.
- Obtain a camera frame from `PassthroughCameraAccess`.
- Preserve correct orientation.
- Encode one JPEG without blocking the render loop.
- Attach capture time and camera identity.
- Return a typed capture error if camera data is unavailable.

Do not continuously upload video for the POC. Capture one still frame when the
technician explicitly selects **Capture Evidence**.

### `ValidationStepPanel.cs`

Display:

```text
RADAR MAINTENANCE ACTION VALIDATION
POC — SIMULATED SERVICE-MARKER PROCEDURE

FAULT: SERVICE MARKER NOT SECURED
SUBSYSTEM: RADAR SERVICE CONSOLE — TRAINING MODE
STEP: 1 OF 4
QUEST STATUS: CONNECTED
VALIDATION STATUS: WAITING FOR EVIDENCE
```

Buttons:

```text
START STEP
CAPTURE EVIDENCE
RETRY CAPTURE
ASK NAVIKA ABOUT THIS STEP
PAUSE VALIDATION
RETURN TO CHAT
```

Disable **Capture Evidence** while uploading or processing.

### `ValidationAnimationController.cs`

Responsibilities:

- Map server-provided `animation_id` values to Unity animations.
- Play the animation before enabling evidence capture.
- Show a non-blocking fallback illustration if an animation ID is unavailable.
- Never treat animation completion as proof that the physical action occurred.

POC animation IDs:

```text
poc_marker_identify
poc_marker_remove_cap
poc_marker_close_cap
poc_marker_place_holder
```

### Existing visual event client

Extend the existing visual-event dispatcher to recognize:

```text
validation_step
validation_result
validation_completed
validation_error
```

Do not create a second polling loop if the existing `/visual/events` poller is
already active.

---

## 8. Contextual NAVIKA Help

When the user selects **Ask NAVIKA About This Step**:

1. Pause the validation UI, but do not discard the session.
2. Open the existing NAVIKA question interface.
3. Include validation context in the request:

```json
{
  "question": "The cap is not coming off. What should I do?",
  "validation_session_id": "validation-123",
  "fault_id": "poc_service_marker_unsecured",
  "step_number": 2
}
```

4. Display the answer.
5. Provide **Return to Validation**.
6. Fetch the current session state before restoring the step.

The user must return to the same step with completed-step history preserved.

---

## 9. Result and Error Presentation

Use these exact user-facing result categories:

### Passed

```text
ACTION VERIFIED
```

Show green confirmation, result message and next-step action.

### Failed

```text
ACTION NOT VERIFIED
```

Show the server reason and enable **Retry Capture**.

### Inconclusive

```text
EVIDENCE INCONCLUSIVE
```

Possible guidance:

```text
Object not visible.
Move closer and capture again.
Improve the lighting.
Keep the complete marker inside the guide.
Remove obstructions from the camera view.
```

### Connection failure

Do not discard the current step. Show:

```text
SERVER CONNECTION LOST
Validation progress has been preserved. Reconnect and retry.
```

### Camera failure

Show:

```text
HEADSET CAMERA UNAVAILABLE
Check camera permission and passthrough status.
```

---

## 10. Completion Event

After Step 4 passes, Unity receives:

```json
{
  "type": "validation_completed",
  "id": "event-30",
  "sequence": 30,
  "validation_session_id": "validation-123",
  "workflow_id": "validation_poc_service_marker_v1",
  "fault_id": "poc_service_marker_unsecured",
  "status": "completed",
  "completed_steps": 4,
  "total_steps": 4,
  "completed_at_utc": "2026-07-23T12:15:30Z",
  "message": "Radar maintenance validation completed successfully. All four actions have been verified."
}
```

Display:

```text
VALIDATION COMPLETED
4 OF 4 ACTIONS VERIFIED
```

Provide:

```text
VIEW VALIDATION SUMMARY
RETURN TO NAVIKA
```

---

## 11. Privacy and Evidence Handling

- Display a visible camera-capture indicator.
- Capture only after an explicit technician action.
- Do not upload continuous camera video for this POC.
- Do not store evidence in the Unity application longer than required for
  upload and retry.
- The server controls evidence retention and audit history.
- Never include account passwords in validation events or evidence metadata.
- Do not log JPEG bytes or base64 image data to the Unity console.

---

## 12. Mock Mode for Parallel Unity Development

For Editor-only work without a running NAVIKA server, implement an optional
development mock provider behind the same interface. The production backend
already implements the validation endpoints and POC marker CV processing.

Mock sequence:

```text
Start session
→ receive Step 1
→ capture local camera frame
→ wait 1 second
→ return passed
→ receive Step 2
```

The mock provider must be disabled in production builds and clearly display:

```text
MOCK VALIDATION — NO CV DECISION
```

Do not hard-code mock behavior into `ValidationSessionController`. Use an
interface such as:

```csharp
public interface IValidationApi
{
    Task<ValidationSessionResponse> StartSessionAsync(...);
    Task<EvidenceResponse> SubmitEvidenceAsync(...);
    Task<ValidationStateResponse> GetStateAsync(...);
}
```

Implement:

```text
ServerValidationApi
MockValidationApi
```

---

## 13. Acceptance Tests

The Unity implementation is ready for integration when all of the following
pass:

1. Quest opens the existing visual session.
2. Validation starts with the correct fixed-fault and workflow IDs.
3. Step 1 arrives through the existing cursor-based event poller.
4. Unity displays the correct instruction, step count and POC label.
5. The correct animation ID is selected.
6. Camera permission is requested and denial is handled safely.
7. A Quest camera frame is captured and JPEG-encoded.
8. Evidence uploads through USB reverse.
9. Unity remains on the same step during `processing`.
10. `passed` advances exactly one step.
11. `failed` does not advance and enables retry.
12. `inconclusive` shows capture guidance and enables retry.
13. Duplicate events do not advance a step twice.
14. Connection loss does not erase progress.
15. Pause, NAVIKA help and resume return to the correct step.
16. Step 4 completion shows the final validation summary.
17. Screen Cast and API traffic remain active together over the same cable.
18. A real Quest 3/3S test confirms camera access and capture orientation.

---

## 14. Required Handoff Evidence

The Unity team should provide:

- List of added/changed Unity files.
- Quest/Unity package versions.
- Android manifest camera-permission entry.
- Screen recording of all four steps.
- Example captured JPEG dimensions and orientation.
- Example validation request payload.
- Logs showing cursor/event IDs for one complete workflow.
- Results for permission denial, failed validation, retry and reconnect.
- `adb devices` output.
- `adb reverse --list` output.
- Confirmation that CastSurface/screen casting still operates unchanged.

Do not report the feature as CV-complete when using mock decisions. Report it
as:

```text
Validation transport and Quest camera pipeline complete; POC CV validator
pending/integrated.
```

Once the real server validator is connected and all four physical actions are
evaluated from captured evidence, report:

```text
End-to-end POC validation complete using the simulated service-marker workflow.
```
