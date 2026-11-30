# 3D-ASR Radar — Complete A-to-Z System Knowledge Base

> **Purpose:** This document consolidates the complete 3D-ASR radar system explanation, hierarchy, subsystem structure, signal flow, power flow, control flow, interfaces, diagnostics, and recommended data-model structure for use in a local AI assistant, website radar tree, and MR/Unity subsystem explorer.
>
> **Source basis:** Consolidated from the uploaded 3D-ASR O-Level brochure, D-Level brochure, 3D-ASR charts, Antenna Spine Group training material, and O/D-Level training syllabi. Where the uploaded material does not provide deeper internal detail for a subsystem, this document does not invent it.

---

# Table of Contents

1. 3D-ASR Overview
2. What the Radar Does
3. Core Radar Working Principle
4. Master Radar Tree
5. Above-Deck Equipment
6. Active Antenna Group — AAG
7. Antenna Group — AG
8. Primary Surveillance Radar / Planar Array
9. IFF / SSR Antenna
10. Side Lobe Blanking — SLB
11. Antenna Spine Group — ASG
12. FBMT
13. RFEA
14. SLB FEA
15. RCBU
16. TXDN / RXDN / Monitoring / Control Networks
17. PAG — Power Amplifier Group
18. SDR — Signal Distribution Rack
19. RDMU
20. IPA
21. CCAU
22. GCBU
23. ECUIB
24. SAMU
25. Beamforming Power Supply Group
26. ASG-EMA / Environmental Equipment
27. Pedestal
28. Rotary Joint and Slip Ring Assembly
29. Below-Deck Equipment
30. PCR — Process and Control Rack
31. SCG — Synthesis and Control Group
32. RPG — Receiver and Processing Group
33. ECM Receiver
34. CPR — Central Processor Rack
35. TCU — Turning Control Unit
36. EMCU
37. EDR
38. Engineering Console — EC
39. MFC-PC
40. NIU-PC
41. UPS
42. Power Adaptation Units
43. ADPG
44. Complete Transmit Flow
45. Complete Receive Flow
46. Signal Processing
47. Control and Synchronization Flow
48. Antenna Rotation Flow
49. Power Distribution Flow
50. External Ship Interfaces
51. BITE
52. Calibration
53. Analogue Injection
54. Digital Injection
55. Operating Modes and ECCM Features
56. Recommended Website Radar Tree
57. Recommended Local-AI Knowledge Structure
58. Recommended JSON / JSONL Architecture
59. Relationship Model
60. Suggested Node Schema
61. Knowledge Gaps and Audit Notes
62. Glossary

---

# 1. 3D-ASR Overview

3D-ASR is a medium-to-long-range pulsed Primary 3D Air Surveillance Radar integrated with a Secondary Surveillance Radar / IFF antenna.

Its main purpose is aerial surveillance and control through detection and monitoring of aircraft and other radar targets.

The system supports:

- Local operation
- Remote operation
- Integrated operation of primary radar and secondary radar / IFF
- Simultaneous surveillance and target-identification functions

The system uses:

- L-frequency-band operation
- Solid-state technology
- Soft-fail architecture
- Software-based signal processing
- Software-based radar-data processing
- Mechanical azimuth rotation
- Electronic elevation scanning
- ASTERIX-based interfaces for radar information exchange

---

# 2. What the Radar Does

The 3D-ASR provides target position using three principal coordinates:

1. **Range**
2. **Azimuth**
3. **Height**

Conceptually:

```text
Target position
├── Range
├── Azimuth
└── Height
```

The radar performs full-volume surveillance by combining:

```text
Azimuth coverage
→ Mechanical antenna rotation
→ 360 degrees

Elevation coverage
→ Electronic beam steering
→ Controlled by phase-shifting / beamforming electronics
```

---

# 3. Core Radar Working Principle

At the highest level:

```text
Radar operating command / selected mode
        ↓
Signal and waveform generation
        ↓
Transmit-signal distribution
        ↓
RF power amplification
        ↓
Beamforming
        ↓
Primary antenna transmits RF energy
        ↓
RF energy propagates through space
        ↓
Target reflects part of the energy
        ↓
Antenna receives target echo
        ↓
Receive beamforming / signal combination
        ↓
RF receiving chain
        ↓
Frequency conversion / filtering
        ↓
Analog-to-digital conversion
        ↓
Digital signal processing
        ↓
Target extraction
        ↓
Radar processing
        ↓
Radar data / target information
        ↓
Central processing / interfaces
        ↓
Engineering Console / ship systems
```

---

# 4. Master Radar Tree

```text
3D-ASR
│
├── System Purpose & Capabilities
│
├── Above-Deck Equipment
│   │
│   └── AAG — Active Antenna Group
│       │
│       ├── AG — Antenna Group
│       │   ├── Primary Surveillance Radar / Planar Array
│       │   ├── IFF / SSR Antenna
│       │   └── SLB Antenna
│       │
│       ├── ASG — Antenna Spine Group
│       │   ├── FBMT
│       │   ├── PAG
│       │   ├── SDR
│       │   ├── BPS
│       │   └── ASG-EMA
│       │
│       ├── Pedestal
│       └── Rotary Joint & Slip Ring Assembly
│
├── Below-Deck Equipment
│   │
│   ├── PCR — Process & Control Rack
│   │   ├── SCG
│   │   ├── RPG
│   │   └── ECM Receiver
│   │
│   ├── CPR — Central Processor Rack
│   │   ├── PRU
│   │   ├── SWR
│   │   ├── DKA
│   │   ├── UPS
│   │   └── CPR-EMA
│   │
│   ├── TCU — Turning Control Unit
│   │   ├── Motor Drivers
│   │   └── TCU-EMA
│   │
│   ├── EDR — Energy Distribution Rack
│   ├── EMCU — Environmental Monitoring and Control Unit
│   ├── Engineering Console
│   ├── PAU Type-I
│   ├── PAU Type-II
│   ├── UPS Rack
│   └── ADPG
│       ├── Air Dryer / ADPU 1
│       └── Air Dryer / ADPU 2
│
├── RF Transmit Path
├── RF Receive Path
├── Signal Processing
├── Control & Synchronization
├── Antenna Rotation
├── Power Distribution
├── Ship / External Interfaces
├── Engineering Console / Operator Interface
├── BITE / Health Monitoring
├── Calibration
├── Analogue Injection
├── Digital Injection
└── Maintenance
```

---

# 5. Above-Deck Equipment

The primary above-deck equipment is the **Active Antenna Group (AAG)**.

The AAG contains:

```text
AAG
├── Antenna Group
├── Antenna Spine Group
├── Pedestal
└── Rotary Joint & Slip Ring Assembly
```

---

# 6. Active Antenna Group — AAG

The AAG is the main above-deck radar subsystem.

Its responsibilities include:

- Adapting radar signals for transmission
- RF transmission
- RF reception
- RF amplification
- Transmit beamforming
- Receive beamforming
- Filtering and amplification of received signals
- Construction of receive radiation patterns
- BITE support
- Calibration / test-signal injection
- Mechanical support and rotation through the pedestal

The AAG follows a distributed architecture so that the failure of some active elements may result in partial degradation instead of immediate total radar failure.

---

# 7. Antenna Group — AG

The Antenna Group contains three primary antennas:

```text
Antenna Group
├── Primary Surveillance Radar / Main Planar Array
├── IFF / Secondary Surveillance Radar Antenna
└── Side Lobe Blanking Antenna
```

---

# 8. Primary Surveillance Radar / Planar Array

The main planar array is the primary radar antenna.

It is used for:

- Radar RF transmission
- Reception of reflected target echoes
- Formation of radar beams
- Electronic elevation steering

The training material describes the planar array as consisting of multiple horizontal linear rows.

The architecture works with distributed row-level front-end electronics.

---

# 9. IFF / SSR Antenna

The IFF / Secondary Surveillance Radar antenna supports aircraft-identification functions.

The system documentation shows separate IFF channels, including channel forms such as:

```text
IFF
├── SUM / Σ RX-TX
├── Difference channel
└── Omni / SLS-related channel
```

The IFF antenna operates alongside the primary radar antenna to provide integrated surveillance and identification.

---

# 10. Side Lobe Blanking — SLB

The SLB antenna and SLB processing channel help discriminate undesired signals entering through antenna side lobes.

Functions include:

- Side-lobe interference suppression
- Supporting jammer discrimination
- Reducing false target generation caused by side-lobe reception
- Supporting BITE / calibration monitoring

---

# 11. Antenna Spine Group — ASG

The ASG contains the electronics required for front-end radar transmission and reception.

High-level structure:

```text
ASG
├── FBMT
├── PAG
├── SDR
├── BPS
└── ASG-EMA
```

The ASG supports:

- Transmit signal routing
- Receive signal routing
- Beamforming
- RF amplification
- Monitoring
- BITE
- Environmental control
- Power distribution within the antenna spine

---

# 12. FBMT — Front-End Beamforming and Monitoring Tray

The FBMT provides front-end access and beamforming functions for both transmission and reception.

Conceptually:

```text
FBMT
├── Front-end TX access
├── Front-end RX access
├── TX beamforming network
├── RX beamforming network
├── TX / test monitoring
└── Distributed row electronics
```

Elements identified in the detailed ASG material include:

- RFEAs
- SLB FEA
- RCBUs
- TX Distribution Network
- RX Distribution Network
- Monitoring Network
- Control Network

---

# 13. RFEA — Row Front End Assembly

RFEAs are distributed front-end assemblies associated with antenna rows.

The training material identifies:

- 16 RFEA/S
- 16 RFEA/D

or equivalently 32 RFEA units when presented as a total in the deeper ASG material.

Functions include:

- Row-level transmit-path handling
- Row-level receive-path handling
- Filtering
- Low-noise amplification
- Duplexing / routing
- Participation in beamforming
- Calibration / test access
- Monitoring

---

# 14. SLB FEA — Side Lobe Blanking Front End Assembly

The SLB FEA handles the front-end receive path for the SLB antenna.

Its role includes:

- Filtering SLB received signals
- Amplifying SLB received signals
- Feeding SLB monitoring / comparison paths
- Supporting jammer / side-lobe discrimination

---

# 15. RCBU — Row Control and BITE Unit

The RCBU provides row-level control and BITE-related functionality.

The detailed ASG training material associates the RCBU with:

- Row control
- BITE information
- Beamforming-related control
- Distribution / collection of row status

---

# 16. TXDN / RXDN / Monitoring / Control Networks

The FBMT architecture includes:

## TXDN

Transmit Distribution Network.

Purpose:

- Distribute transmit signals to the antenna-row front-end electronics
- Support transmit beamforming paths

## RXDN

Receive Distribution Network.

Purpose:

- Combine / route received signals from antenna rows
- Support receive beamforming

## Monitoring Network

Used for:

- Calibration
- BITE
- Signal-level monitoring
- Test-signal observation

## Control Network

Used for:

- Distribution of AAG / row-level control
- Phase-shifter control
- BITE / status collection

---

# 17. PAG — Power Amplifier Group

The PAG performs the final major amplification stage of the transmit signal before it reaches the antenna front-end / row distribution.

Conceptually:

```text
Transmit signal
    ↓
PAG
    ↓
Distributed power amplification
    ↓
FBMT / row paths
    ↓
Antenna
```

The detailed training material shows a distributed solid-state transmitter architecture including:

- TX Modules
- Power Amplifier modules
- TX Module Interface Board
- TX Power Supplies

This distributed architecture supports the soft-fail philosophy.

---

# 18. SDR — Signal Distribution Rack

The SDR is a major internal junction of the ASG.

Functions include:

- Distribution of TX signals
- Collection / distribution of RX signals
- Calibration-signal handling
- BITE-related signal handling
- Monitoring
- Environmental-control interfacing
- Internal power-related support

Detailed structure:

```text
SDR
├── RDMU
├── IPA
├── CCAU
├── GCBU
├── ECUIB
├── SAMU
├── Power-related electronics
└── SDR-EMA
```

---

# 19. RDMU — Radar Distribution & Monitoring Unit

RDMU functions include:

- Routing transmit / test signals
- Supporting signal distribution
- Supporting monitoring paths
- Interaction with intermediate power amplification
- Calibration / BITE monitoring

---

# 20. IPA — Intermediate Power Amplifier

The IPA provides an intermediate level of RF amplification before the final distributed power-amplifier stage.

Conceptually:

```text
SCG TX/Test signal
    ↓
SDR / RDMU
    ↓
IPA
    ↓
PAG
    ↓
Antenna front-end
```

---

# 21. CCAU — Channel Combination and Amplification Unit

CCAU participates in receive-side signal combination and amplification.

It is associated with received radar channels including:

- SUM / Σ
- Difference Azimuth / ΔAz
- Difference Elevation / ΔEl
- SLB / monitoring-related channels

The receive signal continues from the ASG toward the RPG in the PCR.

---

# 22. GCBU — Global Control & BITE Unit

The GCBU performs global AAG-related control and BITE functions.

It handles:

- Control information
- BITE information
- Status collection
- Clock / synchronization-related information
- Coordination with front-end assemblies

---

# 23. ECUIB — Environmental Control Unit Interface Board

ECUIB interfaces environmental-control functions within the Antenna Spine Group.

It supports interaction with:

- Temperature sensing
- Pressure sensing
- Ventilation / cooling
- Other environmental systems in the spine

---

# 24. SAMU — Sidelobe Amplification & Monitoring Unit

The SAMU is associated with the SLB channel.

Functions include:

- Amplification of SLB-related signals
- Monitoring of SLB signal paths
- Supporting calibration / BITE functions

---

# 25. Beamforming Power Supply Group — BPS / BPSG

The beamforming power supply group supplies DC power to active beamforming and front-end electronics.

The detailed ASG material identifies DC supplies including:

- 24 V DC supplies
- Negative-voltage DC supply

These feed active components such as:

- RFEAs
- Phase shifters
- RCBUs
- Other front-end electronics

---

# 26. ASG-EMA / Environmental Equipment

The ASG electromechanical / environmental infrastructure includes items such as:

- Internal Power Distribution Panel
- Illumination
- Fire detection
- Ventilation
- Refrigeration / cooling
- Heaters / heat exchangers
- Temperature sensors
- Pressure sensors

These systems support reliable operation of the antenna electronics in the naval environment.

---

# 27. Pedestal

The pedestal is the electromechanical subsystem that supports and rotates the antenna.

Structure:

```text
Pedestal
├── Motor 1
├── Motor 2
├── Gear Assembly
├── Azimuth encoders / sensing
└── BIT monitoring
```

Main functions:

- Mechanical antenna support
- Azimuth rotation
- Controlled rotation speed
- Encoder-based antenna-position feedback

The motor architecture is redundant.

---

# 28. Rotary Joint and Slip Ring Assembly — RJSRA

The RJSRA is positioned between the rotating antenna structure and stationary below-deck equipment.

Functions:

1. Allow continuous antenna rotation
2. Transfer required RF / electrical / control / status signals
3. Support azimuth-position sensing

Conceptually:

```text
Stationary radar electronics
        ↕
Rotary Joint / Slip Ring
        ↕
Rotating antenna structure
```

---

# 29. Below-Deck Equipment

The principal below-deck subsystems are:

```text
Below Deck
├── PCR
├── CPR
├── TCU
├── EDR
├── EMCU
├── Engineering Console
├── PAU Type-I
├── PAU Type-II
├── UPS
└── ADPG
```

These subsystems perform:

- Signal generation
- Receive processing
- Radar-data processing
- Communication
- System control
- Antenna-drive control
- Power adaptation
- Power distribution
- Environmental monitoring
- Operator interaction

---

# 30. PCR — Process and Control Rack

PCR is one of the most important functional subsystems.

It is responsible for:

- Synthesis of signals before transmission
- Coordination of radar elements
- Receive-side processing after signal reception

Structure:

```text
PCR
├── SCG — Synthesis and Control Group
├── RPG — Receiver and Processing Group
└── ECM Receiver
```

---

# 31. SCG — Synthesis and Control Group

The SCG generates the main signals required by the radar.

Functions include generation of:

- RF transmission signal
- RF test signal
- IF test signal
- LO1
- LO2
- A/D clock
- D/A clock
- System synchronization signals

It also performs:

- Time synchronization
- Control
- Coordination of radar units

Conceptually:

```text
Radar configuration
      ↓
SCG
      ↓
Waveform
Timing
Clock
Synchronization
Test signals
      ↓
AAG transmit chain
```

---

# 32. RPG — Receiver and Processing Group

The RPG is the principal back-end receive-processing subsystem.

Structure:

```text
RPG
├── Back-end receiver
├── Radar Data Extractor
└── Radar Processor
```

Receive processing includes:

```text
Received RF
    ↓
Analog processing
    ↓
STC attenuation
    ↓
Frequency down-conversion
    ↓
Filtering
    ↓
Analog-to-digital conversion
    ↓
Demodulation
    ↓
Digital signal processing
    ↓
Radar data extraction
    ↓
Radar processing
```

---

# 33. ECM Receiver

The Electronic Counter Measure Receiver supports radar operation in jamming environments.

Its documented role includes:

- Analysis related to locating the least-jammed operating frequency
- Support for ECCM / frequency-agility modes

---

# 34. CPR — Central Processor Rack

The CPR is the high-level system-management and communications subsystem.

Responsibilities include:

- Internal radar communications
- External radar communications
- Protocol adaptation
- Internal LAN management
- Control and monitoring integration
- Recording radar messages
- Recording BIT information
- Recording operator actions
- Handling radar-control orders
- Local / remote control management
- Radar file-system management
- Calibration support
- Performance-monitoring support
- Startup management
- Shutdown management
- Power-break management

Hardware structure:

```text
CPR
├── PRU — Processing Unit
├── SWR — Switch / Router
├── DKA — Retractable Display and Keyboard
├── UPS
└── CPR-EMA
    ├── Rack
    ├── Cabling
    ├── Connector board
    ├── Breaker board
    └── Fans / miscellaneous hardware
```

---

# 35. TCU — Turning Control Unit

The TCU controls antenna rotation.

Functions:

- Generate high-power electrical signals for pedestal motors
- Control motor speed
- Control motor torque
- Support soft start
- Support soft stop
- Avoid high peak currents / torque during startup

Structure:

```text
TCU
├── Motor Drivers
└── TCU-EMA
```

Complete functional chain:

```text
Rotation command
    ↓
TCU
    ↓
Motor Drivers
    ↓
Pedestal Motors
    ↓
Gear Assembly
    ↓
Antenna rotation
    ↓
Encoders / position feedback
    ↓
Radar-control system
```

---

# 36. EMCU — Environmental Monitoring and Control Unit

The EMCU monitors environmental conditions.

Functions include:

- Humidity measurement
- Temperature measurement
- Environmental-condition monitoring
- Automatic disconnection of equipment under specified conditions

Structure:

```text
EMCU
├── Environmental Sensors
└── PLC-based Monitoring and Control Unit
```

---

# 37. EDR — Energy Distribution Rack

The EDR is the main radar power-distribution point.

It receives conditioned power from:

- PAUs
- UPS
- Ship ACH supply

Conceptually:

```text
PAU 3-phase power
      +
UPS single-phase power
      +
Ship ACH power
      ↓
     EDR
```

It distributes power to applicable radar equipment such as:

```text
EDR
├── AAG
├── PCR
├── CPR
├── TCU
├── EMCU
├── Engineering Console
└── Accessories
```

---

# 38. Engineering Console — EC

The Engineering Console is the principal local operator and maintenance interface.

Functions include:

- Radar operation
- Radar monitoring
- Maintenance interaction
- Display of radar information
- Exchange of data with ship sensors / systems
- HMI for radar-control functions

High-level structure:

```text
Engineering Console
├── MFC-PC
├── NIU-PC
├── Ethernet networking
└── Analog interface hardware
```

---

# 39. MFC-PC — Multi-Function Console PC

The MFC-PC hosts the primary display / HMI applications.

Functions include:

- Radar HMI
- Display software
- Presentation of common operational picture
- Operator interaction
- Radar operation menus

---

# 40. NIU-PC — Network Interface Unit PC

The NIU-PC acts as an interface between radar systems and external onboard systems.

Functions include:

- Receive data from ship sensors / systems
- Transfer required data to radar software
- Transfer required data to display software
- Receive data from radar software
- Send data to external ship systems

---

# 41. UPS — Uninterrupted Power Supply

The radar uses a protected 230-V supply for applicable subsystems.

Purpose:

- Maintain power during interruption
- Provide time for graceful shutdown
- Improve system availability
- Protect electronics

Conceptually:

```text
Ship supply
    ↓
UPS
    ↓
Protected 230-V supply
    ↓
Applicable radar racks / console
```

The documented UPS assembly includes items such as:

- Isolation transformer
- UPS unit
- Battery bank
- Power Distribution Tray

---

# 42. Power Adaptation Units — PAU Type-I and PAU Type-II

The PAUs adapt ship power to voltage levels required by radar equipment.

Functions:

- Power conversion / adaptation
- Electrical isolation
- Protection from ship-supply fluctuations

The radar documentation identifies ship-side inputs in the 380 / 415 / 440 VAC three-phase classes.

Two PAU types are used:

```text
PAU Type-I
→ 400-V-class radar supply

PAU Type-II
→ 440-V-class radar supply
```

These feed downstream radar power-distribution equipment.

---

# 43. ADPG — Auxiliary Drying and Pressurization Group

The ADPG protects the radar spine against naval environmental conditions.

Purpose:

- Reduce high humidity inside the spine
- Reduce salt contamination
- Provide dry conditioned air / pressurization

Structure:

```text
ADPG
├── Air Dryer / ADPU 1
└── Air Dryer / ADPU 2
        ↓
Antenna Spine
```

Important operational note:

The documentation states that normal radar operation is not directly dependent on ADPG functioning, so radar operation can continue if the ADPG fails.

---

# 44. Complete Transmit Flow

The complete simplified transmit path is:

```text
1. Operator / radar configuration
        ↓
2. CPR / PCR coordination
        ↓
3. SCG generates:
   - RF transmission signal
   - Timing
   - Clocks
   - Synchronization
   - Test signals
        ↓
4. TX/Test signal sent toward AAG
        ↓
5. Rotary / interface path
        ↓
6. SDR distributes / monitors TX signal
        ↓
7. RDMU routing
        ↓
8. Intermediate amplification through IPA
        ↓
9. PAG performs final power amplification
        ↓
10. FBMT / TX distribution network
        ↓
11. Phase-shifter / beamforming network
        ↓
12. RFEA / row front-end paths
        ↓
13. Main planar array
        ↓
14. RF energy transmitted into space
```

---

# 45. Complete Receive Flow

```text
Target reflects RF energy
        ↓
Main Planar Array
        ↓
Antenna Rows
        ↓
RFEA front-end electronics
        ↓
Receive beamforming network
        ↓
Receive channels:
   Σ
   ΔAz
   ΔEl
   SLB-related channel
        ↓
RX distribution / combination
        ↓
SDR / CCAU
        ↓
Rotary / interface path
        ↓
PCR / RPG
        ↓
Analog processing
        ↓
STC attenuation
        ↓
Frequency down-conversion
        ↓
Filtering
        ↓
A/D conversion
        ↓
Demodulation
        ↓
Digital signal processing
        ↓
Radar Data Extractor
        ↓
Radar Processor
        ↓
Radar target / plot information
        ↓
CPR
        ↓
Engineering Console / external ship systems
```

---

# 46. Signal Processing

The radar documentation identifies several signal-processing techniques.

## MTI — Moving Target Indicator

Purpose:

- Separate moving targets from clutter
- Reject stationary clutter

## AMTI — Adaptive Moving Target Indicator

Purpose:

- Reduce / attenuate low-radial-speed clutter

## CM-CFAR — Clutter Map Constant False Alarm Rate

Purpose:

- Establish adaptive detection thresholds
- Reduce false alarms due to persistent or extended clutter

## Doppler Processing

Used to distinguish moving targets based on radial-motion characteristics.

## Exploration-Mode Processing

Different processing methods can be applied to different beam regions / templates.

## Passive Jammer Detection

The radar can characterize jammer signals without requiring normal target-echo transmission in certain functions.

---

# 47. Control and Synchronization Flow

Conceptually:

```text
Operator / Engineering Console
        ↓
CPR
        ↓
PCR / SCG
        ↓
Timing
Synchronization
Control
Configuration
        ↓
AAG / TCU / other radar units
        ↓
Status / BITE / feedback
        ↓
PCR / CPR
        ↓
Engineering Console
```

The SCG is the principal generator of system synchronization and radar timing.

---

# 48. Antenna Rotation Flow

```text
Radar operating mode
      ↓
Requested antenna rotation speed
      ↓
TCU
      ↓
Motor Driver
      ↓
Pedestal motors
      ↓
Gear assembly
      ↓
Mechanical azimuth rotation
      ↓
Encoder feedback
      ↓
Control / status monitoring
```

Azimuth scanning is mechanical.

Elevation scanning is electronic through beamforming / phase control.

---

# 49. Power Distribution Flow

Simplified:

```text
Ship electrical supply
      ↓
PAU Type-I / PAU Type-II / UPS
      ↓
Conditioned radar power
      ↓
EDR
      ↓
Radar subsystems
```

Additional ship ACH power also interfaces with applicable radar equipment.

Major consumers include:

- AAG
- PCR
- CPR
- TCU
- EMCU
- Engineering Console
- Accessories

---

# 50. External Ship Interfaces

The radar interfaces with external onboard systems.

The charts show interfaces including categories such as:

```text
3D-ASR / Engineering Console / CPR / NIU
│
├── IFF
├── Combat Management System
├── EW systems
├── SDN
├── Navigation / INSS
├── DGPS
├── Ship Log / Speed
├── Meteorological data
├── CTD
├── FCS
└── Other ship interfaces
```

The exact connected systems depend on ship configuration.

---

# 51. BITE — Built-In Test Equipment

BITE is distributed across the radar.

It is not simply one separate physical box.

BITE functions include:

- Automatic periodic analysis
- Fault isolation
- Potential LRU identification
- Status monitoring
- Failure reporting

The documentation identifies failure categories including:

- Communication failures
- Power-supply failures
- Input / output power-level failures
- Synchronization failures
- Memory / disk failures
- No-signal-reception failures
- Environmental alarms
- Electrical failures
- Grease-level failures

Possible BITE hierarchy:

```text
BITE
├── AAG BITE
├── Pedestal BIT
├── PCR diagnostics
├── CPR status collection
├── Power monitoring
├── Communication monitoring
├── Environmental monitoring
└── Engineering Console fault presentation
```

---

# 52. Calibration

Radar calibration is used to maintain optimum system performance.

Functions include:

- Channel balancing
- Detection of RF-path variation
- Detection of row-to-row imbalance
- Performance assessment
- Verification that measurements remain within operational range

Calibration measurements contribute to radar-status evaluation.

---

# 53. Analogue Injection

Analogue Injection is a diagnostic technique used to test significant portions of the transmitter and receiver signal chain.

It can inject test signals at appropriate IF / RF points.

Purpose:

- Test receiver-chain serviceability
- Test transmitter-related paths
- Test analog hardware paths
- Support fault isolation

---

# 54. Digital Injection

Digital Injection is used to test the performance of digital processors.

Purpose:

- Check processing functions
- Verify digital radar processing
- Support diagnostic isolation independent of some analog/RF hardware stages

---

# 55. Operating Modes and ECCM Features

The uploaded material identifies radar modes including:

- Peacetime / Wartime-related operation
- Frequency agility
- Frequency diversity
- Least Jammed Frequency operation

Frequency-diversity options include forms such as:

- Fixed F1-F2
- Fixed F2-F1
- Sequential
- Random

Frequency-agility options include:

- Least Jammed Frequency
- Random
- Beam-to-Beam
- Pulse-to-Pulse

The radar also uses SLB-related information to reduce false detections caused by side-lobe jammer reception.

---

# 56. Recommended Website Radar Tree

For the website, use progressive disclosure rather than showing the entire engineering tree at once.

Top-level:

```text
3D-ASR
│
├── How Radar Works
│
├── Above Deck
│   └── Active Antenna Group
│       ├── Antenna Group
│       ├── Antenna Spine Group
│       ├── Pedestal
│       └── Rotary Joint
│
├── Below Deck
│   ├── PCR
│   ├── CPR
│   ├── TCU
│   ├── EDR
│   ├── EMCU
│   ├── Engineering Console
│   ├── PAU-I
│   ├── PAU-II
│   ├── UPS
│   └── ADPG
│
├── Signal Flow
│   ├── Transmit Path
│   ├── Receive Path
│   ├── Signal Processing
│   └── Target Output
│
├── Power Flow
├── Control & Communication
├── Ship Interfaces
├── BITE & Fault Diagnosis
└── Maintenance
    ├── Calibration
    ├── Analogue Injection
    ├── Digital Injection
    ├── Preventive Maintenance
    └── Corrective Maintenance
```

When a user selects **ASG**, expand:

```text
Antenna Spine Group
├── FBMT
├── PAG
├── SDR
├── BPS
└── ASG-EMA
```

When SDR is selected:

```text
SDR
├── RDMU
├── IPA
├── CCAU
├── GCBU
├── ECUIB
└── SAMU
```

---

# 57. Recommended Local-AI Knowledge Structure

For the local AI, do not rely only on the original PDF files.

Use a structured knowledge base containing:

```text
3D-ASR Knowledge Base
├── System Overview
├── Radar Tree
├── Subsystem Records
├── Functional Flows
├── Power Flow
├── Control Flow
├── Signal Flow
├── External Interfaces
├── Diagnostics
├── Maintenance
└── Glossary
```

A user question such as:

> How does the radar work?

should retrieve:

```text
System overview
+
SCG
+
Transmit path
+
AAG / ASG
+
Receive path
+
RPG
+
CPR
+
Engineering Console
```

A question such as:

> What does the TCU do?

should retrieve primarily:

```text
TCU record
+
Pedestal relation
+
Antenna rotation flow
```

---

# 58. Recommended JSON / JSONL Architecture

Use:

```text
3dasr_knowledge_base.json
```

as the authoritative structured database for:

- Website
- API
- Unity
- Local server
- Radar tree

Use:

```text
3dasr_rag_chunks.jsonl
```

for Local AI / RAG indexing.

Recommended top-level JSON architecture:

```text
system
├── overview
├── capabilities
├── characteristics
└── operating_modes

radar_tree
├── above_deck
└── below_deck

subsystems
├── aag
├── ag
├── asg
├── fbmt
├── pag
├── sdr
├── pedestal
├── rjsra
├── pcr
├── scg
├── rpg
├── cpr
├── tcu
├── edr
├── emcu
├── ec
├── pau1
├── pau2
├── ups
└── adpg

flows
├── radar_operation
├── transmit_path
├── receive_path
├── signal_processing
├── control_path
├── antenna_rotation
├── power_distribution
└── external_interfaces

diagnostics
├── bite
├── calibration
├── analogue_injection
└── digital_injection

maintenance
├── preventive
└── corrective

glossary
```

---

# 59. Relationship Model

The radar must not be modeled only as a parent-child tree.

Subsystems also have functional relationships.

Example:

```text
PCR
├── belongs_to → Below Deck
├── communicates_with → CPR
├── sends_signal_to → AAG
├── receives_signal_from → AAG
├── coordinates_with → TCU
└── receives_power_from → EDR
```

Recommended relationship types:

```text
belongs_to
contains
communicates_with
sends_signal_to
receives_signal_from
receives_power_from
supplies_power_to
controls
controlled_by
monitors
monitored_by
provides_status_to
interfaces_with
physically_connected_to
```

---

# 60. Suggested Node Schema

Every subsystem record should ideally contain:

```json
{
  "id": "pcr",
  "name": "Process and Control Rack",
  "short_name": "PCR",
  "category": "subsystem",
  "location": "Below Deck",
  "summary": "",
  "purpose": [],
  "functions": [],
  "components": [],
  "inputs": [],
  "outputs": [],
  "signals": [],
  "power": {},
  "relationships": [],
  "bite": {},
  "maintenance": {},
  "keywords": [],
  "ai_context": "",
  "source_references": []
}
```

The `ai_context` field should contain a concise natural-language paragraph suitable for embedding and retrieval.

Example:

```text
The Turning Control Unit (TCU) is a below-deck subsystem of the 3D-ASR. It generates high-power electrical signals used to drive the antenna rotation motors at the commanded speed. It contains motor drivers and a TCU electromechanical assembly and supports soft-start and soft-stop operation.
```

---

# 61. Knowledge Gaps and Audit Notes

The uploaded files provide different levels of detail for different subsystems.

## High detail

- AAG
- ASG
- FBMT
- PAG
- SDR
- RFEA
- Receive / transmit signal paths

## Medium detail

- PCR
- CPR
- TCU
- Engineering Console
- UPS
- ADPG

## Lower internal-detail coverage

- EDR internal modules
- EMCU internal hardware beyond sensors / PLC-level description
- PAU internal subassemblies
- Some subsystem LRU / PCB-level information
- Some maintenance procedures
- Full detailed fault trees for every subsystem

Do not invent additional internal boards, LRUs, connectors, or signal paths unless they are supported by additional technical manuals.

The current dataset is sufficient for:

- System overview
- Radar working explanation
- Interactive radar tree
- Subsystem overview pages
- Signal-flow visualization
- Power-flow visualization
- Basic BITE explanation
- AI question answering
- Unity / MR subsystem navigation

Additional detailed technical manuals would be needed for a complete LRU-by-LRU maintenance knowledge base.

---

# 62. Glossary

| Acronym | Meaning |
|---|---|
| 3D-ASR | 3D Air Surveillance Radar |
| AAG | Active Antenna Group |
| AG | Antenna Group |
| ASG | Antenna Spine Group |
| FBMT | Front-End Beamforming and Monitoring Tray |
| PAG | Power Amplifier Group |
| SDR | Signal Distribution Rack |
| BPS / BPSG | Beamforming Power Supply / Beamforming Power Supply Group |
| RFEA | Row Front End Assembly |
| SLB | Side Lobe Blanking |
| SLB FEA | Side Lobe Blanking Front End Assembly |
| RCBU | Row Control and BITE Unit |
| TXDN | Transmit Distribution Network |
| RXDN | Receive Distribution Network |
| RDMU | Radar Distribution and Monitoring Unit |
| IPA | Intermediate Power Amplifier |
| CCAU | Channel Combination and Amplification Unit |
| GCBU | Global Control and BITE Unit |
| ECUIB | Environmental Control Unit Interface Board |
| SAMU | Sidelobe Amplification and Monitoring Unit |
| PCR | Process and Control Rack |
| SCG | Synthesis and Control Group |
| RPG | Receiver and Processing Group |
| ECM | Electronic Counter Measure |
| CPR | Central Processor Rack |
| PRU | Processing Unit |
| SWR | Switch / Router |
| DKA | Display and Keyboard Assembly |
| TCU | Turning Control Unit |
| EDR | Energy Distribution Rack |
| EMCU | Environmental Monitoring and Control Unit |
| EC | Engineering Console |
| MFC-PC | Multi-Function Console PC |
| NIU-PC | Network Interface Unit PC |
| UPS | Uninterrupted Power Supply |
| PAU | Power Adaptation Unit |
| ADPG | Auxiliary Drying and Pressurization Group |
| ADPU | Auxiliary Drying / Pressurization Unit |
| RJSRA | Rotary Joint and Slip Ring Assembly |
| BITE | Built-In Test Equipment |
| MTI | Moving Target Indicator |
| AMTI | Adaptive Moving Target Indicator |
| CM-CFAR | Clutter Map Constant False Alarm Rate |
| IFF | Identification Friend or Foe |
| SSR | Secondary Surveillance Radar |
| PSR | Primary Surveillance Radar |
| HMI | Human-Machine Interface |
| LRU | Line Replaceable Unit |
| RF | Radio Frequency |
| IF | Intermediate Frequency |
| LO | Local Oscillator |
| A/D | Analog-to-Digital |
| D/A | Digital-to-Analog |
| ECCM | Electronic Counter-Countermeasures |

---

# Final System Summary

The complete 3D-ASR can be understood as five cooperating layers:

```text
1. ANTENNA / FRONT END
   AAG
   AG
   ASG
   FBMT
   PAG
   SDR
   Pedestal

            ↓

2. SIGNAL GENERATION & PROCESSING
   PCR
   SCG
   RPG
   ECM Receiver

            ↓

3. SYSTEM MANAGEMENT
   CPR
   Internal LAN
   Control
   Monitoring
   Logging

            ↓

4. OPERATOR / SHIP INTERFACE
   Engineering Console
   MFC-PC
   NIU-PC
   Ship systems

            ↓

5. SUPPORT INFRASTRUCTURE
   TCU
   EDR
   PAU
   UPS
   EMCU
   ADPG
   BITE
   Calibration
   Maintenance
```

The operational radar loop is:

```text
Generate
→ Amplify
→ Beamform
→ Transmit
→ Reflect from target
→ Receive
→ Beamform
→ Convert
→ Digitize
→ Process
→ Extract
→ Build radar data
→ Display / distribute
```

This document can be used as the human-readable master reference. For production, the recommended next transformation is:

```text
3D_ASR_COMPLETE_KNOWLEDGE.md
        ↓
3dasr_knowledge_base.json
        ↓
3dasr_rag_chunks.jsonl
        ↓
Local AI + Website + Unity / MR
```
