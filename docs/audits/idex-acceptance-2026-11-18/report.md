# NAVIKA UI and AI acceptance review

> Subsequent retrieval/answer-generation fixes and new test results are documented in [the focused answer-quality report](../../../evaluation/reports/answer-quality-2026-11-18.md). This original acceptance audit records the earlier baseline; its routing/answer findings should be read alongside that follow-up. Other modules have not been reaccepted by the focused work.

**Assessment date:** 18 November 2026 (Asia/Kolkata). **Source:** `iDEX Radar Assistant Trials and Acceptance Criteria.pdf`, 9 pages, 44 cases.

**Decision: do not claim complete UI/AI acceptance yet.** The portal and several local services work, but the fault-routing gate fails, a live answer confused components, source-page citations are incomplete, and the deployed headset path is blocked. Several criteria require approved data, external delivery records or physical Unity/radar trials.

This is an engineering review of the supplied checkout and running instance, not contractual acceptance or an SME technical sign-off. “SOFTWARE VERIFIED” means the listed checks passed; it does not waive the remaining witness/baseline requirements. “GAP” is an observed defect or a missing required workflow. “PARTIAL” has implementation evidence but incomplete behavior/evidence. “TRIAL REQUIRED” and “EXTERNAL” are not claims that a feature is absent. “BLOCKED” identifies an integration trial this deployment cannot currently complete.

## What was actually tested

- Extracted and reconciled every TC-1 through TC-44, preserving the PDF page, steps, data and expected result in the workbook/JSON.
- Ran 47 existing backend test files against disposable storage. Pytest reported **640 passed, 136 failed, 157 subtests passed** in about 12 minutes. The XML has 676 top-level testcase nodes; 136 failure events span 40 functions. Subtest accounting means these are not 136 distinct product defects.
- Corrected an audit-fixture omission of root `parts.json`, then reran routing and visual suites: **94 failure events, 41 passed, 326 subtests passed**. All **20 visual-guide test functions passed** in this corrected run; the remaining 94 events are **92 catalogue-routing and two safety-routing failures**.
- Reran four storage/history failures alone in a fresh fixture: **4 failed**. These require investigation and are not explained by test-order effects.
- Ran six existing browser fixture suites: **5 passed, 1 failed**. The Documents fixture timed out; the actual authenticated Documents page loads all 22 files.
- Real headless Edge: sign-in, Home, Documents, Tools, Safety, Spares, Maintenance and logout work with no page JavaScript errors. Two old home-media requests return 404. Desktop screenshots were inspected; fixture Home checks also exercised 390–1920 px layouts.
- Live API: valid/invalid authentication, 401/403 boundaries, same-origin protection and logout revocation; reference lists, schedule, subsystem detail and gateway diagnostics.
- Four real informational AI requests in an audit-owned conversation, including a follow-up and unknown weather request; that conversation was removed using the normal API. No maintenance/fault query was submitted to create a test operational draft.
- Real English/Hindi TTS returned non-empty, decodable MP3; human comprehension was not scored. Both saved phrases are synthetic speech-test text and are not approved electrical specifications.
- Checked every one of the 22 document links; all respond, and all 21 PDFs have valid PDF headers. This does not establish complete readability, technical approval or revision applicability.
- Ran an isolated valid/invalid/duplicate historical-import probe. Operational records, stock, settings and model/data content were preserved.

Four existing files were excluded from the broad run: three import the production server, claim its worker and load AI models; one is the physical Quest cast E2E suite. See [run manifest](backend-test-run.json). No physical microphone-user corpus, headset movement/hand tracking, radar measurements, LAN/security architecture trial or printed/commercial handover was performed. Internet disconnection was not imposed on the user’s machine; local paths/offline settings are evidence, not a witnessed air-gap test.

## Priority findings and closure actions

| Priority / ID | Cases | Finding | Evidence / required closure |
|---|---|---|---|
| P1 F01 | TC-8,20,22,44 | Informational questions invoke corrective routing | 92 catalogue and two safety-routing failure events in the corrected run; live-catalogue FSU/TXPS reproduction returns corrective mode and an animation identity. **Close:** Fix the leading-intent/compound-intent distinction and rerun every catalogue name/alias and safety case. [Evidence](routing-reproduction.json) |
| P1 F02 | TC-8,9,10,11,20,22 | Generated answer confuses DRC and DRCU | The real DRC/PCR function question returned DRCU, SCP and Master/Slave Variac maintenance content. The corpus independently locates DRCU variac faults under TCU. **Close:** Apply exact component/subsystem evidence constraints and unsupported-claim checks; validate independent approved DRC/DRCU questions and follow-ups. [Evidence](live-checks.json) |
| P1 F03 | TC-4,10 | Answer citations do not open the exact source page | work_answer.evidence_sources drops unit/page and source URL; the browser renders name labels. Some canonical answers have no sources at all. **Close:** Carry document/revision/page/section and an authorized URL to the UI. Make citations actionable and verify approved answer/source pairs. [Evidence](../../../backend/work_answer.py) |
| P1 F04 | TC-2,12,19,21,26,38,43 | Headset deployment blocked by missing ADB | Gateway diagnostic_code=adb_bundle_missing; bundled adb.exe and an ADB PATH executable are absent; connected=false. **Close:** Supply the approved offline Platform Tools bundle; connect the delivered Quest and run state, rendering, synchronization, cast and recording trials. [Evidence](live-checks.json) |
| P1 F05 | TC-17,18,19,22 | Per-step visual coverage needs reconciliation | Of 1,211 current guide steps, 718 resolve only to a machine, 301 to a machine/part, and 192 to a full action. This is server mapping, not measured headset rendering. **Close:** Review each approved storyboard step. Map required parts/actions to actual APK assets and explicitly approve subsystem-only/text/proxy cases. [Evidence](source-inventory.json) |
| P1 F06 | TC-24 | No complete measurement-input/stale-data workflow found | Static specifications and narrative measurement fields exist; an authorized feed/import path with acquisition time, point identity and stale/disconnected state was not found. **Close:** Define the authorized input and implement timestamp/unit/component/stale-state validation; no unapproved live probing. [Evidence](../../../backend/subsystem_detail_service.py) |
| P1 F07 | TC-28,29 | Whole-application offline update and rollback not demonstrated | Content/storage backup and APK installation are present. A versioned workstation/server update/rollback process was not evidenced. Reingestion reloads the router but does not visibly rebuild the retriever snapshot. **Close:** Define signed-off offline knowledge and application release processes; verify applied content in retrieval and roll back a complete application version with records intact. [Evidence](../../../backend/rag_server.py) |
| P1 F08 | TC-27,30,31,32 | Four storage/history regression discrepancies reproduce | Fresh isolated rechecks fail unsafe-root expectations, approved guide-picture preservation, company history across migration/rollback, and company history after reset. **Close:** Investigate implementation versus current intended contracts; repair either the behavior or demonstrably obsolete expectations and rerun. No live data-loss claim is made. [Evidence](backend-tests-recovery-rechecks.log) |
| P1 F09 | TC-6,7,14,20,22,23,37 | Approved trial baselines and conditional scope approvals missing | No approved speech corpus, question/answer/source set, command list, manual revision register or full acceptance thresholds were supplied. TC-14 and TC-28 contain explicit scope-approval conditions. **Close:** Obtain SME-approved samples, expected results, witnesses and written scope approvals before formal scoring. [Evidence](test-cases.json) |
| P2 F10 | TC-42 | Bulk import silently accepts repeated identical rows | Two identical valid rows were both added. Three malformed rows were correctly skipped/reported. **Close:** Agree a duplicate policy, expose duplicate feedback/idempotency, and test the actual spreadsheet upload and header mapping. [Evidence](bulk-import-probe.json) |
| P2 F11 | TC-3,39,40,41 | Old test fixtures cannot validate several current routes | AST fixture namespaces omit Request/runtime_security/threading dependencies; the Documents fixture does not model the current combined-library request. Corrected visual fixture checks pass. **Close:** Repair test harness dependencies and data contracts, then rerun. Do not present these failures as confirmed production authorization or Documents-page failures. [Evidence](backend-tests.log) |
| P2 F12 | TC-2,4,23,32,34 | Readiness, traceability and audit completeness need finishing | /health remains ok while gateway is in error; two old media URLs return 404; manual revision/interval traceability is incomplete; several failure paths lack structured audit outcomes. **Close:** Add composite readiness reporting, remove/repair obsolete asset requests, reconcile manual/task revisions and prove an agreed audit event matrix. [Evidence](live-ui.json) |

## Current delivered configuration and limits

| Item | Observed |
|---|---|
| Host | Windows 11; Python 3.13.4; NVIDIA GeForce RTX 5060 Ti, 16,311 MiB; driver 610.88 |
| Backend | Loopback `127.0.0.1:8030`; /health ok; 12,381 chunks; 203 faults |
| Models | Local Ollama radar model available; English/Hindi speech output works in the smoke check |
| References | 11 subsystem entries; 22 documents; 215 spares; 38 recurring maintenance tasks |
| Active visual catalogue | Legacy parts.json: 10 machines, 149 parts, 146 actions; generated component catalogue inactive |
| Guide coverage | 203 guides, 1,211 steps: 192 full / 301 machine_part / 718 machine_only |
| Headset path | Gateway running but state=error, adb_bundle_missing, connected=false |

The guide match counts describe what the server can identify. They do not prove an installed Unity mesh, cue, animation or physical radar alignment. Subsystem-only instructions can be intentional; decide their acceptability against the approved storyboard.

## Module-by-module case matrix

| Module | Cases | Observed assessment counts |
|---|---|---|
| System Readiness and Source Data | TC-1, TC-2, TC-3, TC-4, TC-5 | TRIAL REQUIRED: 1, GAP: 1, SOFTWARE VERIFIED: 1, PARTIAL: 2 |
| Virtual Assistant and Manual Retrieval | TC-6, TC-7, TC-8, TC-9, TC-10, TC-11 | TRIAL REQUIRED: 1, PARTIAL: 4, GAP: 1 |
| AR Display and Interaction | TC-12, TC-13, TC-14, TC-15, TC-16, TC-17, TC-18, TC-19 | TRIAL REQUIRED: 5, PARTIAL: 2, BLOCKED: 1 |
| AI-Based Component and Fault Identification | TC-20, TC-21 | PARTIAL: 1, BLOCKED: 1 |
| Guided Maintenance and Records | TC-22, TC-23, TC-24, TC-25 | PARTIAL: 3, GAP: 1 |
| Integration, Archives and Cybersecurity | TC-26, TC-27, TC-28, TC-29, TC-30, TC-31, TC-32 | BLOCKED: 1, PARTIAL: 5, GAP: 1 |
| Training, Documentation and Product Support | TC-33, TC-34, TC-35, TC-36 | EXTERNAL: 3, PARTIAL: 1 |
| Inspection and Acceptance | TC-37, TC-38 | PARTIAL: 1, BLOCKED: 1 |
| Additional Product Capabilities | TC-39, TC-40, TC-41, TC-42, TC-43, TC-44 | PARTIAL: 3, GAP: 2, BLOCKED: 1 |

### System Readiness and Source Data

#### TC-1: Delivered system inventory and configuration

**TRIAL REQUIRED — P2.** PDF page 1. Owner: Shared: delivery / UI / AI / Unity.

**PDF expected result:** Workstation, headset, software and accessories match the approved supply list and are configured for the nominated radar.

**Validated:** Recorded the actual Windows/Python/GPU environment, running model, reference counts and deployed software paths.

**Not yet achieved / evidence still needed:** No approved bill of materials, radar serial identity, complete software release manifest or headset/accessory inventory was supplied. Reconcile actual delivery against those records.

**Evidence:** [source-inventory.json](source-inventory.json), [live-checks.json](live-checks.json).

#### TC-2: Application start-up and service health

**GAP — P1.** PDF page 1. Owner: UI / AI + headset integration.

**PDF expected result:** The virtual assistant, AR, AI, communication and storage services start successfully, and the maintenance interface opens without error.

**Validated:** Start_NAVIKA.exe starts after repairing its copied Python environment. The web page and /health respond; 12,381 chunks and 203 faults load. English/Hindi TTS returns decodable MP3.

**Not yet achieved / evidence still needed:** Overall service readiness is not achieved: /health reports ok while the Quest gateway reports adb_bundle_missing and connected=false. Supply the offline Android Platform Tools bundle, then verify communication and headset services as well as AI. Two legacy home media URLs also return 404, although the current home screen remains visible through other assets.

**Evidence:** [live-checks.json](live-checks.json), [live-ui.json](live-ui.json), [source-inventory.json](source-inventory.json).

#### TC-3: Authorised access and session control

**SOFTWARE VERIFIED — P2.** PDF page 1. Owner: UI / backend.

**PDF expected result:** Authorised users can access the assigned functions; invalid access is rejected and logout terminates the active session.

**Validated:** Real UI sign-in/sign-out succeeds; invalid account is rejected; an unauthenticated protected request returns 401; ordinary admin is denied superadmin settings with 403; a logged-out bearer token is rejected with 401. Cookie mutations without Origin are rejected.

**Not yet achieved / evidence still needed:** Witness the approved operator/admin role matrix. Existing account-management regression failures are listed separately; successful sign-in does not certify every account-management operation.

**Evidence:** [live-checks.json](live-checks.json), [live-ui.json](live-ui.json), [backend-tests.xml](backend-tests.xml).

#### TC-4: Radar manuals and source baseline

**PARTIAL — P1.** PDF page 1. Owner: AI data / UI + radar SME.

**PDF expected result:** The operation, maintenance and troubleshooting manuals are complete, readable and applicable to the nominated radar.

**Validated:** The real Documents page displays 22 records. All 22 document URLs respond successfully; all 21 PDF responses have valid PDF headers.

**Not yet achieved / evidence still needed:** File availability is not source approval or full readability. No signed source/revision/applicability register was supplied. Titles such as Manual 0 and Manual 102600000542 remain in the library. An SME must inspect representative sections and diagrams and confirm completeness/revisions for the nominated radar.

**Evidence:** [document-file-checks.json](document-file-checks.json), [live-ui.json](live-ui.json), [live-documents.png](screenshots/live-documents.png).

#### TC-5: Visual assets and component register

**PARTIAL — P1.** PDF page 1. Owner: AI asset identity / UI + Unity / radar SME.

**PDF expected result:** Photographs, schematics and 3D illustrations correspond to the correct internal and external radar components.

**Validated:** The live subsystem API lists 11 subsystems; the active visual catalogue contains 10 machines and 149 parts. Generated component-catalogue activation is false; the legacy parts catalogue is active.

**Not yet achieved / evidence still needed:** Different subsystem and machine counts are not automatically a defect, but must be reconciled against the agreed component list. No approved dimensional/label/identity comparison was available. Verify every in-scope asset and record deliberate omissions/proxies.

**Evidence:** [source-inventory.json](source-inventory.json), [live-checks.json](live-checks.json).


### Virtual Assistant and Manual Retrieval

#### TC-6: Speech-to-text recognition

**TRIAL REQUIRED — P1.** PDF page 1. Owner: UI / AI speech.

**PDF expected result:** Spoken queries are converted into text with correct recognition of the radar terminology and agreed user speech samples.

**Validated:** Offline Whisper implementation and STT regression tests were inspected/executed. This is software-path evidence, not a spoken-query accuracy measurement.

**Not yet achieved / evidence still needed:** No approved recorded users, accents/noise conditions, radar vocabulary transcripts or agreed scoring threshold were supplied. Run actual audio through the deployed STT, score exact terminology and transcription errors, and verify microphone behavior in the browser/headset.

**Evidence:** [backend-tests.xml](backend-tests.xml), [stt_module.py](../../../backend/stt_module.py), [test_stt_module.py](../../../backend/test_stt_module.py).

#### TC-7: Text-to-speech output

**PARTIAL — P1.** PDF page 2. Owner: UI / AI speech.

**PDF expected result:** The spoken response conveys the displayed instruction correctly, including component names, quantities and units.

**Validated:** Live English and Hindi requests returned successful, non-empty MP3s; PyAV decoded both. Samples include an acronym, a quantity/unit and a pin number.

**Not yet achieved / evidence still needed:** Human pronunciation/comprehension and consistency with approved instructions were not assessed. The saved phrases are synthetic speech test sentences, not assertions of actual DRC electrical specifications. Use SME-approved texts and listener scoring.

**Evidence:** [live-checks.json](live-checks.json), [tts-en.mp3](tts-en.mp3), [tts-hi.mp3](tts-hi.mp3), [backend-tests.xml](backend-tests.xml).

#### TC-8: Custom commands and domain vocabulary

**PARTIAL — P1.** PDF page 2. Owner: UI / AI; Unity for action commands.

**PDF expected result:** The specified custom commands and radar vocabulary invoke the intended application functions.

**Validated:** Fault/resource intent routing and domain handling have automated tests; browser text submission works. Known component acronyms are represented in the knowledge base.

**Not yet achieved / evidence still needed:** No approved custom-command/action list was supplied. Natural-language question answering does not prove commands such as next/back/open/recenter invoke the required UI or MR function. DRC/DRCU confusion also demonstrates a domain-identity weakness. Create a command-to-action test table and test every required command.

**Evidence:** [backend-tests.xml](backend-tests.xml), [live-checks.json](live-checks.json), [assistant_intents.py](../../../backend/assistant_intents.py).

#### TC-9: Context understanding and follow-up queries

**PARTIAL — P1.** PDF page 2. Owner: UI / AI.

**PDF expected result:** Responses retain the selected radar, component and maintenance-task context throughout the query sequence.

**Validated:** A real multi-turn conversation was exercised. The follow-up 'What is its function?' retained DRC/PCR context and produced a DRC signal-processing answer. Conversation persistence/ownership have regression coverage.

**Not yet achieved / evidence still needed:** The immediately preceding answer substituted DRCU/variac content for the DRC request, so this dialogue cannot be accepted as a correct sequence. No approved dialogue suite was supplied. Test pronouns, subsystem changes, step references, language changes and safety-critical follow-ups against approved expected answers.

**Evidence:** [live-checks.json](live-checks.json), [backend-tests.xml](backend-tests.xml).

#### TC-10: Manual retrieval and source identification

**GAP — P1.** PDF page 2. Owner: UI / AI retrieval and citations.

**PDF expected result:** The retrieved information and displayed response correspond to the relevant section of the approved radar manual.

**Validated:** Live answers expose document-name source labels. Retrieval preserves source/unit metadata internally, but work_answer.evidence_sources only emits name/subsystem/section; the browser renders labels rather than source links.

**Not yet achieved / evidence still needed:** The operator cannot reliably open the exact cited manual/page from an answer. The DRC request also returned content about another component. Preserve document ID, revision, page/section and an authorized source URL through retrieval, API and UI; then validate technical relevance against an approved question/source set.

**Evidence:** [live-checks.json](live-checks.json), [work_answer.py](../../../backend/work_answer.py), [retrieval.py](../../../backend/retrieval.py), [script.js](../../../web/script.js).

#### TC-11: Text interaction and input fallback

**PARTIAL — P1.** PDF page 2. Owner: UI / AI.

**PDF expected result:** Users can submit queries by text and receive the corresponding maintenance guidance within the selected task.

**Validated:** Real text queries return responses, and the Assistant UI fixture suite passes keyboard/send/answer-card checks. Out-of-domain weather was refused rather than invented.

**Not yet achieved / evidence still needed:** Input fallback exists, but corresponding technical guidance is not consistently correct: the DRC sample drifted to DRCU. Verify explicit radar/component/task selection remains attached to the query and run the approved maintenance question set.

**Evidence:** [live-checks.json](live-checks.json), [test_assistant_answer.cjs.log](test_assistant_answer.cjs.log).


### AR Display and Interaction

#### TC-12: AR headset application and rendering

**TRIAL REQUIRED — P1.** PDF page 2. Owner: Unity / headset team; UI / AI support.

**PDF expected result:** The AR application runs on the supplied headset and displays the radar model, annotations and assistant canvas correctly.

**Validated:** A distributed Unity APK and server subsystem/assistant interfaces exist. Their presence does not establish headset rendering.

**Not yet achieved / evidence still needed:** No connected headset trial was performed, and ADB is missing. Verify delivered headset model, installed APK identity, radar scene, annotations and assistant canvas on the actual device.

**Evidence:** [live-checks.json](live-checks.json), [README.md](../../../visual_guide_apk/README.md).

#### TC-13: Spatial identification and scene mapping

**TRIAL REQUIRED — P1.** PDF page 2. Owner: Unity / spatial mapping; AI support if identification is used.

**PDF expected result:** The system identifies the selected radar scene and associates the relevant component with its physical location.

**Validated:** Backend QR/subsystem identification interfaces exist. Camera validation is explicitly a marker-based POC.

**Not yet achieved / evidence still needed:** QR identity and a digital model do not prove surveyed physical spatial mapping. No physical radar, reference points, lighting/position trials or alignment measurements were available. Validate the exact agreed identification/mapping method with the Unity team.

**Evidence:** [visual_transport.py](../../../backend/visual_transport.py), [validation_service.py](../../../backend/validation_service.py), [backend-tests.xml](backend-tests.xml).

#### TC-14: MR content placement and viewing stability

**TRIAL REQUIRED — P1.** PDF page 3. Owner: Unity / MR presentation.

**PDF expected result:** MR content remains stable and usable within the supported viewing envelope and can be predictably recentered. Persistent registration to a physical radar is not claimed under this revised scope.

**Validated:** The PDF expressly describes user-relative placement/recentering and makes replacement of persistent physical anchoring conditional on formal approval.

**Not yet achieved / evidence still needed:** Obtain that scope approval. Test model/panel stability during head movement, viewing angles and recentering on the delivered headset. Backend tests cannot establish comfort, stability or persistence.

**Evidence:** [test-cases.json](test-cases.json).

#### TC-15: MR menu, Subsystem Explorer and AI Assistant workflow

**TRIAL REQUIRED — P1.** PDF page 3. Owner: Unity MR UI; AI server integration.

**PDF expected result:** The user can navigate the supported MR modes and the active component/maintenance step remains consistent when returning to the guidance view.

**Validated:** Server guide state is authoritative and the browser/server expose subsystem and assistant functions; guide-state tests exist.

**Not yet achieved / evidence still needed:** This case concerns the MR main menu, Subsystem Explorer, assistant panel and return to an active guide, not the web sidebar. Execute the exact headset navigation storyboard and verify component/step state survives every transition.

**Evidence:** [backend-tests.xml](backend-tests.xml), [visual_guide_service.py](../../../backend/visual_guide_service.py).

#### TC-16: Free-hand UI interaction and selection

**TRIAL REQUIRED — P1.** PDF page 3. Owner: Unity / headset interaction.

**PDF expected result:** Supported hand interactions select and operate the intended UI controls reliably without requiring a physical controller.

**Validated:** No physical hand-tracking test was performed; browser click tests do not cover this criterion.

**Not yet achieved / evidence still needed:** On the delivered headset test close poke, far ray, parts/procedure controls and representative working positions without controllers. Record success/retry rates against the agreed criterion.

**Evidence:** [test-cases.json](test-cases.json).

#### TC-17: Visual attention guidance and component cues

**PARTIAL — P1.** PDF page 4. Owner: AI component mapping + Unity cues.

**PDF expected result:** The correct component and required action are visually identifiable through the configured highlight/X-Ray/label/callout cues for each active step.

**Validated:** Current guide mapping was enumerated: 1,211 steps; 192 full matches, 301 machine_part matches and 718 machine_only matches. Unsafe context-derived animations have dedicated tests. All 20 visual-guide test functions in the corrected fixture pass; the initial missing-catalogue fixture failures are superseded.

**Not yet achieved / evidence still needed:** A machine_only step does not establish a specific component cue. Some steps legitimately describe subsystem-wide actions; review them against the approved storyboard rather than marking all as defects. Physically verify required outline/X-Ray/label/callout/pulse behavior and cue changes for every in-scope mapped step.

**Evidence:** [source-inventory.json](source-inventory.json), [backend-tests.xml](backend-tests.xml), [test_visual_guide_animation_safety.py](../../../backend/test_visual_guide_animation_safety.py).

#### TC-18: Digital Twin component exploration and part identification

**PARTIAL — P1.** PDF page 4. Owner: Unity Digital Twin + AI catalogue / UI.

**PDF expected result:** The selected subsystem Digital Twin opens and each configured part can be identified through the implemented parts list, visual highlighting, labels and authored animations.

**Validated:** The active parts catalogue provides 10 machines, 149 parts and 146 authored catalogue actions. Server model/part lookup and mapping tests exist.

**Not yet achieved / evidence still needed:** Catalogue membership is not proof of a selectable mesh or authored animation in the installed APK. Reconcile the configured parts list with the headset asset export, confirm labels/X-Ray/highlights and narration, and identify deliberate logical/proxy parts.

**Evidence:** [source-inventory.json](source-inventory.json), [backend-tests.xml](backend-tests.xml), [parts_catalog.py](../../../backend/parts_catalog.py).

#### TC-19: AI Assistant to MR visual-guidance synchronisation

**BLOCKED — P1.** PDF page 4. Owner: UI / AI + Unity integration.

**PDF expected result:** For every active guide step, the server and MR application present the same subsystem/component, instruction and step state without skipping or cross-mapping.

**Validated:** Server state/events, request identities and step sequencing have automated coverage. Approved fault guides are generated for all 203 faults.

**Not yet achieved / evidence still needed:** Live Web-to-MR synchronization was not established: ADB is absent and no headset is connected. After fixing deployment, trace one case through several steps and compare instruction, component ID, audio, labels, highlight and actual animation on both sides. Mapping coverage alone is insufficient.

**Evidence:** [live-checks.json](live-checks.json), [source-inventory.json](source-inventory.json), [backend-tests.xml](backend-tests.xml).


### AI-Based Component and Fault Identification

#### TC-20: Fault identification and classification (text + visual validation scope)

**PARTIAL — P1.** PDF page 4. Owner: AI routing / vision + UI.

**PDF expected result:** Known text faults resolve to the correct approved diagnosis. Camera-based results are accepted only within the explicitly approved POC scope until a radar-trained dataset/model is available.

**Validated:** The deterministic fault-catalogue and safety-routing suites were executed. The vision implementation and UI explicitly label service-marker validation as POC; its model classes include substitute marker/pen objects.

**Not yet achieved / evidence still needed:** The deterministic release gate currently fails (92 catalogue failure events and two safety-routing failures). Correct that routing defect and execute approved known/unknown fault trials. Camera validation remains a declared marker/pen POC; do not claim radar-trained production recognition. Formal POC scope approval and representative camera cases were not supplied.

**Evidence:** [backend-tests.xml](backend-tests.xml), [validation_service.py](../../../backend/validation_service.py), [validation_workflows.json](../../../data/validation_workflows.json), [index.html](../../../web/index.html).

#### TC-21: AI output to assistant and AR integration

**BLOCKED — P1.** PDF page 5. Owner: AI output contract + Unity integration.

**PDF expected result:** The AI result is transmitted to the virtual assistant and associated AR component with the correct component and fault identity.

**Validated:** AI responses carry guide/component/fault metadata, and direct subsystem detail lookup succeeds in the live API. Unit tests cover visual output contracts.

**Not yet achieved / evidence still needed:** No live AR consumption was observed. Verify selected case identity, component and model/APK version through the assistant and actual overlay, including unmapped or ambiguous outputs. Missing ADB prevents this deployment trial.

**Evidence:** [live-checks.json](live-checks.json), [backend-tests.xml](backend-tests.xml), [visual_guide_service.py](../../../backend/visual_guide_service.py).


### Guided Maintenance and Records

#### TC-22: Sequential maintenance and tool guidance

**PARTIAL — P1.** PDF page 5. Owner: UI / AI maintenance guidance + radar SME.

**PDF expected result:** Maintenance guidance follows the approved sequence and identifies the tools and test equipment required for each step.

**Validated:** The UI renders ordered procedure cards with safety/tool/check sections; its fixture suite passes. Fixed fault answers and structured guide sequences exist.

**Not yet achieved / evidence still needed:** No SME-approved storyboard/tool/test-equipment comparison was performed for every branch/step. General generated guidance cannot be accepted while component drift remains. Review source-grounded step order, required safety checks and exact tool recommendations; do not equate an available numbered list with approved guidance.

**Evidence:** [test_assistant_answer.cjs.log](test_assistant_answer.cjs.log), [backend-tests.xml](backend-tests.xml), [work_answer.py](../../../backend/work_answer.py).

#### TC-23: Manual-based maintenance schedule

**PARTIAL — P1.** PDF page 5. Owner: UI / backend / AI data + radar SME.

**PDF expected result:** Maintenance schedules and due tasks correspond to the applicable radar-manual instructions and entered maintenance records.

**Validated:** The live scheduler exposes 38 tasks and supports daily, weekly, monthly, quarterly, half-yearly and annual date recurrence. Maintenance UI fixture checks and backend date/completion tests were executed.

**Not yet achieved / evidence still needed:** The scheduler is calendar-based; an operating-hours/counter-driven path was not found. Task-to-manual revision/section traceability and approved due/not-due examples are still required. Implement counter support if the approved intervals require it; do not assume it is required for every task.

**Evidence:** [live-checks.json](live-checks.json), [source-inventory.json](source-inventory.json), [test_maintenance_page.cjs.log](test_maintenance_page.cjs.log), [maintenance_schedule.py](../../../backend/maintenance_schedule.py).

#### TC-24: Voltage and current information

**GAP — P1.** PDF page 5. Owner: UI / backend interface; radar / instrumentation input owner.

**PDF expected result:** Displayed voltage and current information corresponds to the selected component and approved reference or input, with correct units.

**Validated:** Reference specifications and subsystem parameter rows can display voltage/current units. Logbook forms accept descriptions of measurements.

**Not yet achieved / evidence still needed:** No authorized measurement-feed/import workflow with point identity, acquisition time and stale/disconnected indication was found. Static specifications are not the full requested measurement behavior. Define the approved input contract and implement/reference-test units, selected component, timestamp and feed interruption.

**Evidence:** [subsystem_detail_service.py](../../../backend/subsystem_detail_service.py), [rag_server.py](../../../backend/rag_server.py), [index.html](../../../web/index.html).

#### TC-25: Automatic defect and interaction records

**PARTIAL — P1.** PDF page 5. Owner: UI / backend / AI records + recording integration.

**PDF expected result:** Defects, user interactions, maintenance actions and recordings are stored against the correct radar, component and maintenance session.

**Validated:** Known fault and eligible procedure responses create Logbook drafts; conversations and guide/validation state have persistence. Logbook UI fixture checks pass and backend record tests were executed.

**Not yet achieved / evidence still needed:** A complete case-to-radar/component/session-to-recording replay was not demonstrated. Creating a draft is not evidence that physical maintenance was completed. Verify identity links, actor/time, completion behavior and playback using a witnessed approved task; headset recording is currently blocked.

**Evidence:** [test_logbook_page.cjs.log](test_logbook_page.cjs.log), [backend-tests.xml](backend-tests.xml), [rag_server.py](../../../backend/rag_server.py).


### Integration, Archives and Cybersecurity

#### TC-26: Headset and workstation communication

**BLOCKED — P1.** PDF page 5. Owner: UI / AI transport + Unity / deployment.

**PDF expected result:** The headset and workstation exchange user inputs, AI results, annotations and maintenance status correctly during the integrated workflow.

**Validated:** The local gateway process responds and provides diagnostic status.

**Not yet achieved / evidence still needed:** It explicitly reports state=error, diagnostic_code=adb_bundle_missing, connected=false and zero active reverse connections. Add the correct offline ADB bundle and test simultaneous inputs/results/annotations/state traffic, continuity, delay and error recovery on the actual link.

**Evidence:** [live-checks.json](live-checks.json), [source-inventory.json](source-inventory.json).

#### TC-27: Local archive and maintenance-case retrieval

**PARTIAL — P2.** PDF page 5. Owner: UI / backend archive.

**PDF expected result:** The local NAVIKA archive returns the correct maintenance case, metadata and associated evidence without requiring an external archive server.

**Validated:** Local Logbook/history/library storage and search/filter APIs exist. Logbook fixture checks and archive/import/storage tests were executed.

**Not yet achieved / evidence still needed:** No witnessed archive/retrieve/replay comparison of the complete radar/component/session/evidence metadata was performed. Confirm the approved case search fields, date/status filtering, retention and recording association against original records. Company-history preservation checks also fail in isolated recovery rechecks; resolve that discrepancy before claiming complete archival recovery.

**Evidence:** [backend-tests.xml](backend-tests.xml), [test_logbook_page.cjs.log](test_logbook_page.cjs.log), [logbook.py](../../../backend/logbook.py), [conversations.py](../../../backend/conversations.py).

#### TC-28: Authorised offline/local update and synchronisation

**PARTIAL — P1.** PDF page 6. Owner: UI / AI content updates + deployment.

**PDF expected result:** Authorised local updates are applied without internet/private-cloud dependency, with traceable version/content identity and no loss of local records. Application update/rollback is scored separately under TC-35.

**Validated:** Controlled local fault/reference editing, backups, content reload and offline import/export mechanisms exist. Storage/import suites were executed on disposable data.

**Not yet achieved / evidence still needed:** The PDF makes replacement of private-cloud synchronization conditional on contractual approval. Imported archive data is not automatically a RAG knowledge update. Produce the approved versioned knowledge-package process, prove local records are preserved and verify newly ingested content reaches the in-memory retriever. The reingest endpoint reloads the fault router but does not visibly rebuild the retriever's in-memory snapshot.

**Evidence:** [backend-tests.xml](backend-tests.xml), [rag_server.py](../../../backend/rag_server.py), [retrieval.py](../../../backend/retrieval.py), [import_store.py](../../../backend/import_store.py).

#### TC-29: Controlled knowledge update and application version management

**GAP — P1.** PDF page 6. Owner: UI / AI release and deployment.

**PDF expected result:** Knowledge content can be updated under access control. Application version install/rollback must also succeed before the complete test case is accepted.

**Validated:** Content backup/recovery and storage lifecycle rollback exist; the Quest APK installer can compare/install a local build.

**Not yet achieved / evidence still needed:** No complete workstation/server application-version package install, recorded version and rollback workflow was evidenced. Storage reset rollback and an APK reinstall do not establish whole-application version management. Deliver and test a versioned offline application release/update/rollback procedure preserving working configuration and records.

**Evidence:** [platform_recovery.py](../../../backend/platform_recovery.py), [visual_guide_app.py](../../../backend/visual_guide_app.py), [Program.cs](../../../Tools/NavikaLauncher/Program.cs).

#### TC-30: Communication and data access protection

**PARTIAL — P1.** PDF page 6. Owner: UI / backend security + approved deployment architecture.

**PDF expected result:** Communication and access controls conform to the approved security architecture and prevent unauthorised access to system data.

**Validated:** Live protected access, superadmin denial, same-origin mutation checks and logout revocation work. Loopback-only server binding, role/device controls and security tests exist.

**Not yet achieved / evidence still needed:** Not every security regression passed; inspect the failure appendix. No approved security architecture/role matrix was supplied. Verify actual exposed interfaces and the local-loopback trust policy against that design. Do not add a remote/network deployment assumption to a localhost-only result.

**Evidence:** [live-checks.json](live-checks.json), [backend-tests.xml](backend-tests.xml), [runtime_security.py](../../../backend/runtime_security.py), [rag_server.py](../../../backend/rag_server.py).

#### TC-31: Connection loss, restart and recovery

**PARTIAL — P1.** PDF page 6. Owner: UI / backend recovery + Unity transport.

**PDF expected result:** A communication or application interruption is indicated, and restoration recovers the saved maintenance case and associated records.

**Validated:** Guide state persistence, request-id handling, reconnect/resync and lifecycle recovery have software tests. Conversation history is durable rather than only browser memory.

**Not yet achieved / evidence still needed:** A real interruption/restart/reopen trial with a saved maintenance case and headset was not performed. Review recovery-test failures; then demonstrate UI disconnection indication, restored task state and intact records across the delivered-process restart. Four targeted storage/history checks reproduce in a fresh fixture: unsafe-root expectation, approved guide-image preservation, company history after migration/rollback and company history after reset. These are unresolved regression/contract discrepancies; this audit did not demonstrate live operational data loss.

**Evidence:** [backend-tests.xml](backend-tests.xml), [visual_guide_service.py](../../../backend/visual_guide_service.py), [visual_transport.py](../../../backend/visual_transport.py), [platform_recovery.py](../../../backend/platform_recovery.py).

#### TC-32: Audit, error and backup monitoring

**PARTIAL — P1.** PDF page 6. Owner: UI / backend operations.

**PDF expected result:** Application errors, access events, updates, archives and backup operations are recorded with the relevant time, identity and outcome.

**Validated:** Application logs, privileged-action audit records, account/reference backups and journalled lifecycle operations exist. Logs include timestamps and selected actor/target details.

**Not yet achieved / evidence still needed:** The audit event shape does not require a structured outcome and normal login failures are not comprehensively appended by the login route. Several failure returns bypass an audit append. A single trace proving every agreed login/task/update/archive/backup/error event and backup status was not demonstrated. Define the required event matrix and close coverage gaps.

**Evidence:** [audit_log.py](../../../backend/audit_log.py), [rag_server.py](../../../backend/rag_server.py), [platform_recovery.py](../../../backend/platform_recovery.py), [backend-tests.xml](backend-tests.xml).


### Training, Documentation and Product Support

#### TC-33: Onsite training delivery

**EXTERNAL — P2.** PDF page 7. Owner: Training / project delivery.

**PDF expected result:** Onsite training is completed for 5 Navy/BEL personnel over 5 days, covering operation and troubleshooting of the supplied system.

**Validated:** This requires onsite delivery for five Navy/BEL personnel over five days; application source cannot establish it.

**Not yet achieved / evidence still needed:** Supply the agreed programme, attendance, issued materials and completion sign-off. UI/AI team should provide its operator and troubleshooting training material.

**Evidence:** [test-cases.json](test-cases.json).

#### TC-34: Printed and PDF documentation handover

**PARTIAL — P2.** PDF page 7. Owner: UI / AI documentation + project delivery.

**PDF expected result:** One printed English operator/training manual set and one PDF set are supplied, together with technical documentation matching the delivered system.

**Validated:** README, architecture/security/storage guides, knowledge-transfer material and PDF technical guides exist in the repository.

**Not yet achieved / evidence still needed:** An assembled version-matched operator/training PDF set and printed English manual handover were not verified. Existing documents contain historical behavior alongside current behavior; reconcile with the delivered version and document limitations, recovery, interfaces and the current login/headset workflow.

**Evidence:** [README.md](../../../README.md), [AI Project KT.md](../../../AI Project KT.md), [PHASE1_SECURITY.md](../../../docs/PHASE1_SECURITY.md), [test-cases.json](test-cases.json).

#### TC-35: Warranty arrangements

**EXTERNAL — P2.** PDF page 7. Owner: Commercial / project delivery.

**PDF expected result:** A 12-month warranty is provided for the supplied system in accordance with the agreed warranty terms.

**Validated:** The criterion requests a 12-month warranty; this is not established by UI or AI code.

**Not yet achieved / evidence still needed:** Supply signed scope, commencement event, exclusions, support contact and agreed warranty terms.

**Evidence:** [test-cases.json](test-cases.json).

#### TC-36: AMC and lifecycle support

**EXTERNAL — P2.** PDF page 7. Owner: Commercial / lifecycle support.

**PDF expected result:** A 5-year AMC and lifecycle-support arrangement is provided in accordance with the agreed scope and terms.

**Validated:** The criterion requests a five-year AMC/lifecycle-support arrangement; application functionality does not establish it.

**Not yet achieved / evidence still needed:** Supply the agreed contract covering software/dependencies, maintenance responsibilities, spares and obsolescence/service provisions.

**Evidence:** [test-cases.json](test-cases.json).


### Inspection and Acceptance

#### TC-37: QAP, ATP and trial readiness

**PARTIAL — P1.** PDF page 7. Owner: QA / project lead + UI / AI / Unity.

**PDF expected result:** Inspection and trial procedures are mutually agreed, and the required configuration, test data and acceptance criteria are available before execution.

**Validated:** All 44 supplied cases were extracted into a traceable matrix, with reproducible software evidence and explicit limitations.

**Not yet achieved / evidence still needed:** This audit is not a mutually approved QAP/ATP or acceptance sign-off. Approve the configuration, reference baselines, sample data, thresholds and conditional scope changes, assign witnesses/owners and resolve blockers before the trial. The PDF's TC-28 reference to TC-35 for application rollback appears inconsistent: TC-35 is warranty, while TC-29 covers version management.

**Evidence:** [test-cases.json](test-cases.json), [acceptance-criteria-extracted.txt](acceptance-criteria-extracted.txt).

#### TC-38: Final integrated user trial

**BLOCKED — P1.** PDF page 7. Owner: Joint UI / AI / Unity / radar trial.

**PDF expected result:** The complete radar-maintenance workflow operates successfully through component identification, virtual assistance, AR guidance, maintenance recording and retrieval; trial results and acceptance records are completed.

**Validated:** Individual software paths are implemented and several UI/live API checks succeed.

**Not yet achieved / evidence still needed:** No end-to-end identification > question > MR guide > maintenance record > archive/replay trial was completed. Missing ADB, absent physical trial evidence and the demonstrated AI component mismatch prevent an integrated acceptance claim. Execute with approved scenario/users/witnesses after closing those issues.

**Evidence:** [live-checks.json](live-checks.json), [live-ui.json](live-ui.json), [backend-tests.xml](backend-tests.xml).


### Additional Product Capabilities

#### TC-39: Superadmin control and append-only audit trail

**PARTIAL — P1.** PDF page 8. Owner: UI / backend privileged controls.

**PDF expected result:** Only authorised superadmin actions succeed and each privileged action is recorded with traceable identity/time/outcome.

**Validated:** Ordinary admin is denied privileged settings in the live API; protected control-room routes and append-mode audit storage exist. Superadmin regression tests were executed.

**Not yet achieved / evidence still needed:** Several privileged-control tests cannot exercise their intended assertions because old AST fixtures omit current runtime/request dependencies and return setup errors or HTTP 500. Repair those fixtures and rerun authorized/unauthorized actions with identity/time/outcome evidence. Live ordinary-admin denial is confirmed. Append-mode logging is not tamper-proof; stronger immutability is only required if the approved design demands it.

**Evidence:** [live-checks.json](live-checks.json), [backend-tests.xml](backend-tests.xml), [audit_log.py](../../../backend/audit_log.py), [rag_server.py](../../../backend/rag_server.py).

#### TC-40: Runtime settings and site branding control

**PARTIAL — P2.** PDF page 8. Owner: UI / backend configuration.

**PDF expected result:** Approved runtime/site settings persist and affect the application without modifying source code or exposing the function to unauthorised users.

**Validated:** Runtime schema/value settings, feature flags, announcements and branding upload/reset routes are implemented; values are loaded through settings_store. The live application renders branding and operational pages.

**Not yet achieved / evidence still needed:** Approved setting/flag/logo values were not supplied and live configuration was intentionally preserved during this audit. Complete the isolated privileged save/reopen/apply tests, investigate current regressions, and distinguish settings that require restart from changes expected immediately.

**Evidence:** [backend-tests.xml](backend-tests.xml), [settings_store.py](../../../backend/settings_store.py), [rag_server.py](../../../backend/rag_server.py), [live-ui.json](live-ui.json).

#### TC-41: Spare-parts catalogue and usage analytics

**PARTIAL — P2.** PDF page 8. Owner: UI / backend spares analytics + reference-data owner.

**PDF expected result:** The application presents the correct spare-parts catalogue and produces traceable usage analytics from the maintenance/fault data.

**Validated:** The live reference API returns 215 spares and analytics returns six part groups / three subsystem groups; the real Spares page opens. Catalogue/stock/analytics suites were executed.

**Not yet achieved / evidence still needed:** Counts are availability evidence, not an approved catalogue match. Reconcile part identities/quantities and each usage aggregation against the approved fault/procedure and maintenance records. Investigate any spares-related regression failures in the test appendix.

**Evidence:** [live-checks.json](live-checks.json), [live-ui.json](live-ui.json), [backend-tests.xml](backend-tests.xml), [spare_parts.py](../../../backend/spare_parts.py).

#### TC-42: Logbook bulk import

**GAP — P2.** PDF page 8. Owner: UI / backend logbook import.

**PDF expected result:** Valid historical records are imported with correct field mapping and validation feedback; invalid records are rejected or clearly reported.

**Validated:** An isolated real import function accepted valid rows and reported invalid date, missing description and non-record rows. Two identical valid input rows were both imported, with no duplicate warning. The Logbook UI fixture suite passes.

**Not yet achieved / evidence still needed:** Duplicate detection/reporting is not implemented in this bulk-import path. Agree whether identical records are duplicates or legitimate repeated events, then implement the approved warning/rejection/idempotency rule. Also witness actual template/header mapping at the HTTP upload boundary; the direct-function check does not certify the whole upload path.

**Evidence:** [bulk-import-probe.json](bulk-import-probe.json), [test_logbook_page.cjs.log](test_logbook_page.cjs.log), [logbook.py](../../../backend/logbook.py).

#### TC-43: Quest screen cast for supervision and training

**BLOCKED — P1.** PDF page 8. Owner: UI casting + gateway / headset integration.

**PDF expected result:** The browser displays the current Quest view with acceptable continuity and keeps screen casting separate from the visual-guidance data contract.

**Validated:** The Screen Cast browser fixture suite passes using generated H.264 and mocked device responses; it exercises the browser decoder/renderer without a headset.

**Not yet achieved / evidence still needed:** Real display/record/replay continuity is blocked by missing ADB and no connected Quest. Restore the approved USB path, verify actual frame continuity and recording/playback, and confirm casting remains separate from the MR instruction/state contract.

**Evidence:** [test_screen_cast_page.cjs.log](test_screen_cast_page.cjs.log), [live-checks.json](live-checks.json), [quest-gateway.mjs](../../../screen_copy_web/gateway/quest-gateway.mjs).

#### TC-44: Fault-catalog data-quality gate

**GAP — P1.** PDF page 9. Owner: AI catalogue / routing QA.

**PDF expected result:** The curated fault catalogue passes the agreed routing/data-quality threshold with no unresolved critical safety-routing errors.

**Validated:** Release gate executed and failed: 92 fault-catalogue failure events plus two safety-routing failures remain in the corrected fixture. Direct production-catalogue reproduction classifies informational FSU/TXPS questions as corrective and returns maintenance/animation identity.

**Not yet achieved / evidence still needed:** Do not accept TC-44. Correct leading informational versus corrective intent, preserve genuine compound repair requests, and rerun the complete catalogue/alias/safety gate. These failures are independent of the separate DRC/DRCU generated-answer defect.

**Evidence:** [backend-tests-rechecks.xml](backend-tests-rechecks.xml), [backend-tests-rechecks.log](backend-tests-rechecks.log), [routing-reproduction.json](routing-reproduction.json).

## Approval and specification clarifications

- TC-14 permits the user-relative placement criterion to replace persistent physical anchoring **only if formally approved**. This review does not infer that approval.
- TC-28 replaces private-cloud synchronization with offline/local updates **only after contractual scope approval**.
- TC-20 explicitly distinguishes known text faults from approved camera POC validation. Marker/pen POC results cannot be labelled radar-trained CV.
- TC-28 refers application update/rollback to TC-35, but TC-35 is warranty; TC-29 is the actual application-version-management case. Resolve this reference in the approved ATP.
- The PDF supplies expected behavior but no complete numerical speech/latency/accuracy/casting thresholds. No percentage acceptance score has been invented.

## Recommended work order

1. Resolve the deterministic intent-routing failures and DRC/DRCU evidence confusion; rerun the catalogue/safety gate and an SME-reviewed component question suite.
2. Add actionable revision/page citations and reconcile the source baseline, manuals, task intervals and approved component storyboard.
3. Restore offline ADB deployment and run the shared Unity/headset synchronization, interaction, cast and record/replay trials.
4. Investigate the four isolated storage/history discrepancies; repair obsolete test fixtures and establish a green reproducible software gate.
5. Complete the measurement input/stale-state workflow, versioned application update/rollback and agreed import-duplicate/audit behavior.
6. Execute approved human speech, maintenance, physical MR and integrated trials, then assemble version-matched delivery/training and contractual evidence.

## Evidence index

- [Filterable Excel matrix](acceptance-matrix.xlsx) — all 44 cases, original steps/data/results, ownership, assessment and actions; separate findings and test sheets.
- [CSV matrix](acceptance-matrix.csv) and [machine-readable matrix](acceptance-matrix.json).
- [Test failure review](test-failure-review.md) and [structured test results](test-results-summary.json).
- [Live API/AI/TTS results](live-checks.json), [real browser results](live-ui.json), [fixture UI results](browser-tests.json), [screenshots](screenshots/).
- [Source/mapping inventory](source-inventory.json), [document link checks](document-file-checks.json), [routing reproduction](routing-reproduction.json), [bulk-import probe](bulk-import-probe.json).
- [Exact extracted PDF cases](test-cases.json) and [full extracted text](acceptance-criteria-extracted.txt).

Acceptance PDF SHA-256: `f7250c1b6eebaa1cc0b89c4df52ccb79103d77be880f104a4b631f39568eb274`. Application source was reviewed, not changed to make tests pass. The earlier launcher/environment/password repair belongs to the preceding support task.
