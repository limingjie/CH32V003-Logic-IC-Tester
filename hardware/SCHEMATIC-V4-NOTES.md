# Schematic v4 — KiCad edition (PLAN-V4 "Lite-16")

Native KiCad files, replacing the hand-drawn SVG route:

- `logic-tester.kicad_sch` — the schematic (KiCad 7/8 S-expression format,
  version 20231120; A3 sheet, title block "Logic IC Tester - Lite-16", rev V4).
  **All symbols are embedded in `lib_symbols`** — the file is self-contained
  and opens with no external libraries.
- `logic-tester.kicad_pro` — minimal project file so the folder opens as a
  KiCad project.
- `logic-tester-schematic.png` — preview rendered from the schematic's own
  geometry by `render_preview.py` (not a KiCad export; see Tooling below).
- `pinmap-v4.csv` — per-contact allocation (MCU, GPIO, TSSOP-20 pin, ADC
  channel, MOSFET + gate source).
- `build_schematic.py` — the generator that produced the `.kicad_sch`
  (rerun to regenerate; allocation tables live in the circuit section).
  `check_nets.py` — the connectivity auditor used for validation.

**Revision note (2027-01-01) — contact-4 control corrected.** The previous
revision controlled contact 4's two MOSFETs from a single pin (PWR4_SEL)
through an inverter transistor (Q10). That topology was **wrong and
dangerous**: with the pin HIGH, the GND MOSFET turned on *and* the
inverter pulled the VCC MOSFET's gate low, switching both MOSFETs on at
once and shorting the supply rail — and the DIP-8 power map would have
driven it into exactly that state. It has been replaced by plain two-pin
control (Q2 gate from U1 PC3, Q3 gate from U2 PC2); see the CORRECTION
bullet under "Design notes" below for the full explanation and truth
table. The error was in the circuit topology, not the wiring: the
connectivity audit passed on the old file because it verified the wiring
against the (wrong) intended nets — it could not catch that the intent
itself shorted the rail.

**Consolidation note (2027-01-01, later — owner's decision).** The
corrected two-pin control originally split the pair across the two MCUs
(Q2 gate on U1 PC3, Q3 gate on U2 PC2). That split was itself a residual
risk: one chip resetting while the other held a gate on could not be
excluded by any single writer, because there was no single writer. On
the owner's call the pair has been **consolidated onto U2** by a
pin-for-pin swap: **U2 PC3 now drives Q2 (PWR4_VCC)** and **U1 PC3 now
drives the GND contact-7 MOSFET Q5 (net GATE_GND_C7)**. Both contact-4
pins are now adjacent on one chip (PC2 + PC3); a U2 reset drops both
gates to their pull-defined OFF state, a U1 reset touches neither gate,
and U2's executor is the single writer of the pair — it applies role
changes only through OFF and refuses any SET_GATES bitmask requesting
the forbidden pair (the slave-executor veto). The BAT54 diode interlock
that had been proposed to patch the split-pin version is **retired as
redundant**. Gate totals are unchanged (U1: 4 gates, U2: 5 gates; 9
MOSFETs; budgets 18/18 + 18/18). `check_nets.py` also gained a LOGIC
audit that derives the contact-4 truth table from the drawn circuit and
names the forbidden state and its interlock on every run.

## Tooling — read this before trusting the ERC line

KiCad is **not installed in the sandbox** used to produce these files, and
installing it there failed in practice: `apt-get update` hit a failing
mirror (connection failures on the Ubuntu noble indexes), and the
subsequent `apt-get install -y --no-install-recommends kicad` managed only
~68 MB of downloads in ~35 minutes through the sandbox proxy before being
abandoned as impractical. **Consequence: `kicad-cli` never became
available, so ERC has NOT been run and no KiCad-native PDF/SVG export
exists. Nothing in this delivery should be read as an ERC pass.**

What was done instead, and what it does and does not prove:

1. The `.kicad_sch` was generated programmatically (Python) and **re-parsed
   with kiutils** (pure-Python KiCad file library) — the file is
   syntactically valid KiCad 7/8 format: 13 embedded library symbols, 94
   placed symbols, 82 net labels, 40 sheet texts.
2. A **custom connectivity audit** (`check_nets.py`) rebuilt the netlist
   from the file's own geometry (wire segments, point-on-segment joins,
   junction dots, same-name local labels, global power symbols) and ran
   **135 assertions — all pass, 0 failures**: every CH net runs
   MCU pin → 330 Ω → socket contact with no direct MCU↔socket short; every
   channel pin is asserted to be one of the chip's ADC pins, and each
   chip's channel set is asserted to be exactly its 8 ADC pins; each
   chip's contact order is asserted to follow the package perimeter
   fan-out sequence A7, A4, A5, A3, A6, A1, A0, A2; every
   MOSFET gate lands on its assigned MCU pin; every drain lands on its CH
   net; CJ2301 sources are on the DUT_VCC/+5V rail and CJ2302 sources on
   GND; BUS_TX/BUS_RX (software UART), SWIO, I2C, NRST networks, the TEST
   button and the PTC power-in path all check out.
3. A **bounding-box overlap audit** (`check_overlaps.py`) computed every
   placed symbol's box from its library graphics + pin stubs (transformed
   with the KiCad library→schematic rule below), every sheet-text and
   symbol property-text box (0.60 em/char estimate), and every label box
   (honouring justification), then checked symbol↔symbol, text↔symbol,
   text↔text and label↔symbol intersections with 0.25 mm of slack per
   side. **Result: 0 collisions** (94 symbols, 148 texts, 82 labels).
   The sheet stayed **A3** — the audit passes at A3, so no enlargement
   to A2/A1 was needed. Fixes along the way: staggered channel-resistor
   columns (alternating x) with ref/value pairs side by side above each
   resistor, staggered GND/+5V taps on J2/J3/J5, and MOSFET value texts
   offset away from their source GND glyphs.
4. The PNG preview was rendered from the same geometry and visually
   inspected region by region (both MCUs, socket, MOSFET row incl.
   the contact-4 pair Q2/Q3, headers, NRST stacks, notes block).

## Symbols — standard library parts (readability pass)

The embedded symbols are the **official KiCad 8.0.0 library symbols,
copied verbatim**: `Device:R`, `Device:C`, `Device:Fuse` (F1),
`Connector_Generic:Conn_01x02 / Conn_01x03 / Conn_01x04` (J6, J2/J3,
J4/J5), `power:+5V`, `power:GND`. Two substitutions to know about:

- **MOSFETs:** the generic `Q_PMOS_GSD` / `Q_NMOS_GSD` symbols do not
  exist in KiCad 6/7/8 or master (they were KiCad-5 legacy). The FETs
  therefore use the libraries' root symbols for the standard FET
  drawing — `Transistor_FET:TP0610T` (P-channel) for the CJ2301s and
  `Transistor_FET:BSS138` (N-channel) for the CJ2302s — with
  the placed **Value reading CJ2301 / CJ2302**. Both symbols were
  verified **pin 1 = Gate, 2 = Source, 3 = Drain**, matching the
  Changjing parts, so the electrics are unchanged.
- **Custom symbols remain only where no standard symbol fits:**
  `Local:CH32V003F4P6` (no standard symbol exists; drawn in standard
  style), `Local:DIP16_ZIF` (standard connector symbols number a 2×8
  header odd/even, not in DIP pin order), `Local:SW_Push`.

**Coordinate correction:** KiCad library space is Y-up and schematic
space is Y-down — placing a symbol negates local Y (rot 0). An earlier
generator revision added local Y directly, which would have mirrored
multi-pin symbols (MCU, socket, FET source/drain, header pin order) in
real KiCad. The generator, the netlist audit and the preview renderer
now all apply the true transform (rot 0/90/180/270), and all custom
symbols are defined in true library space.

Recommended first step on the Mac: open the project in KiCad, run ERC, and
fix whatever it flags (most likely candidates: pin-type complaints on the
custom symbols, e.g. MOSFET pins typed passive/input, and the `+5V` local
label on J4 pin 2, which is intentional — it joins the global +5V power
net by name).

## Datasheet verification

- **CH32V003F4P6 (TSSOP-20)** symbol uses the true package pinout
  (WCH datasheet V1.8, cross-checked against this project's v1 pinmap):
  1 PD4 · 2 PD5 · 3 PD6 · 4 PD7/NRST · 5 PA1 · 6 PA2 · 7 VSS · 8 PD0 ·
  9 VDD · 10 PC0 · 11 PC1 · 12 PC2 · 13 PC3 · 14 PC4 · 15 PC5 · 16 PC6 ·
  17 PC7 · 18 PD1/SWIO · 19 PD2 · 20 PD3. No discrepancy found.
  ADC channel map: PA2 = A0, PA1 = A1, PC4 = A2, PD2 = A3, PD3 = A4,
  PD5 = A5, PD6 = A6, PD4 = A7 (8 ADC pins per chip).
- **CJ2301 / CJ2302 (Changjing, SOT-23)**: pin 1 = Gate, 2 = Source,
  3 = Drain — verified against the Changjing CJ2301 datasheet
  (jscj-elec.com, Rev. 2.x: "1. GATE, 2. SOURCE, 3. DRAIN"); CJ2302 is the
  N-channel companion in the same package convention. The standard
  library FET symbols used on the sheet (BSS138 / TP0610T root symbols,
  values reading CJ2302 / CJ2301) carry exactly this numbering
  (G = 1, S = 2, D = 3), and the wiring relies on it: for the CJ2301 VCC
  switches the **source (pin 2) goes to the DUT_VCC rail** and the drain
  (pin 3) to the socket contact (body diode cannot conduct rail→pin
  when off); for the CJ2302 GND switches the **drain (pin 3) goes to
  the contact** and the source (pin 2) to GND.

## Allocation (as drawn — all-ADC revision with fan-out channel order, 2026-12-31)

**Every channel sits on an ADC pin.** Each MCU uses all 8 of its ADC
inputs (A0–A7) as channels, so **all 16 contacts are ADC-readable**. The
main owns the socket's left column (contacts 1–8, B1–B8); the slave owns
the right column (contacts 9–16, T8–T1). To free PD5/PD6 (ADC A5/A6) as
channels, the inter-chip link moved off the hardware UART to a
**software (bit-banged) UART on PC6 (TX) / PC7 (RX)** on both chips — no
hardware UART is used anywhere. The same bus also feeds J5, now a
**DEBUG UART** header (dev console, optional fit). The tester is a
**standalone unit**: the website is parked, the test library lives in
the MCU flash, and the SSD1306 OLED is the only display. The pin budget
closes at exactly **18/18 GPIO per chip**.

**Channel order follows the package perimeter fan-out.** On both chips
the channels are assigned in the sequence **A7, A4, A5, A3, A6, A1, A0,
A2** — MCU pins PD4, PD3, PD5, PD2, PD6, PA1, PA2, PC4 (package pins 1,
20, 2, 19, 3, 5, 6, 14, skipping the non-ADC pins) — which is the order
those pins fan out around the TSSOP-20 perimeter from the pin-1 end. U1
presents the sequence to contacts B1→B8 in order; U2 presents the same
sequence to contacts T1→T8 (C16 down to C9) in order. For the future
PCB: U2 sits on the T side of the ZIF and U1 on the B side, both
presenting this same sequence to the socket, so all 16 channel traces
run straight with no crossings.

### U1 — MAIN (CH32V003F4P6), contacts 1–8

| Pin | GPIO | Function |
|---|---|---|
| 1 | PD4 | CH1 via R1 330 Ω — **ADC A7** |
| 20 | PD3 | CH2 via R2 — **ADC A4** |
| 2 | PD5 | CH3 via R3 — **ADC A5** |
| 19 | PD2 | CH4 via R4 — **ADC A3** |
| 3 | PD6 | CH5 via R5 — **ADC A6** |
| 5 | PA1 | CH6 via R6 — **ADC A1** |
| 6 | PA2 | CH7 via R7 — **ADC A0** |
| 14 | PC4 | CH8 via R8 — **ADC A2** |
| 16 / 17 | PC6 / PC7 | BUS_TX / BUS_RX (software UART) → J5 DEBUG UART + slave |
| 11 / 12 | PC1 / PC2 | I2C SDA / SCL → J4 OLED (R20/R21 4.7 kΩ pull-ups DNP) |
| 10 | PC0 | Gate: VCC contact 1 (Q1) |
| 13 | PC3 | **GATE_GND_C7** — Q5 (CJ2302) gate, GND contact 7, driven directly (100 kΩ pull-down = off default). HIGH = Q5 on. (Held PWR4_VCC until the contact-4 consolidation moved that gate to U2 PC3 — see Design notes) |
| 15 | PC5 | Gate: VCC contact 5 (Q4) |
| 8 | PD0 | Gate: GND contact 8 (Q6) |
| 18 | PD1 | SWIO → J2 (PROG-MAIN) |
| 4 | PD7 | NRST — 10 kΩ (R18) to +5V, 100 nF (C2) to GND |
| 7 / 9 | VSS / VDD | GND / +5V (C4 100 nF decoupling) |

### U2 — SLAVE (CH32V003F4P6), contacts 9–16

| Pin | GPIO | Function |
|---|---|---|
| 1 | PD4 | CH16 via R16 330 Ω — **ADC A7** |
| 20 | PD3 | CH15 via R15 — **ADC A4** |
| 2 | PD5 | CH14 via R14 — **ADC A5** |
| 19 | PD2 | CH13 via R13 — **ADC A3** |
| 3 | PD6 | CH12 via R12 — **ADC A6** |
| 5 | PA1 | CH11 via R11 — **ADC A1** |
| 6 | PA2 | CH10 via R10 — **ADC A0** |
| 14 | PC4 | CH9 via R9 — **ADC A2** |
| 16 / 17 | PC6 / PC7 | TX via R17 1 kΩ → BUS_TX (tri-state when idle) / BUS_RX (software UART) |
| 11 | PC1 | TEST button SW1 to GND (internal pull-up) |
| 10 | PC0 | Gate: VCC contact 16 (Q9) |
| 12 | PC2 | **PWR4_GND** — Q3 (CJ2302) gate, contact 4's GND role, driven directly (100 kΩ pull-down R24 = off default). HIGH = Q3 on. (Not a spare: it has this job in the corrected B4 control) |
| 13 | PC3 | **PWR4_VCC** — Q2 (CJ2301) gate, contact 4's VCC role, driven directly (100 kΩ pull-up R23 = off default). LOW = Q2 on. Both contact-4 gates are on U2 (PC2 + PC3) after the consolidation |
| 15 | PC5 | Gate: GND contact 12 (Q7) |
| 8 | PD0 | Gate: GND contact 13 (Q8) |
| 18 | PD1 | SWIO → J3 (PROG-SLAVE) |
| 4 | PD7 | NRST — 10 kΩ (R19) to +5V, 100 nF (C3) to GND |
| 7 / 9 | VSS / VDD | GND / +5V (C5 100 nF decoupling) |

## Design notes embodied in the sheet

- **The ADC replaces the comparator bank** (the v3 LM339 bank is gone):
  per-pin voltage measurement with software thresholds, input-current
  signature from the drop across each channel's own 330 Ω, and the
  pre-power pull-signature scan (internal pull-up/pull-down) before any
  MOSFET closes. With the all-ADC allocation the scan and the voltage /
  current-signature measurements run on **every** contact, not a subset.
- **Fan-out channel order (routing intent):** the channel-to-contact
  assignment is a pure permutation chosen for the future PCB, not for
  the schematic's readability: both MCUs present the ADC sequence
  A7, A4, A5, A3, A6, A1, A0, A2 (the F4P6's perimeter fan-out order
  from the pin-1 end, package pins 1, 20, 2, 19, 3, 5, 6, 14) to the
  socket — U1 to B1–B8, U2 to T1–T8 — so with U2 placed on the T side
  and U1 on the B side, every channel trace runs straight from MCU pin
  through its 330 Ω to its contact with no crossings. Firmware must use
  the permuted map in `pinmap-v4.csv`, not a numeric A0→B1 assumption.
- **Delivered-rail check:** because every VCC contact sits on an ADC pin,
  firmware measures the actual voltage delivered to the DUT's own power
  pin — through its CJ2301 — before and during a test, instead of trusting
  the rail.
- **Pulls off while measuring:** an enabled internal pull-up/pull-down
  would shift the measured voltage through the 330 Ω resistor, so pulls
  are enabled only for the scan / open-pin steps, never during a voltage
  reading.
- **Software UART trade:** moving the bus to bit-banged PC6/PC7 costs
  firmware effort and bus speed (ample for test vectors) and buys two
  more ADC channels (PD5 = A5, PD6 = A6). The bus topology is unchanged:
  one multidrop BUS_TX/BUS_RX pair serves the debug console (J5 DEBUG
  UART, 5 V levels, optional fit), main and slave; slave TX joins
  through 1 kΩ and tri-states when idle.
- **Single-button UI:** SW1 on U2 PC1 does both jobs: **short press =
  TEST, long press = NEXT** (internal pull-up, button to GND).
- **Power matrix:** CJ2301 on contacts {1, 4, 5, 16} (B1, B4, B5, T1);
  CJ2302 on contacts {7, 8, 12, 13} (B7, B8, T4, T5). Every gate has a
  100 kΩ resistor to its OFF state (CJ2301 gates pulled up to DUT_VCC,
  CJ2302 gates pulled down to GND), so the matrix is off before firmware
  runs. Firmware interlock is break-before-make, one power map at a time.
- **CORRECTION — B4 dual-role control was wrong and dangerous in the
  previous revision, and has been replaced.** Contact 4 is VCC for
  74x73/74x77 but GND for the DIP-8 CD40107. The previous revision drove
  both of its MOSFETs from **one** pin (U1 PC3, net PWR4_SEL) through an
  inverter transistor Q10: the pin fed Q3's gate (via 1 kΩ R31) and
  Q10's gate, and Q10's drain pulled Q2's gate low. Work the states
  through and it shorts the rail: with the pin **HIGH**, Q3 (GND) turns
  on — and Q10 also turns on, pulling Q2's (VCC) gate low, which turns
  Q2 on too. Both MOSFETs on at once = the DUT_VCC rail shorted to GND,
  and the DIP-8 power map (the very reason the pair exists) would have
  driven the pin HIGH and hit exactly that state. The claimed "Hi-Z =
  both off" was the only safe state of the three. The topology was
  removed before any board was built; Q10, R31 and R32 no longer exist.
  **Corrected circuit (what is on the sheet now):** each MOSFET has its
  own gate pin and no inverter — Q2 (CJ2301, VCC) gate is driven
  **directly by U2 PC3** (net **PWR4_VCC**), keeping its 100 kΩ pull-up
  to DUT_VCC (off default); Q3 (CJ2302, GND) gate is driven **directly
  by U2 PC2** (net **PWR4_GND**), keeping its 100 kΩ pull-down to GND
  (off default). U2 PC2 is therefore not a spare — it has this job.
  MOSFET count is back to **9 total** (4× CJ2301, 5× CJ2302).
  The corrected circuit first landed with the pair split across the two
  MCUs (Q2 gate on U1 PC3); the owner's consolidation then swapped it
  onto U2 (see the Consolidation note at the top of this file): U1 PC3
  now drives Q5, the GND contact-7 MOSFET (net GATE_GND_C7). Truth
  table (both pins are U2's):
  - U2 PC3 LOW + U2 PC2 LOW = contact 4 is VCC
  - U2 PC3 HIGH + U2 PC2 HIGH = contact 4 is GND
  - U2 PC3 HIGH + U2 PC2 LOW = OFF (also the power-up/reset state, guaranteed by the gate pulls)
  - U2 PC3 LOW + U2 PC2 HIGH is FORBIDDEN (both MOSFETs on) — covered by the slave executor's veto: U2's executor changes contact 4's role only through OFF (break-before-make) and refuses any SET_GATES bitmask requesting the forbidden pair

  Be clear about what protects the rail now: **not** structure. The
  pull resistors guarantee the safe OFF state at power-up/reset of
  either chip (both gate pins live on U2, so a reset of U1 cannot touch
  them and a reset of U2 drops both to OFF), and after that the
  interlock is the slave executor's veto — a single writer on a single
  chip, which is exactly what the split-pin version lacked. The BAT54
  diode interlock proposed for the split-pin version is retired as
  redundant. Any earlier text in this project's documents claiming a
  short was "structurally impossible" referred to the removed topology
  and was wrong even about that.
- **Power in:** J6 +5V → F1 PTC (500 mA hold; 1206L050 shown as an example
  part) → +5V net; DUT_VCC rail is that same net. C1 10 µF bulk. The PTC
  is the hard backstop — there is no current-limiter IC, so the pre-power
  scan and the firmware interlock are the primary protection.
- **OLED** is an SSD1306 I2C module on J4; its on-module pull-ups are
  assumed, R20/R21 are DNP footprints.
- Channels are drawn with real wires (MCU → 330 Ω → label; label → socket
  pin); long cross-sheet runs use net labels, per the drafting brief.
