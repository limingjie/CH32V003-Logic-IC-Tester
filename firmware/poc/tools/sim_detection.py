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
same populated rule, seat-aware span rule, clear-winner node rule
(pick_node), map table (6-gate design: the two rotated DIP-14
seats share VCC T4 / GND B4 and are split by the populated set
fitting the seat) and seat-aware contact->pin translation.
"""

GND_CLAMP_MV = 3800
VCC_CLAMP_MV = 1200

MAPS = [  # (name, vcc contact, gnd contact, span, nc contacts, seat)
    ("Standard DIP-16",  16, 8, 16, set(), "STD"),
    ("Standard DIP-14",  16, 7, 14, set(), "STD"),
    ("DIP-8 CD40107",    16, 4,  8, set(), "STD"),
    ("Rotated 73/77/78", 13, 4, 14, set(), "T7"),
    ("Rotated 90/92/93", 13, 4, 14, set(), "T8"),
    ("CD4049 / CD4050",   1, 8, 16, {13, 16}, "STD"),
]

SPAN_SETS = {
    8:  {1, 2, 3, 4, 13, 14, 15, 16},
    14: {1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15, 16},
    16: set(range(1, 17)),
}


def seat_set(seat, span):
    """Contacts a part in this seat can populate (the C seat_mask)."""
    if seat == "T7":
        return {1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15, 16}
    if seat == "T8":
        return set(range(2, 16))
    return SPAN_SETS[span]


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


def contact_to_pin_m(m, contact):
    """Seat-aware contact -> DUT pin (the C contact_to_pin_m)."""
    _name, _v, _g, span, _nc, seat = m
    if contact not in seat_set(seat, span):
        return -1
    if seat == "T7":
        return contact + 7 if contact <= 7 else contact - 9
    if seat == "T8":
        return contact + 6 if contact <= 8 else contact - 8
    return contact_to_pin(contact, span)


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
    pop = {c for c in range(1, 17) if populated[c]}

    # Span: the smallest seat shape containing every populated
    # contact (span 14 has two seat shapes; either means DIP-14).
    span = 16
    if pop <= seat_set("STD", 8):
        span = 8
    elif pop <= seat_set("STD", 14) or pop <= seat_set("T8", 14):
        span = 14

    gnd_node = pick_node(gnd_cnt, pop_count)
    vcc_node = pick_node(vcc_cnt, pop_count)

    hit = None
    provisional = False
    if gnd_node and vcc_node:
        cands = [m for m in MAPS
                 if m[3] == span and m[1] == vcc_node and m[2] == gnd_node
                 and pop <= seat_set(m[5], m[3])]
        if len(cands) == 1:
            hit = cands[0]
    if not hit and gnd_node and not vcc_node:
        # Plan §7 GND-only fallback (TTL-type parts have no VCC
        # diode): exactly one map must survive the seat fit, the
        # NC filter, and the per-map "its own VCC contact is
        # populated" check (the CD4049/CD4050 map shares (16, 8)
        # with Standard DIP-16 but has contacts 13/16 NC, which a
        # standard part populates).
        cands = [m for m in MAPS
                 if m[3] == span and m[2] == gnd_node
                 and not (m[4] & pop)
                 and populated[m[1]]
                 and pop <= seat_set(m[5], m[3])]
        if len(cands) == 1:
            hit = cands[0]
            provisional = True

    def pin_of(c):
        return contact_to_pin_m(hit, c) if hit else contact_to_pin(c, span)

    scope = seat_set(hit[5], hit[3]) if hit else SPAN_SETS[span]
    return {
        "verdict": hit[0] if hit else "NO MATCH",
        "provisional": provisional,
        "span": span,
        "pop_count": pop_count,
        "gnd_pin": pin_of(gnd_node) if gnd_node else None,
        "vcc_pin": pin_of(vcc_node) if vcc_node else None,
        "gnd_cnt": gnd_cnt[gnd_node] if gnd_node else 0,
        "vcc_cnt": vcc_cnt[vcc_node] if vcc_node else 0,
        "empty_pins": [pin_of(c) for c in range(1, 17)
                       if c in scope and not populated[c]],
    }


T7_SET = seat_set("T7", 14)
T8_SET = seat_set("T8", 14)

CASES = [
    # (label, populated, vcc contact, gnd contact, expected dict[, cmos])
    ("74HC73 rotated (pin 1 at T7, VCC pin 4 / GND pin 11)",
     T7_SET, 13, 4,
     {"verdict": "Rotated 73/77/78", "span": 14, "gnd_pin": 11, "vcc_pin": 4}),
    ("Standard DIP-14 part (e.g. 74HC08)",
     SPAN_SETS[14], 16, 7,
     {"verdict": "Standard DIP-14", "span": 14, "gnd_pin": 7, "vcc_pin": 14}),
    ("CD40107B DIP-8 (pin 1 at B1, VCC pin 8 / GND pin 4)",
     SPAN_SETS[8], 16, 4,
     {"verdict": "DIP-8 CD40107", "span": 8, "gnd_pin": 4, "vcc_pin": 8}),
    ("74HC21 DIP-14 with NC pins 9 and 11 (contacts 11, 13)",
     SPAN_SETS[14] - {11, 13}, 16, 7,
     {"verdict": "Standard DIP-14", "span": 14, "gnd_pin": 7, "vcc_pin": 14}),
    ("Empty socket",
     set(), 0, 0,
     {"verdict": "No chip detected"}),
    ("CD4049B (DIP-16, VDD pin 1 / VSS pin 8, pins 13+16 NC)",
     SPAN_SETS[16] - {13, 16}, 1, 8,
     {"verdict": "CD4049 / CD4050", "span": 16, "gnd_pin": 8, "vcc_pin": 1}),
    ("TTL-type DIP-16 (e.g. 74LS174: no VCC diode, GND-only fallback)",
     SPAN_SETS[16], 16, 8,
     {"verdict": "Standard DIP-16", "span": 16, "gnd_pin": 8,
      "provisional": True}, False),
    # A TTL-type part with the 4049's exact census shape: the
    # per-map VCC check (contact 1 populated) lets the fallback
    # name the 4049 map — under the old global "contact 16
    # populated" gate this was NO MATCH, but contact 16 is NC on
    # this map, so its emptiness is expected, not evidence
    # against. A standard TTL part still cannot land here: it
    # populates contacts 13/16 and the NC filter drops the map.
    ("TTL-type 4049-shaped part (fallback names the 4049 map)",
     SPAN_SETS[16] - {13, 16}, 1, 8,
     {"verdict": "CD4049 / CD4050", "span": 16, "gnd_pin": 8,
      "provisional": True}, False),
    ("74HC93 rotated (pin 1 at T8, NC pins 4/6/7/13)",
     T8_SET - {12, 14, 15, 7}, 13, 4,
     {"verdict": "Rotated 90/92/93", "span": 14, "gnd_pin": 10, "vcc_pin": 5}),
    ("TTL-type 74LS73 rotated (GND-only fallback on the T7 seat)",
     T7_SET, 13, 4,
     {"verdict": "Rotated 73/77/78", "span": 14, "gnd_pin": 11,
      "provisional": True}, False),
    ("TTL-type 74LS93 rotated (fallback fires with contact 16 empty)",
     T8_SET - {12, 14, 15, 7}, 13, 4,
     {"verdict": "Rotated 90/92/93", "span": 14, "gnd_pin": 10,
      "provisional": True}, False),
    ("Shared-pair ambiguity (populated fits BOTH rotated seats)",
     {2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15}, 13, 4,
     {"verdict": "NO MATCH", "span": 14}),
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
