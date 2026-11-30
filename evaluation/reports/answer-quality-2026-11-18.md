# Retrieval and answer-generation improvement results

**18 November 2026. Scope: radar knowledge retrieval, question intent, follow-up context and grounded answer generation.**

The measured evidence-selection checks improved and the previously demonstrated DRC/DRCU mix-up is prevented by exact identity filtering. The informational-versus-repair routing gate now passes. These results do not establish zero hallucinations or certified radar accuracy.

## Measured results

| Check | Result | What it means |
|---|---|---|
| Original retrieval dataset | 154/202 before → 202/202 after | Expected field/source/component evidence is present, or unsupported evidence is rejected. |
| Additional retrieval questions | 61/61 | Extra full-name/paraphrase/unsupported questions, outside the original tuning set. |
| Focused automated regressions | 150 functions; 0 failed | Includes grounding, exact identifiers, dialogue persistence and catalogue-wide intent routing. Pytest also reports 218 passing subtests. |
| Model answer evaluation | 50 cases | 41 domain questions and 9 unsupported questions. |
| Unsupported model questions | 9/9 refused | No invented weather, account data or nonexistent component facts in this set. |
| Current deterministic answer guards | 0 failing answers | Checks numbers, identifiers, acronym expansions, selected power-path entities and explicit safety prerequisites; does not establish semantic truth. |
| Extra model scenarios | 12 | DRC spelling/full name, follow-up, topic change, unknown voltage/count, Hindi/Hinglish, GPB/PCR procedures and UPS precautions. |

The final answer run freshly evaluated 2 cases through the generation path and revalidated 48 prior local-model answers only when the entire evidence prompt was identical and all current guards passed. A no-evidence refusal or deterministic source-conflict response does not require an Ollama call. Earlier intermediate runs are retained for diagnosis; use `release-validated.json`, `release-holdout.json` and `summary.json` as the final results.

## What changed

1. Exact component boundaries: DRC is distinct from DRCU, PCR from CPR, and PAU-I from PAU-II. Lowercase/full-name inputs preserve the same identity.
2. Subsystem filtering and definition ranking: unrelated subsystem records and repetitive repair tables no longer dominate a component-function question. Passive definitions in manuals remain eligible.
3. Structured reference coverage: existing subsystem descriptions omitted by older ingestion are indexed in memory without changing the persisted vector database. Exact input/output/weight records are considered even when semantic top-k misses them.
4. Scope-aware follow-ups: pronouns resolve to the nearest named topic. A new short named question does not inherit unrelated earlier turns.
5. Grounded generation: both initial and reviewed answers are checked for unsupported names, quantities, acronym expansions and source safety prerequisites. Temperature stays at zero on retries. Empty/truncated outputs and model connection errors do not return an unfinished procedure or raw exception.
6. Source conflict handling: contradictory values for the same field/entity are reported. Different PAU variants and descriptive versus numeric sensor fields are not falsely treated as conflicts.
7. Safe definition fallback: when generation fails validation, a clearly supported defining sentence can be returned verbatim in English. Unsupported questions still get a clear limited response.
8. Informational routing: “What is FSU Global Failure?” no longer automatically selects a corrective procedure/animation; genuine compound repair requests remain corrective.
9. Chunk provenance: supplemental page/section metadata is preserved in retrieval/model context. Full clickable manual-page UI citations remain a separate, previously identified task.
10. Live correction-layer fix: the application typo corrector was observed changing valid DRC into DRCU. Valid existing component identities are now protected before retrieval; genuine unknown misspellings such as tspx to TXPS remain correctable. Dedicated regression cases reproduce this integration failure.

## Examples and source-data issues

- **DRC:** the tested answer describes analogue-to-digital conversion of RXU IF outputs. DRCU/variac-only chunks cannot establish a DRC answer.
- **DRCU:** a manual-backed sentence explains the SCP interface commanding antenna start/stop and rotation rate; it is kept separate from DRC.
- **AAG weight:** one current reference says **3,800 kg**, another **4,535 kg**. NAVIKA reports the conflict. A radar data owner must choose/approve the applicable configuration; code cannot determine which source is correct.
- **PAU-I versus PAU-II:** separate weight/input/output records are retained. Legitimate variant differences are not source conflicts.
- **Unknown DRC voltage:** the scenario response states that the specific voltage is not documented rather than inventing a typical voltage.
- **Complete power flow:** a candidate answer assigned both single-phase and three-phase ship input to the UPS. The new consistency guard rejects this; the direct-generation evaluation currently declines that case. Resolve the applicable input/wiring baseline with an approved schematic rather than marking this as a correct generated answer.

## Retrieval coverage by category

| Category | Checks | Passed |
|---|---:|---:|
| weight | 72 | 72 |
| subsystem_function | 40 | 40 |
| specification | 40 | 40 |
| component | 30 | 30 |
| unsupported | 12 | 12 |
| procedure_safety | 4 | 4 |
| multi_entity | 4 | 4 |

## Practical limits and remaining work

- All expectations are engineering checks derived from current reference data. They are not an independent approved question/answer benchmark. A matching source can itself be incomplete, out of date or wrong.
- Presence of a requested value/component and passing numeric guards do not prove every sentence, relationship, omission or procedure branch is correct. Review the 50 answers and their exact chunks independently with a radar SME.
- The model can still decline answerable questions if evidence/validation is insufficient. The raw results and CSV expose refusals separately; they are not counted as successful substantive answers.
- Domain-case refusals in the final answer set: quality-143. Conflict responses: quality-001.
- Physical radar work, measurements, speech-recognition accuracy, headset rendering and the rest of the acceptance matrix were not part of this change.

## Reproduce

```powershell
.venv/Scripts/python.exe -m pytest backend/test_answer_grounding.py backend/test_retrieval_quality.py backend/test_subsystem_inventory_retrieval.py backend/test_fault_catalog_routing.py backend/test_safety_routing.py backend/test_conversations.py backend/test_subsystem_inventory.py -q
.venv/Scripts/python.exe evaluation/run_answer_quality.py --output evaluation/results/new-answer-quality.json --answers 50
.venv/Scripts/python.exe evaluation/run_answer_quality.py --dataset evaluation/dataset/answer_quality_holdout.json --output evaluation/results/new-holdout.json
.venv/Scripts/python.exe evaluation/check_answer_scenarios.py
```

The evaluation calls local retrieval/Ollama directly and does not submit queries that create production maintenance records. Chroma initialization may require running outside a restricted sandbox. Normal NAVIKA must restart to load changed Python modules and the in-memory description overlay.

## Evidence

- [Final summary](../results/answer-quality-2026-11-18/summary.json)
- [Question/answer/source review CSV](../results/answer-quality-2026-11-18/answer-review.csv)
- [202-case final raw results](../results/answer-quality-2026-11-18/release-validated.json)
- [61-case extra results](../results/answer-quality-2026-11-18/release-holdout.json)
- [12 model scenarios](../results/answer-quality-2026-11-18/scenarios.json)
- [Automated regression results](../results/answer-quality-2026-11-18/regression-tests.xml)
- [Original baseline](../results/answer-quality-2026-11-18/baseline.json)

## Actual application verification

After restarting NAVIKA, the live informational smoke check reports passed=True across 6 questions. It checks that DRC and its follow-up return digitization facts, PAU-II output is 440 VAC, conflicting AAG weight is reported, an unknown component is declined, and an informational FSU query does not select a fixed repair/animation. The audit-owned conversation and session are removed through normal APIs.

[Live application responses](../results/answer-quality-2026-11-18/live-application.json).
