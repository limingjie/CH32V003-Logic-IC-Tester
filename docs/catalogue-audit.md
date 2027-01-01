# Catalogue audit — all DIP-8/14/16 digital parts in 74HC, 74LS, CD4000

Written 2027-01-01 (overnight library work). Question it answers: *if we
added every possible 74 and CD4000 part, how much flash would the
library need, and where would it have to live?*

## Counting basis

- Universe: digital logic parts offered in PDIP-8/14/16 in the three
  families (74HC, 74LS, CD4000B), swept from the manufacturers' series
  listings (TI 74HC family list, TI/Nexperia/onsemi CD4000B lists).
  74LS shares pinouts and functions with 74HC for every part number
  listed here, and library entries are per-FUNCTION (the family comes
  from the electrical fingerprint), so 74LS adds no entries of its own.
- A part is counted once per distinct function+pinout. Verified twins
  (identical pinout AND truth table, e.g. 74HC00/74HC132) share one
  library entry and one count.
- Classes: (a) in the library now; (b) servable with the bench rig's
  three fitted power gates (DIP-16 standard map VCC 16/GND 8, or
  DIP-14 standard map VCC pin 14 at contact 16 / GND pin 7 at
  contact 7) but not yet entered; (c) needs the full nine-gate power
  routing (non-standard power map); (d) not vector-testable with this
  design (analogue, PLL, RC-timing, or impractical vector depth);
  (e) excluded by pin count or package.
- The (b)–(e) lists name the principal parts from the series lists;
  counts below are of those named lists. Obscure members of the lists
  (e.g. CD40100-series calculator/display specials) sit in (d)/(e)
  and do not change the storage answer materially.

## (a) In the library now — 89 entries, 97 part numbers

74 series (53 entries): 00/132 (twin), 02, 04/14 (twin), 08, 10, 20,
21, 27, 30, 32, 42, 47, 48, 74, 85, 86, 112, 125, 126, 138, 139, 155,
156, 157, 158, 160, 161, 162, 163, 164, 165, 166, 173, 174, 175, 191,
192, 193, 194, 195, 251, 253, 257, 258, 279, 280, 365, 366, 367, 368,
393, 595, 4075 — 55 numbers.

CD4000 (36 entries): 4011/4093 (twin), 4012, 4013, 4014, 4015, 4017,
4020, 4021, 4023, 4025, 4026, 4028, 4029, 4030/4070 (twin), 4033,
4040, 4041, 4042, 4043, 4044, 4060, 4071, 4077, 4081, 4082, 4085,
4086, 4094, 4502, 4510, 4511, 4516, 4518, 4520, 4543, 4555 — plus
40106, 4069, 4584 (hex-inverter union with 04/14) and 4556 (twin
with 74HC139) — 42 numbers.

Also covered by existing vectors under a sibling number (no extra
entry needed, family label approximate): CD4075B (under 4075),
CD40160–40163 (under 160–163), CD40174/40175 (under 174/175).

CD4046B is deliberately fingerprint-only (VCO/PLL not
vector-testable) — counted in (d), not (a).

## (b) Servable tonight, not yet entered — 56 named

74 series (32): 03, 05, 09, 33, 38 (open-drain/collector — need the
74HC156-style EXPECT_Z treatment), 75, 77, 107, 109, 113, 137, 147,
148, 182, 190, 238, 259, 260, 266, 294, 296, 375, 378, 379, 390,
399, 4027, 590, 594, 597, 40102, 40103.

CD4000 (24): 4001, 4002, 4008, 4019, 4022, 4024, 4027, 4048, 4063,
4072, 4073, 4076, 4078, 4099, 4512, 4522, 4526, 4532, 4553, 4560,
4585, 4724, 40182, 40257.

## (c) Needs the full nine-gate power routing — 14 named

Non-standard power pins: 74HC73 (VCC 4/GND 11), 74HC76 (VCC 5/GND
13), 74HC78, 74HC90 (VCC 5/GND 10), 74HC92, 74HC93 (VCC 5/GND 10),
74HC95, 74HC96; supply on pin 1: CD4009B, CD4010B, CD4049B, CD4050B,
74HC4049, 74HC4050. CD40109B (dual-supply level shifter) also lands
here. DIP-8 parts would land here too (GND on contact 4, no gate) —
in these three families the only common DIP-8 digital part is the
74HC555 timer, which is class (d) anyway.

Note: CD4049B/CD4050B were claimed "VCC 16/GND 8" in the original
work order; the datasheets (TI SCHS046K, onsemi MC14049B/MC14050B)
put VDD on pin 1 with pins 13/16 NC. The datasheets govern — they
are class (c), not (b).

## (d) Not vector-testable — 17 named

CD4046B (PLL — partial/fingerprint only by design), CD4047B,
CD4098B, CD4538B, 74HC123, 74HC221, 74HC423, 74HC4538 (monostables —
RC timing), CD4541B and 74HC555 (timer/oscillators), CD4066B,
CD4051B, CD4052B, CD4053B, CD4067B, CD4097B (analogue switches and
muxes), CD4527B/CD4089B (rate multipliers), CD4521B (24-stage
divider; first pinned output changes after 2^17 clocks — impractical
vector depth).

## (e) Excluded by pin count or package — 28 named

DIP-20: 74HC240, 241, 244, 245, 273, 373, 374, 377, 540, 541, 563,
564, 573, 574, 640, 645, 646, CD40244B, CD40245B. DIP-24 and up:
74HC154, 74HC159, 74HC40105, CD4059B, CD4508B, CD4514B, CD4515B,
CD40181B, CD4067B (also (d)).

## Measured storage costs (from the library as built tonight)

PK1 packed encoding, measured on the actual 89-entry build:

| item | bytes |
|---|---|
| Slave image per entry, all classes (n=86) | 117.9 avg (51–231) |
| — combinational entries (n=52) | 128.5 avg |
| — sequential entries (n=34) | 101.8 avg |
| Master index row per entry | 8 |
| Master-resident extra (dict+streams+strings), 3 kept entries | 145 total |

(Combinational entries cost more than sequential ones: the
exhaustive gate vectors are long, while sequential parts ride the
PULSE/COUNT macros. A slave image includes its local dictionary,
strings and stream.)

Fixed firmware cost at the 89-entry state (clang object proxy;
GCC links run ~250 B smaller):

| build | object total | library on master | fixed part |
|---|---|---|---|
| Master, console | 16,378 | 863 | ≈15,515 |
| Master, OLED variant | 13,623 | 863 | ≈12,760 |
| Slave | 12,921 | 10,141 (images) | ≈2,780 |

## The full-set answer

Full set (a)+(b)+(c) ≈ 89 + 56 + 14 = **159 entries**.

- Images: 159 × 117.9 ≈ **18.7 KB** of entry data.
- Master index: 159 × 8 = 1,272 B.
- Master, console build: ≈15,515 + 1,272 + ~145 ≈ **16.9 KB proxy
  (≈16.7 KB GCC) — over the 16,384 B flash** by a few hundred bytes.
- Master, OLED build: ≈12,760 + 1,272 + ~145 ≈ **14.2 KB — fits.**
- Slave: ≈2,780 fixed + 18.7 KB images ≈ **21.5 KB — over the
  16,384 B flash by ~5.2 KB.** This is the binding constraint.

**Conclusion: the complete (a)+(b)+(c) catalogue does not fit the
dual-CH32V003 pair as the design stands.** The master fits in its
OLED variant (and misses by only ~0.3 KB in the console build), but
the slave's image store overflows by ~5 KB. It would fit with any
one of: a denser slave encoding (one global dictionary across all
images instead of per-image dictionaries is worth roughly 30% —
≈13.1 KB of images, which just fits); ~17 entries' worth of images
moved into the OLED master's ~2.2 KB of spare flash; or a
larger-flash second MCU / external SPI flash for the library.
