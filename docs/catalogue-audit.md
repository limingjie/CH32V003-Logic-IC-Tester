# Catalogue audit — all DIP-8/14/16 digital parts in 74HC, 74LS, CD4000

Written 2027-01-01 (overnight library work); completion pass the same
day. Question it answers: *what does the complete catalogue of
testable parts look like, what does it cost in flash, and where does
it live?* As of the completion pass, every part in classes (a)+(b)+(c)
that can be honestly vectored on the Lite-16 power maps is in the
library — see the resolution notes at the end.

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
- Classes: (a) in the library; (b) servable with the bench rig's
  three fitted power gates (DIP-16 standard map VCC 16/GND 8, or
  DIP-14 standard map VCC pin 14 at contact 16 / GND pin 7 at
  contact 7); (c) needs the full nine-gate power routing
  (non-standard power map); (d) not vector-testable with this
  design (analogue, PLL, RC-timing, or impractical vector depth);
  (e) excluded by pin count or package.
- Owner's rule (2027-01-01): every part on a kept power path is
  supported regardless of rarity — the irregular-map parts (73, 76,
  77, 78, 92, 95, 96) are in, common or not. The single exclusion by
  package is DIP-8 (see below).

## (a) In the library — 145 entries, 161 part numbers

74 series (90 entries): 00/132 (twin), 02, 03/38 (twin), 04/14
(twin), 05, 08, 09, 10, 20, 21, 27, 30, 32, 33, 42, 47, 48, 73, 74,
75, 76, 77, 78, 85, 86, 90, 92, 93, 95, 96, 107, 109, 112, 113, 125,
126, 137, 138, 139, 147, 148, 155, 156, 157, 158, 160, 161, 162,
163, 164, 165, 166, 173, 174, 175, 182, 190, 191, 192, 193, 194,
195, 238, 251, 253, 257, 258, 259, 260, 266, 279, 280, 294, 365,
366, 367, 368, 375, 378, 379, 390, 393, 399, 590, 594, 595, 597,
40102, 40103, 4075, plus 4049 and 4050 (shared with the CD series,
below) — 95 numbers.

CD4000 (53 entries): 4001, 4002, 4008, 4011/4093 (twin), 4012,
4013, 4014, 4015, 4017, 4019, 4020, 4021, 4022, 4023, 4024, 4025,
4026, 4027, 4028, 4029, 4030/4070 (twin), 4033, 4040, 4041, 4042,
4043, 4044, 4048, 4060, 4071, 4072, 4073, 4077, 4078, 4081, 4082,
4085, 4086, 4094, 4099/4724 (twin), 4502, 4510, 4511, 4512, 4516,
4518, 4520, 4522, 4526, 4532, 4543, 4555, 4560 — plus 40106, 4069,
4584 (hex-inverter union with 04/14), 4556 (twin with 74HC139),
4063 (folded into the 85 entry), 4076 (folded into the 173 entry),
40182 (folded into the 182 entry) and 40257 (folded into the 257
entry) — 64 numbers, 66 with the shared 4049/4050 below.

Shared (2 entries): 4049 and 4050, each covering its CD and HC
twins (CD4049B + 74HC4049, CD4050B + 74HC4050) on the VCC-pin-1
map — 4 numbers (2 counted per series above).

Also covered by existing vectors under a sibling number (no extra
entry needed, family label approximate): CD4075B (under 4075),
CD40160–40163 (under 160–163), CD40174/40175 (under 174/175).

CD4046B is deliberately fingerprint-only (VCO/PLL not
vector-testable) — counted in (d), not (a).

## (b) Servable with the 3-gate rig, not entered — none

Every part formerly listed here is now in (a), was found not to
exist, or was excluded with a reason (see the resolution notes).

## (c) Needs the full nine-gate power routing — all entered

74HC73, 76, 78, 90, 92, 93, 95, 96; the {VCC 5, GND 12} pair
74HC75 / 74LS96; CD4049B, CD4050B, 74HC4049, 74HC4050 (VCC on
pin 1). Their entries are in the library and their detection maps
are in the master's map table; they become testable on the bench
as the remaining MOSFET channels are fitted. The dual-supply
parts that were filed here (CD4009B, CD4010B, CD40109B) are NOT
entered — see the exclusions.

## (d) Not vector-testable — 17 named

CD4046B (PLL — fingerprint only by design), CD4047B, CD4098B,
CD4538B, 74HC123, 74HC221, 74HC423, 74HC4538 (monostables — RC
timing), CD4541B and 74HC555 (timer/oscillators), CD4066B,
CD4051B, CD4052B, CD4053B, CD4067B, CD4097B (analogue switches and
muxes), CD4527B/CD4089B (rate multipliers), CD4521B (24-stage
divider; first pinned output changes after 2^17 clocks —
impractical vector depth).

## (e) Excluded by pin count or package — 28 named, plus DIP-8

DIP-20: 74HC240, 241, 244, 245, 273, 373, 374, 377, 540, 541, 563,
564, 573, 574, 640, 645, 646, CD40244B, CD40245B. DIP-24 and up:
74HC154, 74HC159, 74HC40105, CD4059B, CD4508B, CD4514B, CD4515B,
CD40181B, CD4067B (also (d)).

DIP-8 is excluded by owner decision (2027-01-01): in these three
families the only DIP-8 logic part is CD40107B (dual 2-input
NAND buffer/driver). Seating a DIP-8 in the 16-contact socket
puts its GND on contact 4 — the one contact that would need both
rails (it is the 74x73/77 VCC) — and shifting the seat only moves
the dual role to another part's rail. Rather than keep a
dual-role contact-4 power path for one part, DIP-8 is out; a
plug-in adapter routing DUT pin 4 → contact 8 and pin 8 →
contact 16 would make a CD40107B testable as a standard-map
part if one is ever wanted.

## Exclusions with reasons (not in the library)

- **CD4009UB / CD4010B** — dual-supply level shifters (TI
  SCHS020C): pin 1 is VCC (output-side supply), pin 16 is VDD
  (input-side supply), pin 8 VSS. Stage 0 sees two VCC-clamping
  nodes with no clear winner (the rails are diode-isolated), and
  powering needs two VCC contacts, which the single-VCC map
  model cannot express. Supporting them needs a dual-VCC map
  type — a design change, not a library entry.
- **CD40109B** — dual-supply level shifter, same reason.
- **CD4553B** — its pins 3/4 are scan-oscillator capacitor pins,
  not logic pins, and its digit outputs are multiplexed by a
  free-running internal scan oscillator: the outputs are not
  statically vectorable or fingerprintable.
- **74HC296** — not a part: no manufacturer makes one (the ST
  programmable-divider family is HC292/HC294/HC7292/HC7294; the
  HC294 is entered).
- **74HC4027** — not a part: no TI/Nexperia/onsemi/ST datasheet
  exists; the audit's 74-column "4027" was an error. CD4027B is
  real and is entered.
- **CD4585B** — a 4-bit magnitude comparator in the 4063/85
  family; believed pin-compatible with the 85 entry and would
  be reported under it, but its cascade-corner behaviour was
  not independently datasheet-verified in this pass, so it is
  not counted in (a).

## Corrections to this audit's earlier filings

- **74HC77** was filed in class (b) as a standard-map part. That
  was wrong: Hitachi HD74HC77, ST M74HC77 and Renesas HD74LS77
  all give DIP-14 with **VCC pin 4, GND pin 11** — the 77 uses
  the 74x73/77 map and belongs in class (c). The firmware map
  table ("74x73 / 74x77") was right; this document was wrong.
- **74HC75** was listed in class (b) without a map note; it is
  not a standard-map part either — VCC pin 5, GND pin 12, the
  map it now shares with the 74x96 in the firmware table.
- **CD4049B/CD4050B** were claimed "VCC 16/GND 8" in the
  original work order; the datasheets (TI SCHS046K, onsemi
  MC14049B/MC14050B) put VDD on pin 1 with pins 13/16 NC. The
  datasheets govern — they are class (c), not (b). (Noted in
  the first version of this audit and confirmed again when the
  74HC4049 datasheet was checked for the fold.)

## LS-only parts (naming caveat)

74LS92, 74LS96, 74LS260 and 74LS399 have no HC version; they are
entered anyway (the family comes from the fingerprint, and a
real LS part names correctly as 74LS). Their composed "74HC-
class" names simply never occur on real hardware.

## Storage — how the full set fits (PK3)

The first version of this audit concluded the full set did NOT
fit: at the old per-image cost (~118 B/entry) the slave would
have needed ≈21.5 KB against its 16,384 B flash. Two of the
suggested closures were measured during the completion pass:

- **One global dictionary across all slave images — measured
  and rejected.** At 89 entries the library has 681 distinct
  (mask, values) pairs in 1,363 per-entry dictionary slots —
  326 pairs are used by exactly one entry — so a global
  dictionary costs ~2.7 KB of table to save ~nothing, and its
  indices overflow the PK1 stream escape (max index 286). The
  stream layer is the wrong layer.
- **A shared pool for the pair tables — adopted (form P).**
  The pairs most shared across entries are stored once in a
  255-pair pool (826 B) and referenced at 1 byte each;
  measured net saving ≈1.2 KB at 116 entries and growing with
  the library. A pair joins the pool only when its measured
  net saving is positive.

What shipped (PK3 slave store, tools/gen_library.py): each
slave-resident entry is one record in one of three forms —
form S (pairs packed onto their masks), form T (a fixed-mask
combinational entry stored as its truth table), form P (pool
references + literals, chosen per entry when smallest) —
indexed by a one-byte-per-entry length table. The slave
expands a record into the master's fetch image on first
request and serves it from RAM; the master index shrank to a
shared tuple table (81 unique (in, out) mask pairs) + 2 B per
entry. Final measured state at 145 entries (clang object
proxy; a real GCC link is the ground truth and has tracked
~250 B under the proxy where both were measured):

| build | proxy total | cap | margin |
|---|---|---|---|
| Master, console (DEBUG) | 16,493 | ~16,500 | ~7 |
| Master, product (OLED) | 15,810 | ~16,200 | ~390 |
| Slave | 16,331 | 16,384 | ~53 |

Slave library data: records 10,920 B + pool 826 B + lengths
145 B; master library data: dictionary 116 B + streams 56 B +
strings 62 B + index 644 B. Both margins are thin — the
console build in particular has room for only a few more
index bytes, so any future entry should expect to pay for
itself with a vector trim elsewhere. The generator asserts
every record expands byte-identically to the reference image
built from the authoring steps, and the host sim expands the
records with an independent mirror and runs the whole model
matrix against them: at completion, sim_stage4 ALL PASS
(145 models, each passed by exactly its own entry) and
sim_detection 12/12.
