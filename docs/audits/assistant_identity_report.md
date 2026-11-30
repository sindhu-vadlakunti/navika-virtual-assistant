# Assistant guide identity audit

Catalog `0235d490a064` with machines: AAG, ADPG, CPR, EC, EDR, EMCU, PAU, PCR, TCU, UPS.
Guides replayed: 24 (logged Quest sends + stored Assistant answers).
Each distinct step is resolved with today's `structure_assistant_steps`.

## Outcome per distinct step

| catalog_match | Quest result | steps |
|---|---|---|
| machine_part | subsystem loaded, part highlighted | 10 |
| machine_only | subsystem overview, no part | 16 |
| none | text only | 2 |
| full | highlight + animation (never for Assistant guides) | 0 |

## Acronyms the catalog does not know

Steps naming these resolve to nothing for that word. Add real equipment as a
catalog part or alias; ignore words that are not equipment.

| token | steps | example |
|---|---|---|
| DRC | 2 | Remove and re-insert the DRC (Digital Receiver Card) after cleaning with a lint-free cloth. |
| BITE | 2 | Next, remove the ECBU (Equipment Control and BITE Unit), LOSU (Local Oscillator Unit), and Frequency Synthesizer Unit. Clean each unit with a lint-free cloth, then re-insert it. |
| OEM | 2 | Finally, after re-inserting the ECBU, LOSU, and Frequency Synthesizer Unit, check whether the critical BITE failure is still present. If the failure persists, contact the OEM for further debugging. |
| OBS | 1 | If the DRC is not functioning, replace it with OBS as per the replacement procedure shared in Corrective Maintenance. |
| II | 1 | Power OFF PAU II by switching off Input MCCB of PAU II |
| CB6 | 1 | In the EDR, turn on the breaker CB6. |

## Steps that stay text only on Quest

| guide | step | instruction |
|---|---|---|
| conversation:85b87b9a185 | 1 | Approach the Material Organization along with Dockyard for B&D replacement. |
| conversation:85b87b9a185 | 2 | If the problem still persists, approach the OEM for further debugging. |

## Steps sent empty but resolvable today

Logged sends with no machine that now resolve (the disabled-identity setting).

| sent at | instruction | now |
|---|---|---|
| 2026-10-19 13:37:42 | Check the RPG / PCR cabinet. | PCR / RPG |
| 2026-10-22 13:02:19 | Visual inspection and external cleaning of the EDR rack. | EDR / - |
| 2026-10-22 13:02:58 | Use a soft lint-free cloth and an approved cleaning agent to clean the exterior of the EDR rack. | EDR / - |
| 2026-11-02 12:56:56 | Remove and re-insert the DRC (Digital Receiver Card) after cleaning with a lint-free cloth. | PCR / - |
| 2026-11-02 12:57:02 | If the DRC is not functioning, replace it with OBS as per the replacement procedure shared in Corrective Maintenance. | PCR / - |
