#!/usr/bin/env python3
"""
schmitt_exp_model.py — analytic model for the SCHMITT_EXP
charge-dosing experiment (firmware/experiment/main.c — the
frozen experiment firmware on the schmitt-experiment branch,
where the experiment is compiled in unconditionally).

QUESTION
Can timed charge dosing through the existing 330 ohm
channels separate Schmitt from plain CMOS inputs — the
74HC14 / 74HC132 (Schmitt) from the 74HC32 (plain) — well
enough to upgrade the 00/132 twin and hex-inverter union
verdicts? The firmware routine only measures and reports;
this model checks its parameters against the physics
before the bench run.

METHOD (firmware)
On one gate of the identified part (twin: input pin 1,
other input pin 2 held HIGH, output pin 3; union: input
pin 1, output pin 2):
  1. reset the input to the start rail with a strong drive
     through the 330 ohm channel (10 us);
  2. dose toward the other rail with the channel's weak
     internal pull for D SysTick cycles (48 cycles = 1 us),
     D binary-searched over 0..2048;
  3. release to Hi-Z, read the pin voltage (the flip
     voltage estimate), then the output level (flip?).
Rising search gives VT+, falling search VT-; the gap
VT+ - VT- is the input hysteresis: ~0 V plain, ~1 V
Schmitt. 5 trials per chip; the report is the median gap
and its spread.

BUILD AND RUN (owner)
  cd firmware/experiment
  make build
  (flash the experiment master + the normal slave build)
Scan a 74HC132, a 74HC14 and a 74HC32. After the
"Identified:" line the console prints [SX] lines:
one per trial (VT+ mV, VT- mV, gap mV, both dose counts)
and a median-gap summary. Paste them back verbatim.

SUCCESS CRITERION (fixed in advance)
The two Schmitt parts' median gaps separate from the
plain part's median gap by more than the run-to-run
spread (max-min) across each part's trials.

ASSUMPTIONS (each flagged: [DS] datasheet, [A] assumption)
  VCC                       5.0 V
  Channel resistor          330 ohm (the tester's own)
  Reset saturation  [DS]    tau_reset = 330 x C_pin <= 13 ns
                            at C_pin = 40 pF, against a 10 us
                            reset pulse: the pin starts at
                            the rail, exactly.
  C_pin             [DS+A]  HC input Cin typ 3.5 pF, max
                            10 pF (74HC datasheets); ZIF
                            socket + trace strays 5-30 pF
                            [A]. Design range 10-40 pF.
  R_pull            [A]     the CH32V003's internal pull
                            resistance is NOT a guaranteed
                            datasheet figure; assumed
                            20-60 kohm (the class part for
                            this MCU family). The routine
                            never needs its value: the flip
                            voltage is read directly, and
                            both dose directions share the
                            same tau on the same pin.
  tau = R_pull*C_pin        0.2 us (20k x 10p) .. 2.4 us
                            (60k x 40p).
  Thresholds        [DS]    74HC14 at 5 V: VT+ 2.4..3.15 V,
                            VT- 1.3..2.0 V (typ 2.7 / 1.7,
                            gap typ ~1.0 V). Plain HC input:
                            one threshold ~2.3..2.7 V, gap
                            ~0 V (no spec'd hysteresis).
  Read window       [A]     Hi-Z to pin-voltage sample:
                            one ADC conversion (sample +
                            11 cycles at 6 MHz = ~2.3 us)
                            + call overhead; 3.5 us total.
  Input leakage     [DS]    HC input current max 1 uA
                            (guaranteed, over temperature);
                            typical room-temperature parts
                            are nA-class [A].

Run: python3 schmitt_exp_model.py
"""

import math

VCC = 5.0
CYC = 48.0  # SysTick cycles per us at 48 MHz


def t_rise_us(vt, tau):
    """Pull-up dose time to reach vt from 0 V."""
    return tau * math.log(VCC / (VCC - vt))


def t_fall_us(vt, tau):
    """Pull-down dose time to reach vt from VCC."""
    return tau * math.log(VCC / vt)


def main():
    print("== dose range ==")
    print("tau = R_pull x C_pin spans 0.2..2.4 us "
          "(R_pull 20-60 kohm [A], C_pin 10-40 pF)")
    worst = 0.0
    for tau in (0.2, 2.4):
        for vt in (3.15,):
            worst = max(worst, t_rise_us(vt, tau))
        for vt in (1.3,):
            worst = max(worst, t_fall_us(vt, tau))
    print(f"slowest modelled flip: VT+ 3.15 V rising or "
          f"VT- 1.3 V falling at tau 2.4 us = {worst:.2f} us "
          f"= {worst * CYC:.0f} cycles")
    print(f"firmware dose max: 2048 cycles = "
          f"{2048 / CYC:.1f} us "
          f"({2048 / (worst * CYC):.0f}x margin)")
    print()

    print("== expected flip doses (cycles) and gaps ==")
    print(f"{'case':<28}{'tau us':>7}{'t+ cyc':>8}{'t- cyc':>8}"
          f"{'gap mV':>8}")
    cases = [
        ("Schmitt typ (2.7/1.7 V)", 2.7, 1.7),
        ("Schmitt slow corner", 3.15, 2.0),
        ("Schmitt fast corner", 2.4, 1.3),
        ("plain typ (2.5/2.5 V)", 2.5, 2.5),
        ("plain high (2.7/2.7 V)", 2.7, 2.7),
    ]
    for name, vp, vm in cases:
        for tau in (0.2, 0.875, 2.4):
            tp = t_rise_us(vp, tau) * CYC
            tm = t_fall_us(vm, tau) * CYC
            print(f"{name:<28}{tau:>7.3f}{tp:>8.0f}{tm:>8.0f}"
                  f"{(vp - vm) * 1000:>8.0f}")
    print("the mV gap is tau-independent (both directions "
          "share one tau);")
    print("the dose counts scale with tau, so the model "
          "compares gaps in mV,")
    print("with the counts as a consistency check "
          "(t-/t+ ratio is also tau-free).")
    print()

    print("== charge per dose ==")
    for c in (10e-12, 25e-12, 40e-12):
        q = c * 2.7
        print(f"C_pin {c * 1e12:.0f} pF: charge to VT+ typ "
              f"= {q * 1e12:.0f} pC; one 2-cycle dose step "
              f"near VT+ delivers ~"
              f"{c * (VCC - 2.7) * (1 - math.exp(-2 / CYC / (0.875e-6 / 1e-6))) * 1e12:.1f} pC"
              f" (at tau 0.875 us)")
    print()

    print("== dose resolution as voltage ==")
    for tau in (0.2, 0.875, 2.4):
        slew = (VCC - 2.5) / tau  # V per us near mid-threshold
        dv = slew * (2 / CYC)
        print(f"tau {tau:>5.3f} us: slew near 2.5 V = "
              f"{slew:5.2f} V/us; 2-cycle step = {dv * 1000:4.0f} mV")
    print("at the fast corner the step is coarse in volts; "
          "the ADC read at the")
    print("flip dose carries the voltage there (the dose "
          "count is the cross-check).")
    print()

    print("== leakage droop during the read window (3.5 us) ==")
    for ileak, c, tag in ((1e-6, 10e-12, "worst case [DS max]"),
                          (1e-6, 40e-12, "worst current, max C"),
                          (10e-9, 25e-12, "typical [A]")):
        dv = ileak * 3.5e-6 / c
        print(f"I_leak {ileak * 1e9:6.0f} nA, C {c * 1e12:.0f} pF "
              f"({tag}): droop {dv * 1000:6.1f} mV")
    print("against a ~1000 mV Schmitt gap: the guaranteed-"
          "worst-case bound (1 uA")
    print("into 10 pF) eats a third of the signal; the "
          "typical case eats ~1 mV.")
    print("Which regime the bench parts live in is exactly "
          "what the experiment")
    print("measures - the model cannot settle it from "
          "guaranteed figures alone.")
    print()

    print("== time budget ==")
    probes = 2 + 10 + 1  # endpoints + binary search + final
    per_probe_us = 10 + 2048 / CYC / 4 + 5  # reset + avg dose + reads
    per_trial_ms = 2 * probes * per_probe_us / 1000
    print(f"~{probes} probes/direction, ~{per_probe_us:.0f} us "
          f"each -> ~{per_trial_ms:.1f} ms/trial, "
          f"~{5 * per_trial_ms:.0f} ms for 5 trials")
    print("against the 30 s powered cap: three orders of "
          "magnitude of headroom.")


if __name__ == "__main__":
    main()
