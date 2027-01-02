# Lite-16 firmware — unpowered detection + powered identification (Stages 0–4)

The Lite-16 logic IC tester's firmware: the identification
funnel of FIRMWARE-PLAN §7, running on the breadboard rig. Two CH32V003F4P6,
sixteen 330 Ω channels, one button, six MOSFET power switches,
and a report the master prints over SWIO.

- **Stage 0 + Stage 1 (unpowered):** a pairwise diode scan over
  all 16 socket contacts (each contact takes a turn as the driven
  return while the others are weakly pulled and ADC-read), the
  common-node analysis, and a match against a small built-in
  power-map table (Standard DIP-16/14, DIP-8 CD40107, Rotated
  73/77/78, Rotated 90/92/93, CD4049/4050). This answers *which pin is GND, which pin is VCC, and
  does that pair match a known power map?* — without ever
  powering the chip. **This part is proven on hardware**
  (CD4017, 74HC132, and the founding fake "74LS191" all matched
  exactly, 2026-12-31).
- **Stage 2 + Stage 3 (powered):** if — and only if — the
  Stage-1 match is a map the six fitted gates can serve (VCC
  on contact T1, T4 or B1; GND on contact B8, B7 or B4 — every
  map in the table), the tester powers the
  chip through the MOSFETs, runs the §7 fight-probe pin
  classification (INPUT / OUTPUT / NC-TRI-ST), and then the §7
  family-signature release test on the pins classified INPUT
  only (TTL-type vs CMOS) — outputs are never release-tested, so
  their votes cannot pollute the family verdict. The release
  test is the only family evidence in this build: it splits
  TTL-type inputs (probably 74LS — standard TTL, ALS, S and F
  source input current too) from CMOS, and does not split HC
  from CD4000. There is
  **no automatic scan**: after the boot
  checks the master idles, and a scan runs only when the button
  is pressed.
- **Stage 4 (powered): functional identification.** A
  data-driven library (in the spirit of FIRMWARE-PLAN §8)
  of step tables — SET / PULSE_N / EXPECT / EXPECT_Z / COUNT —
  run in the same powered session, but only for entries whose
  expected INPUT/OUTPUT pin pattern matches the Stage-3
  classification exactly (a special tri-state rule covers the
  buffers; see below). The library is complete for every map
  the hardware can serve: **143 entries covering 159 part
  numbers** across 74HC, 74LS and CD4000 — gates, flip-flops,
  latches, counters, shift registers, muxes, decoders and
  display drivers (tools/library_def.py is the authoring
  source; `../docs/catalogue-audit.md` is the census). Its
  founding subset shows the shapes: the counter cluster
  **74191 / 74192 / 74193** (split by pin-14's role —
  clock vs clear — and by count modulus, 10 vs 16, then
  confirmed by async-load readback and reverse counting); the
  common DIP-14 gates **74HC00, 08, 32, 86, 132** (one
  shared quad 2-input layout — inputs {1,2,4,5,9,10,12,13},
  outputs {3,6,8,11}, gate 2 on pins 4/5 → 6 — split by truth
  table; the 00 and the 132 share layout *and* truth table, so
  they form one twin entry, like the inverters below);
  **74HC02** (mirrored NOR layout); the hex inverters
  **74HC04 / 74HC14 / CD40106B** (one layout); and the
  tri-state buffers **74HC125 / 74HC126** (split by enable
  polarity, with an EXPECT_Z check that a disabled output
  really lets go). The result line composes the family from
  Stage 3 (74LS… for a TTL-type verdict; hedged class wording for
  CMOS, which this build cannot split further).

  *Step storage (PK1):* the tables are bit-packed — one shared
  dictionary of (mask, values) payloads plus a byte stream per
  entry (tools/library_def.py is the authoring source,
  tools/gen_library.py the packer; 1,390 B of 10 B/step structs
  became 397 B of dictionary + streams in the founding
  library). tools/sim_stage4.py parses the packed records out
  of common/library_slave.h, proves each expands back to the
  reference image step-for-step, and runs its model matrix
  against the expanded images.

  *Residency:* the whole library lives on the slave. An
  earlier split kept five bench entries master-resident; the
  console build's 16 K fit reversed it (2027-01-01 fit pass),
  so **no entry is master-resident now**. The master keeps a
  packed index with no pointers — a table of the unique
  (in-mask, out-mask) tuples plus one index byte and one
  flags byte (kind, power map, tri-state) per entry — and
  every candidate is a compact PK3 record in the SLAVE's
  flash (common/library_slave.h): a form-S record (pairs
  packed onto their masks), a form-T record (a fixed-mask
  combinational entry stored as its truth table), or a
  form-P record (pair references into a shared 255-pair
  pool), indexed by a one-byte length table. At
  identification time a candidate's record is
  expanded by the slave into the fetch image on the first
  CMD_FETCH and served from its RAM — step
  timing never crosses the bus, and a failed fetch just skips
  the candidate. The sim expands slave records from their
  bytes exactly as the slave does, so the fetch path is
  proven with the rest.

  *Tri-state matching rule:* a disabled tri-state output
  classifies as INPUT at Stage 3, so the 125/126 entries do not
  demand exact mask equality. They match when every pin the
  entry will drive is classified INPUT and declared an input,
  every entry output is classified OUTPUT or INPUT (never the
  reverse), and no classified pin is left unexplained — and
  their first steps hold the enables inactive and verify Z on
  all outputs before enabling anything. The engine still never
  drives an entry-declared output pin, on any entry.
  *Accepted residual:* that rule is not airtight. A released
  open-collector / open-drain output follows pulls exactly
  like an input, so Stage 3 can classify it INPUT and an
  entry may later drive it; if the part then pulls it down,
  the two fight through the channel's 330 Ω, which bounds the
  current to ≈15 mA. That bound is why the residual is
  accepted rather than engineered away.

## What this is / is not

**Is:** Stages 0–4 of the funnel on a breadboard, with the
plan's power-sequencing and fault rules implemented.
The master's default build is the OLED product build (Phase 3,
below); the SWIO console build is the same source with
`DEBUG=1`.

**Is not:** the tester. The Stage-4 library holds 143 entries
covering 159 part numbers — catalogue-complete for every map
the hardware can serve (see `../docs/catalogue-audit.md`) —
and all **6** power MOSFETs of the final design are fitted, so
every map in the table (standard, CD4049/4050, DIP-8, both
rotated seats) is powered, not just matched. The servable-map
refusal remains in the code for any future map whose contacts
have no gates. Thresholds are the plan's
figures, unchanged through the bench passes — they were
validated as-is.

**Honest limits of Stage 4:** static vectors cannot split
Schmitt from non-Schmitt twins on a shared layout, and no
measurement in this build can split HC from CD4000 (while a
channel drives, its ADC reads the MCU side of the 330 Ω, not
the DUT pin, so a loaded drive reading cannot classify) — so a CMOS hex inverter is reported as
"hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)", the full
union, never as one bare number. (The 74HC00 and 74HC132 are
exactly such a pair: one shared layout, one truth table, only
the 132's Schmitt inputs differ — so a quad NAND is reported
as the twin "74HC-class 00 / 132 (NAND; Schmitt split not
available)", never as one bare number.) A CMOS counter is reported as "74HC-class 19x" —
CD4000 has no such part, but the wording stays a class, not
a proof, because nothing in this build electrically confirms
HC over CD4000.

## Fitted power hardware (this build)

All six MOSFET channels of the final design, per
`../hardware/pinmap-v4.csv`, plus the F1 PTC in the 5 V feed:

| Switch | Rail → contact | Device | Gate pin | Default |
|---|---|---|---|---|
| Q9 | VCC → contact 16 (T1) | CJ2301 (P-ch) | **U2 (slave) PC0**, active LOW | 100 kΩ pull-up = OFF |
| Q2 | VCC → contact 13 (T4) | CJ2301 (P-ch) | **U2 (slave) PD0**, active LOW | 100 kΩ pull-up = OFF |
| Q1 | VCC → contact 1 (B1) | CJ2301 (P-ch) | **U1 (master) PC0**, active LOW | 100 kΩ pull-up = OFF |
| Q6 | GND → contact 8 (B8) | CJ2302 (N-ch) | **U1 (master) PD0**, active HIGH | 100 kΩ pull-down = OFF |
| Q5 | GND → contact 7 (B7) | CJ2302 (N-ch) | **U1 (master) PC3**, active HIGH | 100 kΩ pull-down = OFF |
| Q3 | GND → contact 4 (B4) | CJ2302 (N-ch) | **U1 (master) PC5**, active HIGH | 100 kΩ pull-down = OFF |

Q1, Q2 and Q3 (with their 100 kΩ pulls) are the new fits of the
6-gate build; Q9, Q6 and Q5 were fitted from the start. None of
the gate pins is a DUT channel in the pinmap
(the channel tables use PD4, PD3, PD5, PD2, PD6, PA1, PA2, PC4
on each chip), so gates and channels never collide. Every
contact is single-role, so no gate combination can short the
rail. The slave's two VCC gates are driven over the bus
(`CMD_SET_GATES`, whose payload byte is their complete state);
the master's VCC gate and three GND gates are local.

## Safety rules (implemented, plan §6)

- **One door in.** `power_on()` in `master/main.c` is the only
  code that can turn any gate on. It runs only after a Stage-1
  match (exact, or the §7 GND-unique provisional for LS parts)
  **and** a servable-map check. Every other gate write in both
  firmwares is an OFF write or the boot preload.
- **GND on first, VCC off first** — in every path, including
  faults. The single documented exception is the bus-fault path:
  the master keeps its GND gate on for up to 1 s while the
  slave's 500 ms protocol watchdog guarantees its VCC gate drops.
- **Boot state is OFF by construction.** On both chips the gate
  latches are preloaded to OFF *before* the pins become outputs
  (a P-channel latch resets to 0 = ON if you get the order
  wrong), and the 100 kΩ pulls hold every gate off in reset.
  At boot the master always sends ALL_OFF, then requires a
  POLL reply showing both of the slave's VCC gates OFF; no reply, a short
  reply, or a VCC still on disables scans entirely (fail closed).
- **Fresh acknowledgement.** A `SET_GATES` is believed only when
  a POLL *sent after it* reports the slave's gate latch in the
  requested state (`POLL_STATUS_VCC_ON` for contact 16,
  `POLL_STATUS_VCC13_ON` for contact 13). No confirmation, no
  proceed — an unconfirmed gate state is a fault. (The master's
  own VCC gate, contact 1, is a local latch write; no bus
  confirmation exists or is needed.)
- **Slave drops its gates on:** `CMD_ALL_OFF`, `SET_GATES` with
  the bits clear, the 500 ms protocol watchdog (which counts a
  live gate as "not off" even with all channels Hi-Z), an IWDG
  reset, and any other reset (the pull-ups do it in hardware).
- **Channels are Hi-Z when power moves.** Every gate transition
  happens with all 16 channels Hi-Z; the first powered action is
  the §7 rail-collapse check (delivered VCC read back at the
  contact; a collapsed rail aborts power immediately, before
  anything else happens), followed by a read-only pin-voltage
  census.
- **Bounded powered time.** Power comes off at the end of
  Stage 4, on any fault, and unconditionally 30 s after
  switch-on if anything hangs.
- **Stage 4 drives only classified inputs.** The engine's one
  drive path refuses any pin that is not both declared an
  input by the running entry *and* classified INPUT by
  Stage 3 — a wrong step table cannot drive an output or a
  power pin. Entries whose pin pattern does not match the
  classification are skipped without driving a single pin.
- **Slave hardware IWDG (plan §5 layer b) — implemented.** The
  slave enables its IWDG at boot (≈ 500 ms nominal: LSI
  ≈ 128 kHz, prescaler /64, reload 1000) and feeds it once per
  main-loop pass; if the slave firmware itself hangs with a
  VCC gate on — the hole the protocol watchdog cannot cover —
  the IWDG resets it and the gates' pull-ups drop the gates.
- **Master hardware IWDG — implemented** (Claude's six-gate
  review). The 6-gate design put a VCC gate on the master
  (Q1, contact 1 / B1, for the CD4049/4050 map), which killed
  the old argument that a hung master leaves only GND on: a
  hung master could have held B1's VCC beyond every slave
  watchdog's reach. The master now runs the same IWDG
  configuration as the slave, started after its gate latches
  are preloaded OFF, and fed only at points that prove real
  progress (idle-loop passes, Stage-0 measurements, Stage-3
  verdicts, Stage-4 steps/pulses, the power-abort retry).
  A master reset drops its own gates via the boot preload;
  the slave's watchdogs clear the rest within ≈ 500 ms.

## Wiring

The bench wiring diagram (`../hardware/bench-wiring.svg`) plus
the six MOSFET channels above. The short version:

- U1 (master) channels → contacts 1–8, U2 (slave) channels →
  contacts 16–9, each via its own **330 Ω** resistor, in the
  fan-out order PD4, PD3, PD5, PD2, PD6, PA1, PA2, PC4.
- MOSFETs: each CJ2301 (VCC) has source → +5 V (via F1 PTC),
  drain → its contact, gate → its pin with 100 kΩ pull-up to
  +5 V: Q9 → contact 16 / U2 PC0, Q2 → contact 13 / U2 PD0,
  Q1 → contact 1 / U1 PC0. Each CJ2302 (GND) has drain → its
  contact, source → GND, gate → its pin with 100 kΩ pull-down:
  Q6 → contact 8 / U1 PD0, Q5 → contact 7 / U1 PC3,
  Q3 → contact 4 / U1 PC5. (CJ2301/CJ2302 pinout: 1 = Gate,
  2 = Source, 3 = Drain.)
- Bus: PC6 ↔ PC6, one wire, with the **1 kΩ** resistor in U2's leg.
- Button: U2 **PC1** to GND (internal pull-up; press = run scan).
- Console: the master's **SWIO (PD1)** → WCH-LinkE. The master
  prints the report with ch32fun's SWIO debug printf; read it on
  the host with `minichlink -T` (see Flash / Running below).
  The data flow is a strict relay: the master dispatches tasks
  over the PC6 bus, the slave replies with status/data, and the
  master relays everything to SWIO. The slave never prints.
- There is **no UART in this build**: PC7 is unconnected, PC6 is
  the inter-chip bus only.
- Both chips: VDD (pin 9) → 5 V, VSS (pin 7) → GND, 100 nF each,
  PD7/NRST unconnected.

## Build

Needs a RISC-V GCC toolchain (`riscv64-unknown-elf-gcc` or
`riscv-none-elf-gcc`) — the same one the other ch32fun projects use.

```
cd master && make build            # -> main.bin (OLED product build, the default)
cd master && make DEBUG=1 build    # -> main.bin (SWIO console build)
cd ../slave && make build          # -> slave.bin
```

Both firmwares build against the vendored minimized ch32fun at
`~/workspace/logic-tester/ch32fun/` (copied from the owner's
CH32V003-Segment-LCD repo, plan Rev 8), clocked at the full
48 MHz via each directory's `funconfig.h`.

**OLED build of the master (Phase 3):** the default `make`
above — one `main.c`, one binary (`main`); the Makefile's only
definition is `DEBUG=1`, which selects the console build
instead (printf live, the OLED code compiled out). No console
printf at all in this build
(the calls are macro-discarded, so the debug strings are never
linked), and the plan's screens on an SSD1306/SSD1315 128×64
module wired to U1 PC1 (SDA) / PC2 (SCL) — the plan's pins,
unused by the bench rig, so there is no conflict. The build is
**bench-proven** (2027-01-01: works as well as the debug
console). Screens: a lean boot splash (title, the three
families on one line, `INSERT CHIP` / `PRESS BUTTON TO
TEST`), a stage-progress screen with
a progress bar on the bottom row (it advances once per return
contact through the Stage 0 census and once per later stage
boundary — Stage 0 no longer looks frozen), a fault screen,
and a result screen (v4, fixed layout) that always fits one
128×64 screen: the name rows — family + IC code only, never
the console name's parenthesised function suffix (a
candidate set spanning two families combines on one line,
like the 139/CD4556B fold (`74HC139/CD4556`); only the
hex-inverter union, with five candidates, takes two rows:
`74HC04/14` over `CD40106/4069/4584`; the console
keeps its full names; a fingerprint-only result shows
`FAMILY: <family>` over `NO LIBRARY MATCH`), a function row
(the part's label in its digit-x form — `4X D FLIP-FLOP`,
`6X INVERTER` — shortened by an OLED-only abbreviation pass
when it exceeds the line; a counter's confirmed modulus
rides on the same row, `UP/DOWN COUNTER MOD16`), a
Schmitt note row (`SCHMITT NOT TESTABLE`) for the entries
whose candidates split on Schmitt input type and whose name
takes one row (the 00/132 and CD4011/4093 twins, the
hex-inverter union under an LS verdict), the package and
power pins sharing one row — package at the left, the power
group right-aligned in colon form (`DIP-16` … `VCC:16
GND:8`, exactly 21 chars at the widest; the old MAP line is
gone), a counts row spelled out in the same digit-x form
(`8X INPUTS 4X OUTPUTS`; inputs + outputs ≤ 14 on any seat,
so the row is bounded at exactly 21 chars), and the part
drawn as an IC at the bottom of the screen: pin letters over
leads into a shell that carries the pin numbers in 3×5
mini-digit glyphs, the body at the part's real pin count
(a DIP-14's empty socket positions do not appear);
V = VCC, G = GND, I = input, O = output, X = NC. Driver and
UI live in `master/oled.h`; the layout can be exercised on
the host with `tools/mock_result.c` (compile it with any C
compiler and run it — it prints the result screens as text,
the drawing as ASCII art), and `tools/audit_screens.py`
asserts the CONTENT of every entry's screen (all 143 ×
every family verdict) against the real composer.

## Flash — one chip at a time

**Flash one chip at a time: the LinkE's SWIO wire goes to the
target chip's PD1 only, never both PD1s at once** (the two chips
are identical and SWIO has no per-chip addressing — both would
answer at once). The alternative is to hold the other chip in
reset (its PD7 tied to GND) while flashing. A chip's identity is
simply which firmware image is in it (`main.bin` → the chip
wired to contacts 1–8, `slave.bin` → the chip wired to
contacts 16–9), and the two chips talk over the PC6 bus wire.

```
cd master && make flash    # with SWIO on U1's PD1 only
cd ../slave && make flash  # with SWIO on U2's PD1 only
```

**Running:** once both chips are flashed, put the SWIO wire on
the **master (U1)** and leave it there — at runtime the master's
SWIO carries the print stream to the LinkE. The slave's SWIO is
not connected while running; the slave never prints.

Note: the vendored `minichlink` in `ch32fun/` is a **macOS arm64**
binary, so it runs natively on an Apple-Silicon Mac. On Linux,
build minichlink from the upstream ch32fun source
(`make -C ch32fun/minichlink` in a full ch32fun checkout) and point
`MINICHLINK` at it, or flash/view from a Mac.

## What you should see

With SWIO on the master, start the terminal and then power (or
reset) the board:

```
minichlink -T        # terminal-only mode; -T must be the last argument
```

A standard-map part (this example is the reference 74HC132)
now runs through the powered stages (values are the bench
part's; lines the firmware prints verbatim):

```
[BOOT] Master ready.
PING -> ACK
[BOOT] Slave POLL: btn 0, status 0x00.
[SCAN] Ready.

[SCAN] Button pressed - identifying.
[SCAN] Stage 0: unpowered census
  ... (representative clamp lines only; the full counts
       dump appears on NO MATCH, below)
  Lower-rail common node : pin 7  (13 of 13 pins)
  Upper-rail common node : pin 14  (13 of 13 pins)
  Populated contacts     : 14 (DIP-14 span)
  Empty contacts         : none
[SCAN] Stage 1: power map match
  GND detected on PIN 7
  VCC detected on PIN 14
  Map = "Standard DIP-14" - exact match.
[SCAN] Stage 2: power up (GND first, then VCC)
  GND 7 ON (U1 PC3).
  VCC 16 ON (Q9 (U2 PC0)) confirmed.
  Rail: VCC 5.01 V, GND 0.01 V.
[SCAN] Stage 3: pin classification (fight probe)
  PIN  1 : INPUT     follows pull
  PIN  7 : GND       power switch Q5 (U1 PC3)
  PIN 14 : VCC       power switch Q9 (U2 PC0)
  ...
  PIN  1 : 0.04 V at ~3 us -> CMOS-class input
  ...
  Family: CMOS class (74HC/CD4000).
[SCAN] Stage 4: functional identification
  Candidate: NAND (00/132)...
  Identified: 74HC-class 00 / 132 (NAND; Schmitt split not available).
[SCAN] Result: 8 inputs, 4 outputs, power map "Standard DIP-14".
  Power off: VCC 16 OFF, GND 7 OFF.
```

Every map in the current table is servable, so the refusal
path is dormant; it stays as the second door in for any future
map whose contacts have no gates — such a match is refused,
never powered:

```
[SCAN] Stage 2: SKIPPED - "<name>" not servable.
[SCAN] No power applied.
```

On a NO MATCH the full per-contact clamp-count table is dumped —
per the approved console rule, the full dump appears only then.
An empty socket reports "No chip detected".

### Expected results on the reference parts

- **74HC132** (genuine): Stage 4 pattern matches the shared
  quad-NAND entry → `Identified: 74HC-class 00 / 132 (NAND;
  Schmitt split not available).` A genuine 74HC00 lands on the
  same twin verdict — the two cannot be split by vectors.
- **74HC32** (genuine): the same shared quad layout with an OR
  truth table → `Identified: 74HC-class 32 (4X OR gates).`
- **CD4017**: entered like everything else on its map →
  `Identified: CD4017B (decade counter).`
- **The fake "74LS191"**: Stages 0–3 fingerprint it as a CMOS
  counter on the 191/192/193 pattern and Stage 4 names it —
  bench-proven: `Identified: 74HC-class 193 (CMOS; HC not confirmed) (COUNT modulus 16 confirmed).`

## Detection-logic simulation

The Stage 0/1 analysis logic (thresholds, span rule, map table,
seat-aware pin translation) is mirrored in
`tools/sim_detection.py` and checked against synthetic diode
matrices for a rotated-seat 74HC73, a standard DIP-14 part, a
DIP-8 CD40107B, a standard part with NC pins (the match must
hold), an empty socket, a CD4049, TTL-type GND-only fallbacks
(standard, 4049-shaped, and both rotated seats), and a census
that fits both rotated seats (it must match nothing — the two
seats share {VCC T4, GND B4}):

```
python3 tools/sim_detection.py   # 12/12 cases pass
```

The Stage-4 engine (pattern matcher, step executor, name
composer) is mirrored in `tools/sim_stage4.py` against
pin-level models written from the datasheets, across the
whole library (143 models at the completion pass, plus
targeted cases: a static-output non-counter on the counter
pattern, the buffers with their outputs classified INPUT and
as OUTPUT, and the CD4046B possible-match guard). Each model
must be identified as exactly its own entry and rejected by
all others:

```
python3 tools/sim_stage4.py   # all assertions pass
```

(The powered stages' analogue behaviour — fight probe and
release test — is not simulated; those mechanisms are
the plan §7 procedures and are bench-verified instead.)

## Files

```
common/bus.h         §5 bus protocol: frames, CRC-8, soft-UART on PC6;
                     SET_GATES / RELTEST / gate status bit included
common/pinmap.h      channel tables (SLAVE_BUILD selects the half)
common/channels.h    channel mode application + ADC/level reads
                     + the §7 release test (chan_release_test)
common/library_slave.h
                     GENERATED PK3 slave library (all 143 entries)
master/main.c        scan, analysis, power sequencing, Stages 2/3
                     (classification, family),
                     Stage 4 functional ID (engine + index),
                     report via SWIO printf (relays the slave)
master/oled.h        OLED driver + all product-build screens
slave/slave.c        pin executor + button + VCC gates (PC0/PD0)
                     + 500 ms protocol watchdog + hardware IWDG
                     + PK3 record expansion for CMD_FETCH
tools/library_def.py the library's authoring source (143 entries)
tools/gen_library.py packer: library_def.py -> main.c index +
                     common/library_slave.h (asserts every record
                     expands to its reference image)
tools/sim_detection.py
tools/sim_stage4.py
tools/mock_result.c  host mock-ups of the result screens
tools/audit_screens.py
                     content audit of every result screen
                     (143 entries x every family verdict)
```
