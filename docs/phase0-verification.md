# Phase 0 — Datasheet Verification Pack

Project: Digital Logic IC Tester (PLAN-V3, dual CH32V003). Written 2026-12-31.
Every value below is a **guaranteed** datasheet figure (min/max over the stated temperature range) unless it is explicitly flagged **TYP-ONLY** or **DERIVED**. Requirements are from PLAN-V3 §2–§4 and PLAN-V2 §2.

> **STATUS — SUPERSEDED DESIGN, KEPT AS THE DATASHEET RECORD.**
> The design this pack verifies — PLAN-V3, with a 74LVC1T45
> buffer per pin, an LM339 comparator bank, a TPS2553
> current-limited rail, a 74HC595 configuration chain and
> PD7-as-GPIO — **was never built**. Before construction the
> design was simplified to **Lite-16**, the tester as it
> actually exists: each channel is one MCU GPIO behind a
> 330 Ω resistor (no buffers, no comparators — the MCU's own
> ADC reads every contact), power is routed by six MOSFET
> gates, and plain TTL is out of scope. Nothing below should
> be read as a description of the built tester; the current
> design lives in `hardware/SCHEMATIC-V4-NOTES.md` and
> `firmware/README.md`.
>
> Three parts of this pack remain load-bearing for Lite-16
> and are still cited by it:
> - **§8 (CJ2301 / CJ2302 power switches)** — those are the
>   fitted gate MOSFETs of the 6-gate design.
> - **§10 (the series-resistor channel)** — its verdict is
>   "FAIL" only against the V3 requirement set, which
>   included plain-TTL drive; narrowed to LS/CMOS loads —
>   exactly the Lite-16 scope — the same arithmetic is what
>   proves the as-built 330 Ω channel.
> - **§5's correction of the CH32V003 VIH figure** (2.06 V at
>   5 V, not ≈3.5 V) — a fact about the MCU, independent of
>   the design around it.
>
> Everything else — the 1T45 verdicts, the comparator bank,
> the TPS2553 rail, the 595/R-2R chain, the 125/126 buffered
> channel — is the historical record of the V3 evaluation,
> preserved because the datasheet work in it is sound and
> may be wanted again.

## Verdict summary

| # | Item | Verdict |
|---|---|---|
| 1 | 74LVC1T45 per-pin buffer | **MARGINAL** — drive and input load PASS with ≥10× margin; the part is *not* self-limiting in a pin fight (no short-circuit current is specified; a fight can exceed the ±50 mA abs max). Protection is procedural (OE discipline, pre-power scan, rail trip) + sacrificial socketed buffers, exactly as PLAN-V3 §2 already assumes. |
| 2 | AO3400 / AO3401 power switches | **PASS** — worst-case drop at 120 mA is 4.0 mV / 7.2 mV against a 50 mV budget. CJ2302 also verified as an N-channel alternative (7.2 mV). |
| 3 | LM339 comparator bank | **PASS with a required design note** — bias is 0.11% of the CD4000 budget; response (typ-only) fits the settle budget. But the bank must be powered from ≥7 V (use 9–12 V) for its input common-mode range to *guarantee* coverage of 5 V references — see §3. |
| 4 | TPS2553 current-limited rail | **PASS** — RILIM = 226 kΩ gives a 120 mA nominal limit with a 102–141 mA guaranteed band. (PLAN-V2's "85 mΩ" is the *typical* RDS(on); the guaranteed max is 95 mΩ @25 °C / 135 mΩ over temperature — conclusion unchanged.) |
| 5 | CH32V003 timers / GPIO levels / PD7 / USART | **PASS** — exact 16,384-pulse bursts are a hardware one-pulse-mode job (not the 8-bit repetition counter); PD7-as-GPIO is a documented option byte, with documented costs. **Correction:** the V003's VIH at 5 V is 2.06 V, not ≈3.5 V — PLAN-V3 §2's premise is wrong for this MCU; the comparator path is still required, for restated reasons (§5b). |
| 6 | 74HC595 config chain + R-2R ladder | **PASS** — ladder load is 4.2% of the guaranteed drive point. Worst-case ladder absolute error ≈ ±27 mV (derived), inside the ≥100 mV discrimination spacing the design relies on. |
| 7 | 74HC125 / 74HC126 quad buffers (owner-stocked candidate) | **PASS** — the full drive requirement is met by guaranteed numbers on both rails (5 V via TI's 4.5 V rows; 3.3 V via onsemi's 3.0 V rows), with 3.75× / 2.25× sink headroom instead of the 1T45's 20× / 15×. Not self-limiting in a fight, same as the 1T45 (§7). |
| 8 | CJ2301 / CJ2302 power switches (owner-stocked candidate) | **PASS** — worst-case drop at 120 mA is 17.0 mV of the 50 mV budget (CJ2301 at low gate drive). |
| 9 | Owner-stocked channel (125/126 + CJ2301/2302) | **Viable on guaranteed numbers** — every PLAN-V3 requirement still passes. What is given up vs the 1T45 + AO3400/3401 version is margin and rail independence, not correctness (§9). |
| 10 | Series-resistor channel (owner's proposal: MCU GPIO + R, no buffer) | **FAIL on guaranteed numbers** — the fight constraint (R ≥ 250 Ω) and the plain-TTL drive constraint (R ≤ 250 Ω) meet at exactly 250 Ω with zero margin on both sides. 220 Ω fails the fight; 270/330 Ω fail the drive check on the guaranteed VOL figure and pass only on a derived interpolation. Provable for LS/CMOS loads only (§10). |

---

## 1. 74LVC1T45 per-pin buffer (TI + Nexperia)

**Requirement (PLAN-V2 §2.1, PLAN-V3 §2):** sink ≥1.6 mA at VOL ≤0.4 V and source ≥0.4 mA at VOH ≥2.4 V (one standard-7400 input), on the 3.3 V and 5 V DUT rails. Also: short-circuit behaviour, and the load presented to the MCU pin.

**Datasheet values.**
- TI SN74LVC1T45, SCES515N (rev. June 2024), §5.5 Electrical Characteristics (TA = −40…+85 °C). Both vendors state guarantees at the 3.0 V and 4.5 V test rails; those rows are used as the conservative guarantees for the 3.3 V and 5 V design rails (a higher rail only improves drive).
  - VOL ≤ **0.55 V max** at IOL = 24 mA, VCCO = 3.0 V; ≤ **0.55 V max** at IOL = 32 mA, VCCO = 4.5 V; ≤ 0.10 V max at 100 µA.
  - VOH ≥ **2.4 V min** at IOH = −24 mA, VCCO = 3.0 V; ≥ **3.8 V min** at IOH = −32 mA, VCCO = 4.5 V; ≥ VCCO − 0.1 V at −100 µA.
- Nexperia 74LVC1T45-Q100 product data sheet, Table 8 (Static characteristics): VOH min 2.4 V @ −24 mA / 3.0 V and 3.8 V @ −32 mA / 4.5 V; VOL max 0.55 V @ 24 mA / 3.0 V and 0.55 V @ 32 mA / 4.5 V — **identical guaranteed rows to TI**. (Nexperia's limiting-values table was not extracted; TI's absolute-maximum table is used for §1c.)

**Arithmetic.**
- (a) Sink: no 1.6 mA row exists, so the check uses the worst-case chord resistance from the guaranteed 3.0 V row: R ≤ 0.55 V / 24 mA = 22.9 Ω → VOL at 1.6 mA ≤ 22.9 Ω × 1.6 mA = **36.7 mV ≤ 400 mV** (10.9× margin). From the 4.5 V row: 0.55/32 mA = 17.2 Ω → ≤ 27.5 mV. **DERIVED** bound (CMOS outputs are resistive in this region; flagged because it is an interpolation, not a datasheet row).
- (b) Source: VOH ≥ 2.4 V is guaranteed at −24 mA, which is **60×** the required 0.4 mA. PASS outright.
- (c) Short circuit / pin fight: TI §5.1 Absolute Maximum Ratings give IO = **±50 mA continuous**, input/output clamp currents ±50 mA. **No short-circuit output current (IOS) is specified anywhere in SCES515N** — the part has no specified current limiting. Worst-case output resistances from the guaranteed rows at 4.5 V: source (4.5 − 3.8)/32 mA = 21.9 Ω, sink 0.55/32 mA = 17.2 Ω. Two such stages fighting across a 5 V rail pass ≈ 5 V / (21.9 + 17.2) Ω ≈ **128 mA ≈ 2.6× the abs-max rating** — a sustained fight is *not* datasheet-survivable. Mitigations already in the design: the TPS2553 caps total rail current at 102–141 mA (§4) and responds to a dead short in ~2 µs (**TYP-ONLY**, SLVS841G §6.5); buffer OE comes from the config chain, so a fight requires a fault, not a normal test step; the pre-power scan runs with all buffers disabled; and PLAN-V3 §2 already designates the buffer as the socketed, sacrificial part.
- (d) MCU-side load: DIR input current II max **±2 µA** over −40…+85 °C (TI §5.5; Nexperia Q100 Table 8: ±2 µA @ −40…+85 °C, ±10 µA for the +125 °C grade); data-port leakage (Ioff / IOZ) max ±2 µA over temperature. Input capacitance Ci = 2.5 pF, Cio = 6 pF — **TYP-ONLY**. DC load ≤ 2 µA against the CH32V003's ±8 mA GPIO capability (DS Table 3-17) is negligible.

**Verdict: MARGINAL** — drive PASS (≥10× margin, both vendors), input load PASS, short-circuit self-limiting **FAIL** (none specified; fight current can reach ≈2.6× abs max). Acceptable only with the plan's procedural protections, which are therefore hard requirements, not options.

## 2. AO3400 / AO3401 power-switch MOSFETs

**Requirement (PLAN-V3 §4):** RDS(on) ≤ 0.42 Ω at 120 mA for ≤50 mV drop (0.050 V / 0.120 A = 0.417 Ω), at VGS = 4.5 V gate drive.

**Datasheet values.**
- AO3400 (Alpha & Omega, datasheet Rev 8, Dec 2011), Electrical Characteristics: RDS(on) **max 33 mΩ** at VGS = 4.5 V, ID = 5 A; max 52 mΩ at VGS = 2.5 V, ID = 4 A; at VGS = 10 V: max 28 mΩ @ TJ = 25 °C, max 39 mΩ @ TJ = 125 °C. (The 4.5 V / 2.5 V rows are specified at TJ = 25 °C.)
- AO3401 (Alpha & Omega, Rev 6.1, Feb 2024): RDS(on) **max 60 mΩ** at VGS = −4.5 V, ID = −3.7 A; max 85 mΩ at VGS = −2.5 V; at VGS = −10 V: max 50 mΩ @ 25 °C, max 75 mΩ @ TJ = 125 °C.

**Arithmetic.**
- AO3400 (GND switch): drop at 120 mA = 0.120 A × 0.033 Ω = **3.96 mV ≤ 50 mV** (12.6× margin). Hot estimate (**DERIVED** — no 125 °C row exists at 4.5 V; scaled by the part's own 10 V-row temperature factor 39/28 = 1.39): ≈46 mΩ → 5.5 mV. Even with only 3.3 V gate drive, the 2.5 V row bounds it: ≤52 mΩ → ≤6.2 mV.
- AO3401 (VCC switch): 0.120 × 0.060 = **7.2 mV ≤ 50 mV** (6.9× margin). Hot estimate (**DERIVED**, factor 75/50 = 1.5): ≈90 mΩ → 10.8 mV. On the 3.3 V rail (VGS = −3.3 V), the −2.5 V row bounds it: ≤85 mΩ → ≤10.2 mV.
- Alternatives from the owner's stock (CJ2302 N-channel, CJ2301 P-channel) are fully checked in §8 — both PASS.

**Verdict: PASS** (both), with the hot-RDS(on) figures flagged as derived estimates. The 2N7002 class (~5 Ω) remains disqualified by the same arithmetic, as PLAN-V3 states.

## 3. LM339 comparator bank

**Requirement (PLAN-V3 §2, §4):** input bias negligible against a CD4000 output's 0.36 mA guaranteed drive; offset small against the ~20 mV reference step; response fast enough that a read taken after a ≥4.8 µs post-burst settle is unaffected; output saturation compatible with the 74HC165 capture chain.

**Datasheet values** — TI LM339, SLCS006Z (rev. May 2025), §6.10 (LMx39/LMx39A, VCC = 5 V) and §6.14 (switching), plain LM339 grade:
- Input offset voltage VIO: max **5 mV** @ 25 °C, max **9 mV** full range (0…70 °C).
- Input bias current IIB: max **−250 nA** @ 25 °C, max **−400 nA** full range.
- Output saturation VOL: max **400 mV** @ 25 °C, max **700 mV** full range, at IOL = 4 mA (IOL ≥ 6 mA guaranteed at VOL = 1.5 V).
- Supply: single supply **2 V to 36 V** (recommended operating conditions); §6.10 figures at VCC = 5 V.
- Response time (§6.14): **1.3 µs** for a 100 mV step with 5 mV overdrive; 0.3 µs for a TTL-level step — **TYP-ONLY. The datasheet gives no min/max for response time in any grade** (the LM339B table in §6.13 likewise lists 1000 ns as typ).

**Arithmetic.**
- Bias vs CD4000 budget: 400 nA / 360 µA = **0.11%** — negligible, as PLAN-V3 §4 asserts. Worst-case side effect: bias flowing in the 47 kΩ weak pull on a Hi-Z pin shifts it by 400 nA × 47 kΩ = **18.8 mV**, ≈0.94 of one 19.5 mV sweep step (typ bias 25 nA → 1.2 mV). Bounded and acceptable; noted because it is the same order as one step.
- Offset: 9 mV max < 19.5 mV step, and 11× below the ≥100 mV spacing between limits the sweep must discriminate (PLAN-V3 §1).
- Speed: typ 1.3 µs is 27% of the 4.8 µs settle budget (PLAN-V2 §2.6); even 3× typ (3.9 µs) still lands inside it, and the firmware reads after settle + comparator delay. Sufficient on typical evidence — but this is the one number in the pack that no datasheet guarantees.
- Saturation into the 74HC165: VOL max 700 mV (full range) vs 74HC VIL max 1.35 V at 4.5 V (SN74HC595-family table, §6 below) → 650 mV margin. With a 10 kΩ pull-up to 5 V the comparator sinks ≈ (5 − 0.7)/10 kΩ ≈ 0.43 mA, well under the 4 mA test condition.
- **Design note (required):** the guaranteed input common-mode range tops out at VCC − 1.5 V @ 25 °C and **VCC − 2 V over temperature** (§6.10, VICR). On a 5 V supply that is 3.0 V guaranteed. A datasheet footnote permits one input to exceed the range while the other stays inside it, so *reading* a 5 V pin against a reference ≤3.0 V is documented behaviour — but any sweep whose *reference* must exceed 3.0 V (HC-at-5 V VIH = 3.15 V, CD4000-at-5 V VIH = 3.5 V, VOH sweeps up to 5 V) leaves the guaranteed range. Fix: power the LM339 bank from **9–12 V** (inside its 2–36 V range; VICR then reaches 7–10 V, covering everything with margin). The open-collector outputs are unaffected — they pull up to the 5 V logic rail regardless of the comparator's own supply. Inputs tolerate 30 V without damage per the same footnote, so no protection issue arises.

**Verdict: PASS** — bias and offset by guaranteed figures; response time PASS on typ-only evidence (flagged); comparator supply voltage is a new, mandatory design input (≥7 V, recommend 9–12 V).

## 4. TPS2553 current-limited rail

**Requirement (PLAN-V3 §4):** default current limit 120 mA nominal (the XGecu benchmark); small series drop; limit tolerance band stated from the datasheet, not assumed.

**Datasheet values** — TI TPS2553, SLVS841G (rev. Oct 2026):
- §8.5.1, current-limit threshold equations (RILIM in kΩ, IOS in mA, valid 15 kΩ ≤ RILIM ≤ 232 kΩ):
  - IOSmax = 22980 / RILIM^0.94
  - IOSnom = 23950 / RILIM^0.977
  - IOSmin = 25230 / RILIM^1.016
  - (The equations exclude external-resistor tolerance; TI directs the designer to add it.)
- §6.5: RDS(on), DBV (SOT-23-6) package: **85 mΩ typ / 95 mΩ max** at TJ = 25 °C; **135 mΩ max** over −40…+125 °C. (DRV package: 115 mΩ max @ 25 °C, 150 mΩ max over temperature.)

**Arithmetic.**
- Solve IOSnom = 120 mA: RILIM = (23950 / 120)^(1/0.977) = 199.58^1.02354 ≈ **226 kΩ** → use 226 kΩ, 1% (inside the recommended 15–232 kΩ range).
- Guaranteed band at 226 kΩ: IOSmin = 25230 / 226^1.016 ≈ **102 mA**; IOSmax = 22980 / 226^0.94 ≈ **141 mA**. A 1% resistor adds ≈1% (exponent ≈1): ≈101–142 mA worst case. So the rail is guaranteed to trip between ~0.10 A and ~0.14 A — it will not nuisance-trip on any in-scope chip's legitimate ICC, and it caps fault energy at ≈0.71 W from a 5 V rail.
- Cross-check of the equations against the §6.5 table row RILIM = 210 kΩ (110 / 130 / 150 mA): the equations give 110 / 129 / 151 mA — agreement within rounding, so the formula path is sound.
- Drop: at 120 mA, 0.120 × 0.095 = **11.4 mV** (25 °C max) and 0.120 × 0.135 = **16.2 mV** (over-temperature max); at the 141 mA max trip point, 19.0 mV. All far inside any rail budget.
- **Correction to PLAN-V2 §2.4:** "TPS2553 = 85 mΩ" quotes the *typical*. The guaranteed figures are 95 mΩ max @ 25 °C / 135 mΩ max over temperature (DBV). The plan's conclusion (use a load switch, not a mux) is unchanged — the drop is still in the tens of mV.

**Verdict: PASS** — RILIM = **226 kΩ (1%)** for a 120 mA nominal limit, guaranteed trip band ≈102–141 mA (≈101–142 mA including resistor tolerance).

## 5. CH32V003 (WCH Datasheet V1.8; Reference Manual V1.9)

### 5a. Timer burst of exactly 16,384 pulses

**Facts.** TIM1 and TIM2 are 16-bit timers: CNT, ATRLR (auto-reload) and PSC are 16-bit registers (RM §10 register map: R16_TIM1_CNT / R16_TIM1_ATRLR / R16_TIM1_PSC, likewise TIM2; DS §1.4.6–1.4.7). TIM1 has a repetition counter register RPTCR, but it is **8-bit** (RM §10.4.13, RPTCR[7:0]) — maximum 255, so it can meter at most 256 repetitions and is **not** the burst mechanism (a design that relied on it would cap at 256 pulses). Both timers have a one-pulse mode: OPM bit, TIMx_CTLR1 bit 3 — "Setting the OPM bit stops the core counter when the next update event UEV is generated" (RM §10.4.1).

**Arithmetic / mechanism.** PWM output with ATRLR = 16,383 and OPM = 1: the counter runs 0…16,383 — exactly 16,384 periods, hence exactly 16,384 output pulses — then stops in hardware. 16,384 ≤ 65,536 ✓ (25% of the 16-bit range; the largest burst this mechanism can produce is 65,536 pulses). Timer clock is HCLK, max 48 MHz (DS); a PWM period needs ≥2 counter clocks, so the maximum square-wave rate is 24 MHz — far beyond any in-scope DUT (the burst is a counting problem, PLAN-V2 §2.6: at 1 MHz, 16,384 pulses take 16.384 ms).

**Verdict: PASS** — with the mechanism corrected: one-pulse mode + 16-bit ATRLR does the counting; RPTCR (8-bit) must stay at 0 / unused for this.

### 5b. GPIO VIH/VIL at VDD = 5 V — and a correction to PLAN-V3

**Facts.** DS V1.8, Table 3-16 (General-purpose I/O static characteristics), for both standard and FT pins:
- VIH min = 0.22 × (VDD − 2.7) + 1.55 V
- VIL max = 0.19 × (VDD − 2.7) + 0.65 V
- Schmitt hysteresis 150 mV (typ column).

**Arithmetic.** At VDD = 5.0 V: VIH ≥ 0.22 × 2.3 + 1.55 = **2.06 V**; VIL ≤ 0.19 × 2.3 + 0.65 = **1.09 V**.

**Consequence — PLAN-V3 §2's premise is wrong for this MCU.** The plan justifies the comparator path with "MCU CMOS inputs at 5 V (VIH ≈ 3.5 V)". The CH32V003 does not have 0.7·VDD thresholds; by its datasheet formula its inputs *would* read a 74LS output correctly on paper (LS VOH min 2.7 V > 2.06 V; LS VOL max 0.5 V < 1.09 V). The comparator read path is still required, but for these documented reasons:
1. The MCU threshold is a single, loosely bounded point: VIH is specified as a minimum only, so an individual pin's actual switching level is unknown across a >1 V span — a DUT output can never be *certified* against its family's VIL/VIH limits with it (the tester would pass parts its own datasheet condemns, and vice versa).
2. A digital input cannot *measure*: the VOL/VOH values and the pre-power diode-drop scan (PLAN-V3 §6) are voltage measurements, impossible without the comparator sweep.
3. Family thresholds above the MCU's own (CD4000-at-5 V VIH = 3.5 V, HC-at-5 V VIH = 3.15 V) cannot be applied by a fixed 2.06 V threshold at all.

**Verdict: PASS** (values obtained and documented) — architecture unchanged, rationale corrected.

### 5c. PD7 (NRST) as GPIO

**Facts.** RM V1.9, Table 16-4 (User option byte information structure): the USER option byte bits [4:3] are **RST_MODE**, mirrored in FLASH_OBR as USER[6:5]:
- 00 / 01 / 10: PD7 alternate functions (TIM2_CH4, OPA, USART_CK — DS pin table) enabled; the pin still acts as reset during power-on, with pin states ignored for **128 µs / 1 ms / 12 ms** respectively, and the power-on reset must last at least that long.
- 11: multiplexing disabled — **PD7 is a plain I/O pin** (no external reset function).

**Costs / risks (documented).** It is an option byte: programming needs the FLASH option-byte unlock/erase sequence (RM Ch. 16) and takes effect on reset. With RST_MODE = 11 there is no hardware reset pin — power-on reset, watchdog, software reset and the SDI debug interface remain (SWIO is on PD1, unaffected, so WCH-Link programming/recovery still works; the chip is not bricked by the change). With 00/01/10, anything that holds PD7 low past the power-on window resets the chip — a channel buffer wired to PD7 must be guaranteed not to do that at power-up. PLAN-V3 §3 already states the design must not depend on PD7; this verification confirms it is available as the bonus 24th data channel if Phase 1 wants it.

**Verdict: PASS** — feasible and documented; bonus-only, exactly as the plan assumed.

### 5d. USART maximum baud

**Facts.** RM (USART chapter): baud = HCLK / (16 × USARTDIV), with a fractional divider (USART_BRR DIV_M/DIV_F). The RM's own worked example: at HCLK = 48 MHz, 921600 baud → USARTDIV = 3.25 → actual 923,076 bps, an error of 0.16%.

**Arithmetic.** Maximum: USARTDIV = 1 at HCLK = 48 MHz → **3.0 Mbps**. At 921600 baud both V003s use the identical divider, so the inter-chip link has zero relative baud error; the PC link's 0.16% is well inside UART tolerance.

**Verdict: PASS** — 921600 baud (the v1 protocol rate) is sound on both links; up to 3 Mbps is available.

## 6. 74HC595 config chain and R-2R reference ladder

**Requirement (PLAN-V3 §4):** the ladder (10 kΩ / 20 kΩ) loads each 595 output by ≤0.25 mA; confirm the 595's guaranteed levels at 6 mA (VCC = 4.5 V) cover this, and that driving MOSFET gates is within capability.

**Datasheet values** — TI SN74HC595, SCLS041J (rev. Oct 2021), §6.5, VCC = 4.5 V, QA–QH outputs:
- VOH min **3.98 V** @ 25 °C, **3.84 V** over temperature (SN74) at IOH = −6 mA.
- VOL max **0.26 V** @ 25 °C, **0.33 V** over temperature at IOL = 6 mA.
(The design runs the chain at 5 V, where drive is equal or better; the 4.5 V row is the conservative guarantee.)

**Arithmetic.**
- Ladder load: worst-case bit current = 5 V / 20 kΩ = **0.25 mA** = 4.2% of the 6 mA guaranteed point. ✓
- Ladder accuracy (**DERIVED** from the chord slopes of the guaranteed rows): worst-case output resistance, source (4.5 − 3.84)/6 mA = 110 Ω; sink 0.33/6 mA = 55 Ω. The MSB ladder leg is 10 kΩ, so its bit weight errs by ≈110/10,000 = 1.1% of half-scale = **≈27 mV** at 5 V full scale (typ, from the 25 °C rows: (4.5 − 4.3)/6 mA ≈ 33 Ω → ≈8 mV). The ladder's steps are nominally 19.5 mV, so its *absolute* accuracy is ≈±27 mV worst case, not a clean 20 mV — but PLAN-V3 §1 only requires resolving limits that are ≥100 mV apart, which holds with ≥3.7× margin. If finer absolute accuracy is ever needed, the fix is a one-time firmware calibration of the ladder against the sweep itself, or a buffer on the MSB — not a different shift register.
- MOSFET gates: DC gate current is leakage-class (AO3400 IGSS max 100 nA, AOS datasheet); gate charge (AO3401 Qg = 7 nC at 4.5 V) is delivered only when the config chain changes state between test steps — at mA-class currents that is a ~µs event, irrelevant at static-test rates. ✓

**Verdict: PASS** — the 595 is provably sufficient for both jobs PLAN-V3 assigns it (config outputs and the ladder), with the ladder's ±27 mV worst-case absolute error quantified and accepted against the ≥100 mV discrimination requirement.

---

## Flags, corrections and unverified items

**Numbers available only as typical (no guaranteed min/max exists in the datasheet):**
- LM339 response time: 1.3 µs (100 mV step, 5 mV overdrive) — TI SLCS006Z §6.14, typ only, all grades.
- TPS2553 short-circuit response time tIOS = 2 µs — SLVS841G §6.5, typ only.
- 74LVC1T45 input capacitances Ci = 2.5 pF, Cio = 6 pF — SCES515N §5.5, typ only (immaterial to the design).

**Derived estimates (arithmetic shown in place; not datasheet rows):**
- 74LVC1T45 VOL at 1.6 mA (≤36.7 mV) — chord-resistance bound from the 24 mA guaranteed row; no 1.6 mA row exists.
- AO3400 / AO3401 RDS(on) at TJ = 125 °C for 4.5 V gate drive — scaled by each part's own 10 V-row temperature factor (the datasheets give the 4.5 V rows at 25 °C only). Conclusions hold even on the raw 25 °C maxima.
- 74HC595 ladder error (±27 mV worst case) — from the chord slopes of the over-temperature VOH/VOL rows.
- 74LVC1T45 pin-fight current (≈128 mA) — from worst-case output resistances implied by the guaranteed VOH/VOL rows.

**Corrections to the plans:**
1. PLAN-V2 §2.4: "TPS2553 = 85 mΩ" is the typical RDS(on). Guaranteed: 95 mΩ max @ 25 °C, 135 mΩ max over temperature (DBV package). Conclusion unchanged.
2. PLAN-V3 §2: "MCU CMOS inputs at 5 V (VIH ≈ 3.5 V)" does not hold for the CH32V003 — DS V1.8 Table 3-16 gives VIH ≥ 2.06 V / VIL ≤ 1.09 V at VDD = 5 V. The comparator path stays, for the restated reasons in §5b.
3. PLAN-V3 §6: the 16,384-pulse burst mechanism is one-pulse mode + the 16-bit auto-reload register. The TIM1 repetition counter is 8-bit (max 256) and must not be designed around.

**New design input:** the LM339 bank needs a ≥7 V supply (recommend 9–12 V) for guaranteed common-mode coverage of 5 V references (§3).

**Not verified:** Nexperia's limiting-values (absolute maximum) table for the 74LVC1T45 — its *static characteristics* were verified identical to TI's via the Nexperia 74LVC1T45-Q100 data sheet (Table 8); the pin-fight analysis uses TI's absolute-maximum ratings. TI's 74HC125/126 tables contain no mA-level row at 3.0/3.3 V; the 3.3 V-rail check in §7 rests on onsemi's datasheet for the same industry-standard part (see §7) — flagged there.

**Sources.** TI SN74LVC1T45 SCES515N (rev. Jun 2024); Nexperia 74LVC1T45-Q100 data sheet, Table 8; Alpha & Omega AO3400 Rev 8 (Dec 2011) and AO3401 Rev 6.1 (Feb 2024); Jiangsu Changjing CJ2301 and CJ2302 data sheets; TI LM339 SLCS006Z (rev. May 2025); TI TPS2552/2553 SLVS841G (rev. Oct 2026); WCH CH32V003 Datasheet V1.8 and Reference Manual V1.9 (official WCH PDFs); TI SN74HC595 SCLS041J (rev. Oct 2021); TI SN74HC125 SCLS104F (rev. Apr 2021) and SN74HC126 SCLS103F (rev. Apr 2021); onsemi MC74HC125A data sheet (74HC125/D, Rev 0, 2007). All values were read from the datasheet documents themselves on 2026-12-31.

---

## Addendum — owner-stocked parts (§7–§9) and the series-resistor proposal (§10)

Added 2026-12-31 after the parts-availability change (the owner does not stock the 74LVC1T45) and the owner's series-resistor design question.

## 7. 74HC125 / 74HC126 quad tri-state buffers

**Requirement:** identical to §1 — sink ≥1.6 mA at VOL ≤0.4 V; source ≥0.4 mA at VOH ≥2.4 V — on the 5 V and 3.3 V rails. Plus: per-channel OE availability/polarity, and package current limits.

**Datasheet values.**
- TI SN74HC125 (SCLS104F, rev. Apr 2021) §6.5 and SN74HC126 (SCLS103F, rev. Apr 2021): the two parts share one electrical table (SN74 grade, over −40…+85 °C):
  - VCC = 4.5 V: VOH ≥ **3.84 V min** at IOH = −6 mA; VOL ≤ **0.33 V max** at IOL = 6 mA (25 °C: 3.98 V / 0.26 V).
  - VCC = 6.0 V: VOH ≥ 5.34 V at −7.8 mA; VOL ≤ 0.33 V at 7.8 mA.
  - VCC = 2.0 V: µA rows only (VOH ≥ 1.9 V, VOL ≤ 0.1 V at ±20 µA) — **no mA-level guarantee at 2.0 V, and TI's table has no 3.0/3.3 V row at all.**
  - Absolute maximum (§6.1, both parts): IO **±35 mA** per output; continuous current through VCC or GND **±70 mA** per package; input/output clamp currents ±20 mA.
  - II max ±1 µA over temperature; IOZ (Hi-Z leakage) max **±5 µA** over temperature; Ci max 10 pF (a guaranteed max).
- onsemi MC74HC125A (data sheet 74HC125/D, Rev 0, 2007), DC Electrical Characteristics — supplies the **3.0 V mA rows TI omits**: VOH ≥ **2.34 V min** at IOH = −3.6 mA (85 °C column; 2.48 V @ 25 °C); VOL ≤ **0.33 V max** at IOL = 3.6 mA (85 °C; 0.40 V in the 125 °C column, outside the SN74's −40…+85 °C range); VIH min 2.1 V / VIL max 0.9 V at 3.0 V. (onsemi's package limit is ±75 mA; TI's ±70 mA is used as the conservative figure.)

**Arithmetic** (the 4.5 V rows are the conservative guarantee for the 5 V rail; the 3.0 V rows likewise for the 3.3 V rail — drive only improves with supply):
- 5 V rail, sink: guaranteed 6 mA at VOL ≤0.33 V → current headroom 6/1.6 = **3.75×**. Chord resistance 0.33/6 mA = 55 Ω → VOL at 1.6 mA ≤ **88 mV** (**DERIVED**), 4.5× inside the 0.4 V limit.
- 5 V rail, source: 6 mA guaranteed at VOH ≥3.84 V vs 0.4 mA required → **15×** headroom.
- 3.3 V rail, sink: VOL ≤0.33 V max at 3.6 mA already satisfies ≤0.4 V **at 2.25× the required current** — passes outright, no interpolation needed. Chord 0.33/3.6 mA = 91.7 Ω → ≤147 mV at 1.6 mA (DERIVED).
- 3.3 V rail, source: VOH ≥2.34 V at −3.6 mA is 9× the required current; at the required 0.4 mA the chord bound (3.0 − 2.34)/3.6 mA = 183 Ω gives a drop ≤73 mV → VOH ≥2.93 V ≥ 2.4 V (DERIVED).
- Package total: all 4 channels sinking worst-case TTL loads = 4 × 1.6 mA = **6.4 mA through the GND pin = 9.1% of the ±70 mA package limit**; sourcing 4 × 0.4 mA = 1.6 mA. Even all four channels at their full 6 mA guaranteed point total 24 mA (34%). The package limit is not a constraint in legitimate operation.
- Pin fight: chord resistances at 4.5 V are source 110 Ω, sink 55 Ω, so an HC-vs-HC fight across 5 V runs ≈ 5/(110 + 55) ≈ **30 mA** — just inside the ±35 mA per-pin abs max (1.16× margin), but three simultaneous fights in one package (3 × 30 mA = 90 mA) break the ±70 mA package limit, and a fight against a lower-impedance DUT output stage can exceed 35 mA. Same class as §1: **not self-limiting by design**; the procedural protections (OE discipline, pre-power scan, rail trip) remain mandatory.
- OE: every channel has its own enable. **74HC125: OE active LOW** (TI pin descriptions: "Output Enable, Active Low"; OE high → Hi-Z). **74HC126: OE active HIGH** (TI SCLS103F Table 8-1: OE = L → Z; OE = H → Y follows A). The 126 matches the 595 chain's active-high convention directly; the 125 needs its OE bits inverted in the chain data — free, since chain content is software-defined.
- No level translation, no Ioff: the buffer's VCC must be the DUT rail, and its inputs clamp to that rail (not 5 V-tolerant at a 3.3 V supply). The MCU must therefore run from the same selected rail — the CH32V003 is a 2.7–5.5 V part (DS V1.8), so this works at both rails. Input-threshold check: buffer VIH min 3.15 V (4.5 V row) vs MCU VOH min = VDD − 0.4 = 4.6 V at 5 V (DS Table 3-17) ✓; at 3.3 V, buffer VIH 2.1 V (3.0 V row) vs MCU VOH min 2.9 V ✓. But an unpowered HC125 back-feeds through its input clamp diodes — inputs must be idle while rails are switched, where the 1T45's Ioff guarantees isolation.

**Verdict: PASS** — drive requirement met by guaranteed numbers on both rails (sink headroom 3.75× at 5 V, 2.25× at 3.3 V); per-channel OE confirmed with both polarities available in stock; package limit satisfied at 9.1% utilisation. Fight behaviour is MARGINAL in the same way as §1.

## 8. CJ2301 / CJ2302 power-switch MOSFETs (Jiangsu Changjing)

**Requirement:** identical to §2 — RDS(on) ≤ 0.42 Ω at 120 mA for ≤50 mV drop.

**Datasheet values** (Jiangsu Changjing Electronics data sheets, jscj-elec.com; electrical characteristics at Ta = 25 °C, pulse test):
- CJ2302 (N-ch, SOT-23): RDS(on) **max 60 mΩ** at VGS = 4.5 V (typ 35 mΩ); **max 115 mΩ** at VGS = 2.5 V (typ 45 mΩ). Continuous ID 2.1 A; V(BR)DSS 20 V; VGS abs max ±8 V.
- CJ2301 (P-ch, SOT-23): RDS(on) **max 112 mΩ** at VGS = −4.5 V (typ 65 mΩ); **max 142 mΩ** at VGS = −2.5 V (typ 79 mΩ). Continuous ID −2.3 A; V(BR)DSS −20 V; VGS abs max ±8 V.

**Arithmetic.**
- CJ2302 (GND switch): 0.120 A × 0.060 Ω = **7.2 mV** at 4.5 V gate drive (7.0× margin on resistance); at 2.5 V drive (bounding the 3.3 V rail case): 0.120 × 0.115 = **13.8 mV** (3.65× margin).
- CJ2301 (VCC switch): 0.120 × 0.112 = **13.4 mV** at −4.5 V (3.75× margin); at −2.5 V: 0.120 × 0.142 = **17.0 mV** (2.96× margin) — the worst drop of any switch checked in this pack, still at 34% of the 50 mV budget.
- Temperature: the CJ sheets give no over-temperature RDS(on) maximum (**flagged** — 25 °C pulse-test figures only). Even applying a 1.5× hot factor (**DERIVED**, typical MOSFET behaviour), CJ2301 reaches ≈213 mΩ → 25.6 mV, still inside budget.
- Gate-voltage caution: both CJ parts rate VGS at only **±8 V abs max**. Their gates are driven from the 5 V/3.3 V logic rail via the 595 chain, which is safe — but they must never be driven from the 9–12 V comparator-bank rail introduced in §3. A layout/firmware discipline note, not a blocker.

**Verdict: PASS** (both) — worst case 17.0 mV of the 50 mV budget on guaranteed 25 °C maxima.

## 9. Verdict — the owner-stocked channel (74HC125/126 + CJ2301/CJ2302)

**Yes: the channel can be built entirely from owner-stocked parts with every PLAN-V3 §2–§4 requirement still met by guaranteed datasheet numbers.** Drive passes on both rails (§7), power switches pass (§8), and nothing else in the channel design (comparator bank, ladder, config chain, TPS2553 rail) changes.

What is given up versus the 74LVC1T45 + AO3400/3401 version — margin and convenience, not correctness:
1. **Drive headroom:** sink 3.75× (was 20×) at the 5 V rail and 2.25× (was 15×) at 3.3 V; source 15×/9× (was 80×/60×). VOL at the 1.6 mA requirement current rises from ≤37 mV to ≤88 mV (5 V rail) and ≤147 mV (3.3 V rail) — still ≥2.7× inside the 0.4 V limit everywhere.
2. **Rail independence:** the 1T45's dual supply lets the MCU side sit on one fixed rail while the DUT rail switches. The single-supply HC125/126 forces *everything* — both MCUs, the 595 chain, the 165 chain — onto the selected DUT rail, and the PC-side serial bridge must tolerate both 3.3 V and 5 V logic (or be level-shifted). Workable (the V003 is a 2.7–5.5 V part), but it is an architecture change, and the §3 comparator bank's 9–12 V rail becomes the only fixed high rail on the board.
3. **Power-down isolation:** no Ioff — rail switching needs inputs-idle discipline instead of a datasheet guarantee.
4. **Fight tolerance:** per-pin abs max 35 mA (was 50 mA), plus a ±70 mA per-package ceiling the single-channel 1T45 does not impose. A single HC-vs-HC fight (≈30 mA) sits just inside the per-pin limit; multi-channel fights in one package do not. Procedural protection stays mandatory — it already was.
5. **Hi-Z leakage:** IOZ ±5 µA (was ±2 µA) — 1.4% of the CD4000 0.36 mA budget; immaterial.
6. **Switch drops:** 7.2/13.4 mV (CJ pair, 4.5 V drive) vs 4.0/7.2 mV (AO pair) — both far inside the 50 mV budget.
7. **Board:** six DIP/SOIC-14 quad packages replace 24 SOT-23-6 singles — fewer placements, hand-solder friendly, and the parts are already on the shelf.

## 10. Series-resistor channel (owner's proposal: MCU GPIO → R → socket pin, comparator reads)

**Proposal:** delete the per-pin buffers; each MCU GPIO drives its socket pin through one series resistor (Gammon-style); reads stay with the comparator bank (§3), so MCU input thresholds are not in the read path.

**Datasheet values** — WCH CH32V003 Datasheet V1.8:
- Table 3-1 (Absolute Maximum Ratings): II/O — sink current on any I/O pin max **20 mA**, source current max **20 mA** (listed as −20 mA); totals IVDD ≤ **100 mA** into VDD lines, IVSS ≤ **80 mA** out of VSS lines.
- Table 3-17 (Output voltage characteristics): at II/O = ±8 mA, **VOL ≤ 0.4 V** and **VOH ≥ VDD − 0.4 V** (TTL port; CMOS port VOH ≥ 2.3 V). At ±20 mA the levels degrade to VOL ≤ 1.3 V / VOH ≥ VDD − 1.3 V — i.e. at the abs-max current the pin is a stress case, not a logic output. Datasheet text: GPIO drive is specified to ±8 mA; ±20 mA is permitted "not strictly to VOL/VOH".

**Constraint (a) — pin fight.** MCU drives high, a DUT output holds the pin low (or vice versa); ignoring both output resistances (conservative, as specified): I ≈ 5 V / R, against the 20 mA per-pin abs max.
- 220 Ω → 22.7 mA = 114% of abs max ✗ **FAIL**
- 270 Ω → 18.5 mA = 93% of abs max ✓ (margin 1.5 mA)
- 330 Ω → 15.2 mA = 76% of abs max ✓ (margin 4.8 mA)
- Floor: R ≥ 5 V / 20 mA = **250 Ω**. (Totals check: 23 channels legitimately sinking 1.6 mA each = 36.8 mA ≤ IVSS 80 mA ✓; but 23 simultaneous fights at 330 Ω would draw 350 mA — the totals and the TPS2553's ~141 mA max trip bind in a mass-fault, so the per-pin figure is a single-fight guarantee only.)

**Constraint (b) — drive drop into a standard-7400 input.** MCU drives low, sinking IIL = 1.6 mA: pin voltage = VOL_MCU + 1.6 mA × R must stay ≤ 0.8 V (TTL VIL max). The closest guaranteed VOL figure is 0.4 V (specified at 8 mA; applied at 1.6 mA it is conservative):
- 220 Ω → 0.400 + 0.352 = **0.752 V** ✓, margin 48 mV
- 270 Ω → 0.400 + 0.432 = **0.832 V** ✗ FAIL
- 330 Ω → 0.400 + 0.528 = **0.928 V** ✗ FAIL
- Ceiling on guaranteed figures: R ≤ (0.8 − 0.4) V / 1.6 mA = **250 Ω**.
- On a **DERIVED** chord VOL (0.4 V at 8 mA → 50 Ω → ≤80 mV at 1.6 mA): 220 Ω → 0.432 V, 270 Ω → 0.512 V, 330 Ω → 0.608 V — all pass, with 368/288/192 mV margins. But that is an interpolation the datasheet does not guarantee.
- LS case (IIL = 0.4 mA), guaranteed figures: 220 Ω → 0.488 V, 270 Ω → 0.508 V, 330 Ω → 0.532 V — **all pass** with ≥268 mV margin. The high side is non-binding (7400 IIH = 40 µA → ≤13 mV drop at 330 Ω, against VOH ≥ VDD − 0.4 = 4.6 V vs VIH 2.0 V).

**Which constraint binds:** both — from opposite sides. The fight constraint sets a floor of 250 Ω; the plain-TTL drive constraint sets a ceiling of 250 Ω on guaranteed figures. **The feasible window is a single point with zero margin on both sides**, so no series value satisfies both constraints with any margin on datasheet-guaranteed numbers. This is PLAN-V2 §2.5's warning made exact for this MCU. Secondary effects are all benign: the comparator read is unaffected (LM339 bias 400 nA × 330 Ω = 0.13 mV), burst timing is unaffected (330 Ω × ~15 pF pin capacitance ≈ 5 ns), and GPIO Hi-Z replaces the buffer OE for free. The structural cost is that the sacrificial element disappears: fight current now flows in the MCU's own pins (a $0.05 socketed buffer no longer takes the hit), and with a mis-marked chip — the tester's whole reason to exist — several pins can fight at once, where only the rail trip bounds the aggregate.

**Verdict: FAIL as a guaranteed-numbers design for the full scope** — 220 Ω fails the fight constraint outright; 270 Ω and 330 Ω pass the fight but fail plain-TTL drive on the guaranteed VOL figure, passing only on a derived interpolation. **If the scope were LS/CMOS loads only, 330 Ω passes everything on guaranteed numbers** (drive 0.532 V ≤ 0.8 V; fight 15.2 mA ≤ 20 mA). If the owner builds it anyway for plain TTL, 270 Ω is the least-bad compromise (fight at 93% of abs max; drive on derived figures with 288 mV margin) — but that is an engineering judgement call, not a datasheet proof, and it should be recorded as such.

**LS-read trap (§5b), one line:** it does not arise for this MCU — at VDD = 5 V the V003's VIH min is 2.06 V, below the LS VOH min of 2.7 V, so MCU-direct reads would pass LS parts on paper; the comparator bank remains the read path for the certification/measurement reasons in §5b, not because of a threshold trap.
