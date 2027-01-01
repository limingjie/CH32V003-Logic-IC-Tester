#!/usr/bin/env python3
"""
sim_detection.py — host-side mirror of the POC master's Stage 0/1
analysis (firmware/poc/master/main.c), fed with synthetic clamp
matrices. Run: python3 sim_detection.py

Physics model used to synthesise the matrices (FIRMWARE-PLAN §7,
settled Rev-3 polarities — the same ones the firmware measures):

  GND test: return R driven HIGH, X weakly pulled DOWN.
    X clamps (reads ~4.40 V) only when R is the chip's true GND
    contact and X is a populated pin: the single-diode path
    rail -> pin diode -> X. Every other return gives no strong
    clamp (multi-junction paths stay under the 3.8 V threshold),
    and X follows the pull to ~0.03 V.
  VCC test: return R driven LOW, X weakly pulled UP.
    X clamps (reads ~0.62 V) only when R is the true VCC contact,
    X is populated, and the part is CMOS (upper ESD diodes exist).
    Otherwise X follows the pull to ~4.97 V.

The analysis below is a line-for-line transliteration of the C:
same thresholds (GND-clamp iff mV > 3800, VCC-clamp iff mV < 1200),
same populated rule, span rule, clear-winner node rule
(pick_node), map table and contact->pin translation.
"""

GND_CLAMP_MV = 3800
VCC_CLAMP_MV = 1200

MAPS = [  # (name, vcc contact, gnd contact, span, nc contacts)
    ("Standard DIP-16",               16,  8, 16, set()),
    ("Standard DIP-14",               16,  7, 14, set()),
    ("Standard DIP-8", 16,  4,  8, set()),
    ("74x73 / 74x77",                  4, 13, 14, set()),
    ("74x90 / 92 / 93",                5, 12, 14, set()),
    ("74x76",                          5, 13, 16, set()),
    ("CD4049 / CD4050",                1,  8, 16, {13, 16}),
    ("74x75 / 74x96",                  5, 12, 16, set()),
]

SPAN_SETS = {
    8:  {1, 2, 3, 4, 13, 14, 15, 16},
    14: {1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15, 16},
    16: set(range(1, 17)),
}


def in_span(contact, span):
    return contact in SPAN_SETS[span]


def contact_to_pin(contact, span):
    if not in_span(contact, span):
        return -1
    if span == 16:
        return contact
    if span == 14:
        return contact if contact <= 7 else contact - 2
    return contact if contact <= 4 else contact - 8  # span 8: pin = contact-(16-8)


def synth_matrices(populated, vcc, gnd, cmos=True):
    """Return (gnd_mv, vcc_mv): dict[(R, X)] -> millivolts at X."""
    gnd_mv, vcc_mv = {}, {}
    for R in range(1, 17):
        for X in range(1, 17):
            if X == R:
                continue
            gnd_mv[(R, X)] = 4400 if (R == gnd and X in populated) else 30
            vcc_mv[(R, X)] = 620 if (R == vcc and X in populated and cmos) else 4970
    return gnd_mv, vcc_mv


def pick_node(cnt, pop_count):
    """Mirror of the C pick_node(): a rail's common node must WIN
    clearly — nearly every populated pin clamped (within 3 of
    pop_count) AND the runner-up beaten by more than 3. Anything
    less is stray clamps, not a rail, and yields 0 (no node)."""
    def at(c):
        return cnt.get(c, 0)
    best = 0
    second = 0
    for c in range(1, 17):
        if at(c) > at(best):
            second = at(best)
            best = c
        elif at(c) > second:
            second = at(c)
    if at(best) < pop_count - 3 or at(best) < second + 3:
        return 0
    return best


def analyze(gnd_mv, vcc_mv):
    """Transliteration of run_scan_matrix + analyze_and_report."""
    gnd_mask = {c: 0 for c in range(1, 17)}
    vcc_mask = {c: 0 for c in range(1, 17)}
    gnd_cnt = {c: 0 for c in range(1, 17)}
    vcc_cnt = {c: 0 for c in range(1, 17)}
    for R in range(1, 17):
        for X in range(1, 17):
            if X == R:
                continue
            if gnd_mv[(R, X)] > GND_CLAMP_MV:
                gnd_mask[X] |= 1 << (R - 1)
                gnd_cnt[R] += 1
            if vcc_mv[(R, X)] < VCC_CLAMP_MV:
                vcc_mask[X] |= 1 << (R - 1)
                vcc_cnt[R] += 1

    populated = {c: bool(gnd_mask[c] or vcc_mask[c] or gnd_cnt[c] or vcc_cnt[c])
                 for c in range(1, 17)}
    pop_count = sum(populated.values())
    if pop_count == 0:
        return {"verdict": "No chip detected"}

    span = 16
    for s in (8, 14, 16):
        if all(in_span(c, s) for c in range(1, 17) if populated[c]):
            span = s
            break

    gnd_node = pick_node(gnd_cnt, pop_count)
    vcc_node = pick_node(vcc_cnt, pop_count)

    hit = None
    provisional = False
    if gnd_node and vcc_node:
        for name, v, g, s, nc in MAPS:
            if s == span and v == vcc_node and g == gnd_node:
                hit = name
                break
    if not hit and gnd_node and not vcc_node and populated[16]:
        # Plan §7 GND-only fallback (TTL-type parts have no VCC
        # diode): the (span, GND) signature must name exactly one
        # map after dropping maps whose NC contacts are populated
        # (the CD4049/CD4050 map shares (16, 8) with Standard
        # DIP-16 but has contacts 13/16 NC, which a standard part
        # populates).
        populated_contacts = {c for c in range(1, 17) if populated[c]}
        cands = [name for name, v, g, s, nc in MAPS
                 if s == span and g == gnd_node
                 and not (nc & populated_contacts)]
        if len(cands) == 1:
            hit = cands[0]
            provisional = True

    return {
        "verdict": hit if hit else "NO MATCH",
        "provisional": provisional,
        "span": span,
        "pop_count": pop_count,
        "gnd_pin": contact_to_pin(gnd_node, span) if gnd_node else None,
        "vcc_pin": contact_to_pin(vcc_node, span) if vcc_node else None,
        "gnd_cnt": gnd_cnt[gnd_node] if gnd_node else 0,
        "vcc_cnt": vcc_cnt[vcc_node] if vcc_node else 0,
        "empty_pins": [contact_to_pin(c, span) for c in range(1, 17)
                       if in_span(c, span) and not populated[c]],
    }


CASES = [
    # (label, populated, vcc contact, gnd contact, expected dict[, cmos])
    ("74HC73 (DIP-14, VCC pin 4 / GND pin 11)",
     SPAN_SETS[14], 4, 13,
     {"verdict": "74x73 / 74x77", "span": 14, "gnd_pin": 11, "vcc_pin": 4}),
    ("Standard DIP-14 part (e.g. 74HC08)",
     SPAN_SETS[14], 16, 7,
     {"verdict": "Standard DIP-14", "span": 14, "gnd_pin": 7, "vcc_pin": 14}),
    ("DIP-8 part (VCC pin 8 / GND pin 4)",
     SPAN_SETS[8], 16, 4,
     {"verdict": "Standard DIP-8", "span": 8, "gnd_pin": 4, "vcc_pin": 8}),
    ("74HC21 DIP-14 with NC pins 9 and 11 (contacts 11, 13)",
     SPAN_SETS[14] - {11, 13}, 16, 7,
     {"verdict": "Standard DIP-14", "span": 14, "gnd_pin": 7, "vcc_pin": 14}),
    ("Empty socket",
     set(), 0, 0,
     {"verdict": "No chip detected"}),
    ("74HC76 (DIP-16, VCC pin 5 / GND pin 13) [bonus]",
     SPAN_SETS[16], 5, 13,
     {"verdict": "74x76", "span": 16, "gnd_pin": 13, "vcc_pin": 5}),
    ("CD4049B (DIP-16, VDD pin 1 / VSS pin 8, pins 13+16 NC)",
     SPAN_SETS[16] - {13, 16}, 1, 8,
     {"verdict": "CD4049 / CD4050", "span": 16, "gnd_pin": 8, "vcc_pin": 1}),
    ("TTL-type DIP-16 (e.g. 74LS174: no VCC diode, GND-only fallback)",
     SPAN_SETS[16], 16, 8,
     {"verdict": "Standard DIP-16", "span": 16, "gnd_pin": 8,
      "provisional": True}, False),
    ("TTL-type 4049-shaped part (hypothetical: fallback must not fire)",
     SPAN_SETS[16] - {13, 16}, 1, 8,
     {"verdict": "NO MATCH", "provisional": False}, False),
    ("74HC75 (DIP-16, VCC pin 5 / GND pin 12)",
     SPAN_SETS[16], 5, 12,
     {"verdict": "74x75 / 74x96", "span": 16, "gnd_pin": 12, "vcc_pin": 5}),
    ("TTL-type 74LS75 (GND-only fallback: (16, GND 12) is unique)",
     SPAN_SETS[16], 5, 12,
     {"verdict": "74x75 / 74x96", "span": 16, "gnd_pin": 12,
      "provisional": True}, False),
    ("74HC93 (DIP-14, VCC pin 5 / GND pin 10, NC pins 4/6/7/13)",
     SPAN_SETS[14] - {4, 6, 7, 15}, 5, 12,
     {"verdict": "74x90 / 92 / 93", "span": 14, "gnd_pin": 10, "vcc_pin": 5}),
]


def main():
    failures = 0
    for case in CASES:
        label, populated, vcc, gnd, expected = case[:5]
        cmos = case[5] if len(case) > 5 else True
        result = analyze(*synth_matrices(populated, vcc, gnd, cmos))
        ok = all(result.get(k) == v for k, v in expected.items())
        failures += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {label}")
        if result["verdict"] == "No chip detected":
            print("       -> No chip detected")
        else:
            print(f"       -> span DIP-{result['span']}, populated {result['pop_count']}, "
                  f"GND pin {result['gnd_pin']} ({result['gnd_cnt']} clamps), "
                  f"VCC pin {result['vcc_pin']} ({result['vcc_cnt']} clamps), "
                  f"empty pins {result['empty_pins'] or 'none'}")
            print(f"       -> Map = \"{result['verdict']}\"" +
                  (" - GND-only provisional match" if result.get("provisional")
                   else " - exact match" if result["verdict"] != "NO MATCH" else ""))
        if not ok:
            print(f"       EXPECTED: {expected}")
            print(f"       GOT     : {result}")
    print(f"\n{len(CASES) - failures}/{len(CASES)} cases pass")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
