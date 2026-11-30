# Candidate visual mappings (NOT ACTIVE)

Candidate mappings are documented here only. They are **not** entries in the
Unity `VisualMappingRegistry`, are not exported to the server catalog, and are
never resolved at runtime. Activating one is a data change after explicit
domain approval: add an `Approved` `LogicalComponent` to
`Assets/_Project/Resources/VisualMappingRegistry.asset`, run
`Navika/Visual Guidance/Validate Stable IDs and Registry`, re-export the
catalog, and review the snapshot diff. No code change is needed.

## DRC

| Field | Value |
|---|---|
| Component | DRC |
| Proposed ID | `PCR.DRC` (or `CPR.DRC`; see below) |
| Likely subsystem | PCR (also mentioned in CPR procedures) |
| Known relationship | DRC card mounted on the GPB, GPB installed in the RPG (`pcr_002` / `pcr_024` steps 10-12) |
| Expansion "Digital Receiver Card" | Found only in an LLM-generated Assistant answer (`data/conversations.json`); not in approved data |
| Proposed proxy | `PCR.RPG`, relationship `contained_in` |
| Approved visual proxy | **PENDING DOMAIN APPROVAL** (decision D1) |

Current behaviour without approval: an Assistant step naming the DRC is
TextOnly; a step that also names PCR is SubsystemOnly.

Open question (D2): in "remove PMC/DRC cards from GPB", the PMC card may not be
the PCR catalog part `PMC` (`inside_plate11`). Those steps name "PMC" in their
text, so they still highlight and animate the PCR `PMC` part (remove/install);
confirm the identity before relying on them.
