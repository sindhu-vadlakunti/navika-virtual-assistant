# 3D ASR — All Subsystem Startup Procedures

This document consolidates the authoritative startup procedures stored in `data/Processed_Dataset/<SUBSYSTEM>/data.json` for all 11 documented 3D ASR subsystems.

> Follow the approved operating and safety instructions applicable at the installation. Perform the steps in order, confirm each verification, and do not continue when a verification fails.

## Radar-Wide Startup Order

| Sequence | Subsystem | Full name |
|---:|---|---|
| 1 | ADPG | Auxiliary Drying and Pressurization Group |
| 2 | PAU-I | Power Adaptation Unit I |
| 3 | PAU-II | Power Adaptation Unit II |
| 4 | UPS | Uninterruptible Power Supply |
| 5 | EDR | Energy Distribution Rack |
| 6 | EMCU | Environment Monitoring and Control Unit |
| 7 | EC | Engineering Console |
| 8 | CPR | Central Processing Rack |
| 9 | PCR | Process and Control Rack |
| 10 | TCU | Turning Control Unit |
| 11 | AAG | Antenna Array Group (Active Antenna Group) |
| Not specified | DAVC | Digital to Analog Video Converter |

## 1. ADPG — Auxiliary Drying and Pressurization Group

- Startup sequence: 1
- Estimated time: 5 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Connect the dryer to the mains power supply. | Physical mains connection confirmed. |
| 2 | Set the power switch to `I` (ON position). | Power LED illuminates. |
| 3 | Open the valves of the connected outlets. | Outlet valves fully open. |
| 4 | Check the connections of the dryer for air leaks. | No hissing sound; all connections are tight. |
| 5 | Check the normal working pressure on the display. | Pressure indication is between 2 and 6 mbar. |

### Safety warning

- Ensure compressed-air lines are not kinked or damaged before and during operation.

## 2–3. PAU — Power Adaptation Unit (PAU-I and PAU-II)

### PAU-I

- Startup sequence: 2

| Step | Action | Verification |
|---:|---|---|
| 1 | Verify the input power connection. | Cables secure. |
| 2 | Switch ON the input MCCB of PAU-I. | MCCB in ON position. |
| 3 | Check the Input Power LED. | LED glows green. |

### PAU-II

- Startup sequence: 3

| Step | Action | Verification |
|---:|---|---|
| 1 | Verify the input power connection. | Cables secure. |
| 2 | Switch ON the input MCCB of PAU-II. | MCCB in ON position. |
| 3 | Check the Input Power LED. | LED glows green. |

## 4. UPS — Uninterruptible Power Supply

- Startup sequence: 4
- Estimated time: 3 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Verify the input power connection. | Check the ship-supply three-phase connection. |
| 2 | Switch ON the IT Mains MCB. | MCB in ON position. |
| 3 | Switch ON UPS I/P. | Input power indicator ON. |
| 4 | Switch ON the CBs of both battery banks (Bank 1 and Bank 2). | Both battery-bank CBs in ON position. |
| 5 | Wait for 15 seconds; the UPS will turn ON and the OUTPUT LED on the UPS panel will glow. | OUTPUT LED glowing; UPS online. |
| 6 | Turn the changeover knob in the switch panel from OFF to UPS position. | Changeover switch in UPS position. |
| 7 | Switch ON the IT/UPS O/P. | Output power available. |
| 8 | Switch ON UPS PWR (CB 4) in the UPS rack. | UPS PWR CB in ON position. |

### Safety warning

- Wait the full 15 seconds for the UPS self-test before proceeding.

## 5. EDR — Energy Distribution Rack

- Startup sequence: 5
- Estimated time: 5 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Turn ON the `UPS POWER IN` CB from the EDR. | UPS input CB ON. |
| 2 | Turn ON the display monitor DPM switch from the EDR. | Digital panel meter displays active. |
| 3 | Check the availability of the 400 VAC input power supply to the EDR on Multifunction Meter 1. Check the lamp indication also. | Meter shows 400 VAC ± 5%; lamp glowing. |
| 4 | Press the EDR ON switch. | EDR main contactor engaged; status LED ON. |
| 5 | Check the availability of the 440 VAC input power supply to the EDR on Multifunction Meter 2. Check the lamp indication also. | Meter shows 440 VAC ± 5%; lamp glowing. |
| 6 | Extend the power supply to EMCU by switching ON the `ENV PWR OUT` CB from the EDR. | EMCU power CB ON. |
| 7 | Extend the power supply to CPR by switching ON the `CPR PWR OUT` CB from the EDR. | CPR power CB ON. |
| 8 | Extend the power supply to PCR by switching ON the `PCR PWR OUT` CB from the EDR. | PCR power CB ON. |
| 9 | Extend the power supply to TCU by switching ON the `TCU PWR 3Φ` CB from the EDR. | TCU three-phase power CB ON. |
| 10 | Extend the power supply to TCU by switching ON the `TCU PWR 1Φ` CB from the EDR. | TCU single-phase power CB ON. |
| 11 | Extend the power supply to AAG by switching ON the `AAG PWR` CB from the EDR. | AAG power CB ON. |

### Safety warnings

- Verify all voltage levels before extending power to subsystems.
- Do not rush; check each meter reading.

## 6. EMCU — Environment Monitoring and Control Unit

- Startup sequence: 6
- Estimated time: 1 minute

| Step | Action | Verification |
|---:|---|---|
| 1 | Turn ON CB1 of EMCU. | CB1 in ON position. |
| 2 | Turn ON CB2 of EMCU. | CB2 in ON position; EMCU PLC powered. |

### Safety warning

- EMCU monitors humidity and temperature; ensure the sensors are connected.

## 7. EC — Engineering Console

- Startup sequence: 7
- Estimated time: 3 minutes
- Boot time: 2 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Turn the MAINS-ACH switch to Mains position. | Switch in MAINS position. |
| 2 | Extend the power supply to EC by switching ON the `EC & VB PWR OUT` CB from the EDR. | EC power CB ON. |
| 3 | Turn the EC ON-OFF switch to ON position. | Console boots; display ON and boot sequence visible. |

### Safety warning

- Allow the console to complete its boot sequence before use.

## 8. CPR — Central Processing Rack

- Startup sequence: 8
- Estimated time: 4 minutes
- Boot time: 3 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Switch ON CB1 to extend the power supply to UPS. | Internal UPS powered. |
| 2 | Switch ON UPS (UPS button ON). | UPS online LED glowing. |
| 3 | Switch ON CB2 to extend the supply to the Switch/Router (SWR). | SWR link LEDs active. |
| 4 | Switch ON CB3 to extend the power supply to the Processing Unit (PRU). | PRU boot sequence starts. |
| 5 | Switch ON CB4 to extend the power supply to the Display and Keyboard (AUX). | Display and keyboard powered. |

### Safety warning

- CPR is configured to auto-start the Local Presentation application.

## 9. PCR — Process and Control Rack

- Startup sequence: 9
- Estimated time: 2 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Switch ON CB1 from PCR-EMA to extend the power supply to SCG. | SCG powered; status LEDs ON. |
| 2 | Switch ON CB2 from PCR-EMA to extend the power supply to RPG. | RPG powered; status LEDs ON. |

### Safety warning

- SCG and RPG require initialization time before radar operation.

## 10. TCU — Turning Control Unit

- Startup sequence: 10
- Estimated time: 3 minutes

| Step | Action | Verification |
|---:|---|---|
| 1 | Switch ON CB1 to extend 440 VAC power for the motor drives. | Motor-drive power ON. |
| 2 | Switch ON CB2 to extend 230 VAC power to the pedestal control supply. | Pedestal control power ON. |
| 3 | Switch ON CB3 to extend the power supply to auxiliary equipment. | Auxiliary equipment powered. |
| 4 | Switch ON CB4 to extend the power supply to the power splitters. | Power splitters active. |
| 5 | Verify that Turning Inhibit Key K1 is available. | K1 key present in the TCU panel (turned LEFT = INHIBIT). |

### Safety warnings

- Do not remove the K1 key until the Spine is ready for power.
- Turning Inhibit prevents accidental antenna rotation.

## 11. AAG — Antenna Array Group (Active Antenna Group)

- Startup sequence: 11
- Estimated time: 10 minutes
- Operational note: Usually all CBs are kept ON; this is the initial startup sequence.

| Step | Action | Verification | Note |
|---:|---|---|---|
| 1 | Remove the K1 key from TCU by turning it to the left. | K1 key removed; turning now possible. | This releases the turning inhibit. |
| 2 | Switch ON CB1 in the PDP of the Spine to extend Main Power. | Main power available in the Spine. | |
| 3 | Switch ON CB2 in the PDP of the Spine to extend power to auxiliary devices. | Auxiliary devices powered. | |
| 4 | Switch ON CB3 in the PDP of the Spine to extend power to lighting and sockets. | Spine interior lights ON. | |
| 5 | Switch ON CB12 in the PDP of the Spine to extend power to the left fans. | Left fans running. | |
| 6 | Switch ON CB13 in the PDP of the Spine to extend power to the right fans. | Right fans running. | |
| 7 | Switch ON CB14 in the PDP of the Spine to extend power to the heaters. | Heaters active (anti-condensation). | |
| 8 | Switch ON CB15 in the PDP of the Spine to extend power to the heat exchangers. | Heat exchangers operating. | |
| 9 | Switch ON CB4 in the PDP of the Spine to extend power to the main PSUs. | Main power supplies active. | |
| 10 | Switch ON CB8 of ASG-EMA to extend power to TXPS 1. | Transmitter power supply 1 ON. | |
| 11 | Switch ON CB9 of ASG-EMA to extend power to TXPS 2. | Transmitter power supply 2 ON. | |
| 12 | Switch ON CB10 of ASG-EMA to extend power to TXPS 3. | Transmitter power supply 3 ON. | |
| 13 | Switch ON CB11 of ASG-EMA to extend power to TXPS 4. | Transmitter power supply 4 ON. | |
| 14 | Switch ON CB5 of the PDP of the Spine to extend the 24 V PSU power supply. | 24 V beamforming power ON. | |
| 15 | Switch ON CB6 of the PDP of the Spine to extend the -65 V PSU power supply. | -65 V phase-shifter power ON. | |
| 16 | Switch ON CB7 of the PDP of the Spine to extend the power supply to SDR. | Signal Distribution Rack powered. | |
| 17 | Insert the K1 key and turn it to the right. | Turning inhibit released; antenna rotation enabled. | This completes the Spine power-up sequence. |

### Safety warnings

- Access to the Spine requires coordination with deck personnel.
- Verify that no personnel are on the maintenance platform before enabling antenna rotation.
- The CB sequence is critical; follow the order exactly.

## DAVC — Digital to Analog Video Converter

- Radar-wide startup sequence: Not specified in the source data

| Step | Action | Verification |
|---:|---|---|
| 1 | Connect the power and Ethernet cables. | Cables secure. |
| 2 | Verify that the Power LED is ON. | Power LED green. |
| 3 | Check the Link LED. | Link LED blinking (data active). |

## Completion Check

Before declaring startup complete:

1. Confirm that every required verification in the applicable procedures passed.
2. Confirm that no safety warning or operating restriction remains unresolved.
3. Confirm that all required boot and initialization periods have completed.
4. Record and report any failed verification instead of continuing the startup sequence.
