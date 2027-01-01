# Lite-16 POC firmware — unpowered pin detection only

A breadboard proof-of-concept for the Lite-16 logic IC tester:
**Stage 0 + Stage 1 of the identification funnel** (FIRMWARE-PLAN §7)
and nothing else. Two CH32V003F4P6, sixteen 330 Ω channels, one
button, and a report the master prints over SWIO. It answers three questions about the chip
in the socket — *which pin is GND, which pin is VCC, and does that
pair match a known power map?* — without ever powering the chip.

## What this is / is not

**Is:** an unpowered pairwise diode scan over all 16 socket
contacts (each contact takes a turn as the driven return while the
others are weakly pulled and ADC-read), the common-node analysis,
and a match against a small built-in power-map table (Standard
DIP-16/14/8, 74x73/77, 74x90/92/93, 74x76). One scan runs
automatically 1 s after boot; after that, press the button.

**Is not:** the tester. There are **no MOSFETs and no OLED** in
this build, the socket is never powered, and there is no family
signature (Stage 2) and no functional test (Stage 3). Input/output
classification needs power and comes later, with the MOSFET stage.
Thresholds (GND-clamp > 3.8 V, VCC-clamp < 1.2 V) are first-pass
values from the plan's arithmetic; the Phase-1 bench pass may
calibrate them against real parts.

## Wiring

Exactly the POC wiring diagram: `../../hardware/poc-wiring.svg`.
The short version:

- U1 (master) channels → contacts 1–8, U2 (slave) channels →
  contacts 16–9, each via its own **330 Ω** resistor, in the
  fan-out order PD4, PD3, PD5, PD2, PD6, PA1, PA2, PC4.
- Bus: PC6 ↔ PC6, one wire, with the **1 kΩ** resistor in U2's leg.
- Button: U2 **PC1** to GND (internal pull-up; press = run scan).
- Console: the master's **SWIO (PD1)** → WCH-LinkE. The master
  prints the report with ch32fun's SWIO debug printf; read it on
  the host with `minichlink -T` (see Flash / Running below).
  The data flow is a strict relay: the master dispatches tasks
  over the PC6 bus, the slave replies with status/data, and the
  master relays everything to SWIO. The slave never prints.
- There is **no UART in this POC**: PC7 is unconnected, PC6 is
  the inter-chip bus only, and PC0 is unused.
- Both chips: VDD (pin 9) → 5 V, VSS (pin 7) → GND, 100 nF each,
  PD7/NRST unconnected.

## Build

Needs a RISC-V GCC toolchain (`riscv64-unknown-elf-gcc` or
`riscv-none-elf-gcc`) — the same one the other ch32fun projects use.

```
cd master && make build    # -> main.bin
cd ../slave && make build  # -> slave.bin
```

Both firmwares build against the vendored minimized ch32fun at
`~/workspace/logic-tester/ch32fun/` (copied from the owner's
CH32V003-Segment-LCD repo, plan Rev 8), clocked at the full
48 MHz via each directory's `funconfig.h`.

## Flash — one chip at a time

**Flash one chip at a time: the LinkE's SWIO wire goes to the
target chip's PD1 only, never both PD1s at once** (the two chips
are identical and SWIO has no per-chip addressing — both would
answer at once). The alternative is to hold the other chip in
reset (its PD7 tied to GND) while flashing. A chip's identity is
simply which firmware image is in it (`main.bin` → the chip wired
to contacts 1–8, `slave.bin` → the chip wired to contacts 16–9),
and the two chips talk over the PC6 bus wire.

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

```
[BOOT] Master ready.  CH32V003 @ 48 MHz, POC build (unpowered detection only).
[BOOT] Slave check ... PING -> ACK
[BOOT] Slave ready.
[BOOT] Slave status (relayed via POLL): channels safe, button released.
[BOOT] Power switches: not fitted in this POC - the socket is never powered.

[SCAN] Auto scan (1 s after boot) - starting identification.
[SCAN] Stage 0: unpowered census (pairwise diode scan)
  return contact  4 : GND-test clamps  0, VCC-test clamps 13
  return contact 13 : GND-test clamps 13, VCC-test clamps  0 (via slave)
  ... (one line per return contact; only the true rail contacts score;
       contacts 9-16 are measured via the slave and marked as such)
  Lower-rail common node : pin 11  (13 of 13 pins clamp to it)
  Upper-rail common node : pin 4   (13 of 13 pins clamp to it)
  Populated contacts     : 14 (DIP-14 span)
  Empty contacts         : none
[SCAN] Stage 1: power map match
  GND detected on PIN 11
  VCC detected on PIN 4
  Map = "74x73 / 74x77" - exact match, no conflicts.
[SCAN] POC stops here: powered stages are not fitted in this build.
```

(That example is a 74HC73.) On a NO MATCH the full per-contact
clamp-count table is dumped — per the approved console rule, the
full dump appears only then. An empty socket reports
"No chip detected".

## Detection-logic simulation

The analysis logic (thresholds, span rule, map table, pin
translation) is mirrored in `tools/sim_detection.py` and checked
against synthetic diode matrices for a 74HC73, a standard DIP-14
part, a DIP-8 part, a 74HC21 (NC pins — the match must hold), an
empty socket, and a 74HC76:

```
python3 tools/sim_detection.py   # 6/6 cases pass
```

## Files

```
common/bus.h         §5 bus protocol: frames, CRC-8, soft-UART on PC6
common/pinmap_poc.h  channel tables (SLAVE_BUILD selects the half)
common/channels.h    channel mode application + ADC/level reads
master/main.c        scan, analysis, report via SWIO printf (relays the slave)
slave/slave.c        pin executor + button + 500 ms protocol watchdog
tools/sim_detection.py
```
