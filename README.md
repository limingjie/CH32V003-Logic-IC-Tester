# CH32V003 Logic IC Tester

## It started with a chip that lied twice

I bought a batch of DIP logic ICs, and one of them — marked **74LS191** — cost me a lot of effort. It counted wrong in every circuit I put it in. After far too much debugging, the truth came out: the chip behaves as a **74HC193**. Wrong on *both* family and function — the marking claims LS (it is a CMOS HC die) and claims 191 (it is a 193). A mistake on both axes at once.

That raised a question: how do you catch a chip like this *before* it eats an evening? Datasheets can't help — the part is lying about which datasheet it belongs to. But the silicon itself can't lie. A real LS input sources about 0.36 mA and floats near 1.4 V; an HC input draws nothing. And a 191 and a 193 count differently, if you clock them and watch.

So I had the idea to build an IC tester that asks the chip both questions electrically: *what family are you really?* and *what function do you really perform?* With help from **Muse** and **Claude**, the breadboard prototype went from idea to identifying the founding fake in about 48 hours.

## What it does

Insert a chip, press one button. The tester runs an identification funnel:

1. **Unpowered census** — a pairwise diode scan over all 16 socket contacts finds the GND node, the VCC node, and the populated span, before any power is applied.
2. **Power-map match** — the fingerprint is matched against known power maps (standard DIP-14/16 and the irregular ones); power is applied only on a match, GND first.
3. **Pin classification** — a fight probe through 330 Ω per pin decides input vs output; a release test measures the input signature (current-sourcing TTL-type vs leakage-only CMOS) that separates the families.
4. **Functional identification** — candidate entries from the on-chip library are run as datasheet-derived test vectors (loads, clocks, counts, truth tables) until one matches exactly, or none does.

The verdict is honest by construction: family comes from the electrical signature, never from the vectors, so a remarked chip is reported as what it *is* — the founding fake now reads **"74HC-class 193"**, and a chip that matches nothing gets a fingerprint, not a guess.

Results appear on a 0.96″ OLED (SSD1306/SSD1315): the part name, function, power pins, and a drawn pin map of the IC at its real size. A debug console build (SWIO printf) is one `make DEBUG=1` away.

## Coverage

- **143 test entries covering 159 part numbers** across 74HC, 74LS and CD4000 — gates, flip-flops, counters, shift registers, muxes, decoders and display drivers, every pinout audited against its manufacturer's datasheet
- DIP-8, DIP-14 and DIP-16 in the current breadboard build — all six power-routing channels of the final design fitted (3 VCC + 3 GND, every contact single-role), covering the standard maps, the CD4049/4050 VCC-on-pin-1 map, the DIP-8 CD40107B, and the two rotated DIP-14 seats (74x73/77/78, 74x90/92/93)
- Not everything is testable, and the tester says so: the CD4046's PLL has no truth table, so it gets a fingerprint, not a name

## How it is built

- Two **CH32V003F4P6** (16 KB flash, 2 KB RAM each): the master runs the tests and the UI, the slave is a pin executor and the library store; one half-duplex wire (PC6) links them
- 16 channels, each one MCU pin → **330 Ω** → socket contact, every contact ADC-readable — the 330 Ω value is proven from datasheet worst-case numbers, not chosen by feel
- Power reaches the chip through **MOSFET-only VCC/GND routing**, so non-corner power pins are handled
- The test library is bit-packed (a shared dictionary encoding) and lives on the slave; the master keeps only a compact index and fetches each candidate's test program from the slave over the bus, once per candidate, into RAM
- Every design value is derived from datasheet worst-case figures with the calculations shown (see `docs/`)

## Status

Breadboard prototype, validated on hardware: Stages 0–4 all run, and the reference set — including two remarked counters, a relabelled TTL-type 74LS174, and a genuine 74HC32 that briefly exposed a bug in our own library — is identified correctly. The full standalone build (PCB, enclosure) is the next phase.

*Prototype photos: to be added.*

## Repository layout

- `hardware/` — the Lite-16 schematic of record (hand-drawn SVG + generator), bench wiring diagram, pin map
- `firmware/` — master/slave firmware, the library generator and host simulators (see its README for build and flash instructions)
- `ch32fun/` — the vendored minimized ch32fun, copied verbatim from CH32V003-Segment-LCD
- `docs/` — Phase 0 electrical verification, and the full catalogue audit (every DIP ≤16 part in the three families, classified, with the storage math for the complete set)

## Credits

Designed and built by Mingjie, with Muse (Meta) and Claude (Anthropic) as engineering collaborators — architecture reviews, datasheet audits, and more than one caught mistake in both directions.
