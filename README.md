# CH32V003 Logic IC Tester

A standalone tester for 74HC, 74LS and CD4000-series DIP logic ICs, built around two CH32V003F4P6 microcontrollers. It identifies unknown and remarked chips, fingerprints the family, and runs datasheet-derived test vectors — no PC required.

## Design (Lite-16)

- DIP-16 maximum, 5 V only, pin-1-aligned ZIF socket
- 16 channels, each one MCU pin → 330 Ω → socket contact, every contact ADC-readable
- Real power reaches any pin position: MOSFET-only VCC/GND routing (9 MOSFETs) handles the irregular power maps (e.g. 74HC73 with VCC on pin 4, GND on pin 11)
- Two CH32V003F4P6: the main chip runs the tests and the OLED UI, the slave is a pin executor; one half-duplex wire (PC6) links them
- Identification funnel: unpowered diode census → power-map match → family signature → test vectors from an on-chip library
- Every design value is derived from datasheet worst-case figures, with the calculations shown in the plan and Phase 0 verification notes

## Status

Design settled at FIRMWARE-PLAN Rev 8. The full build is paused at the design stage by choice.

A breadboard proof of concept is in progress: **unpowered pin detection only** — the pairwise diode scan that finds the GND pin, the VCC pin, NC pins and the diode fingerprint, reported over SWIO debug printf. No MOSFETs, no OLED in the POC.

Earlier generations (the v1 website-driven design, the PLAN-V3 DIP-24 design, and the KiCad transcription) were removed from this repo on 2026-12-31; the design record lives in the FIRMWARE-PLAN and its review correspondence.

## Layout

- `hardware/` — Lite-16 schematic of record (SVG + its generator), POC wiring diagram, pin map CSV, notes
- `firmware/poc/` — the POC master/slave firmware, its bus/pinmap headers and the detection simulator
- `ch32fun/` — vendored minimized ch32fun, copied verbatim from CH32V003-Segment-LCD
- `docs/` — Phase 0 verification (the electrical proof base)

## POC Quick Start

See `firmware/poc/README.md`: build both firmwares, flash one chip at a time over SWIO, and read the report with `minichlink -T`.
