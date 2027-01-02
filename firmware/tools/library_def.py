"""library_def.py — the Stage 4 library, authoring source.

Every entry: (kind, base, label, map_idx, in_mask, out_mask,
q_pins, tristate, steps). Steps are symbolic tuples:
  ("SET", mask, values)  ("EXP", mask, values)  ("EXPZ", mask)
  ("PULSE", pin, count)  ("CNT", pin, dir, exp_mod, max_pulses)
Masks are built with M(pin, ...) using DUT pin numbers.

tools/gen_library.py packs these into the bit-packed streams
and the (mask, values) dictionary that live in master/main.c;
tools/sim_stage4.py keeps its own golden copy of the original
tables and checks the packed C data decodes back to them.
Each entry is authored from the part's own datasheet; the
audit trail is in docs/catalogue-audit.md and /tmp/audit/.
"""


def M(*pins):
    m = 0
    for p in pins:
        m |= 1 << (p - 1)
    return m


def SET(m, v):
    return ("SET", m, v)


def EXP(m, v):
    return ("EXP", m, v)


def EXPZ(m):
    return ("EXPZ", m)


def PULSE(pin, n):
    return ("PULSE", pin, n)


def CNT(pin, direction, exp_mod, maxp):
    return ("CNT", pin, direction, exp_mod, maxp)


def gate_entry(kind, base, label, map_idx, gates, func, combos=None):
    """Exhaustive (or listed-combo) vectors for a multi-gate part.
    gates: [((in pins...), out pin)]; func(bits in listed order)->0/1.
    Each combo is applied to one gate at a time, the others held at
    combo 0, and every gate's output is expected every time."""
    in_m = M(*[p for ins, _ in gates for p in ins])
    out_m = M(*[o for _, o in gates])
    steps = []
    n_in = len(gates[0][0])
    if combos is None:
        combos = list(range(1 << n_in))
    for gi, (ins, outp) in enumerate(gates):
        for combo in combos:
            sv, ev = [], []
            for gj, (insj, outj) in enumerate(gates):
                c = combo if gj == gi else 0
                for k, p in enumerate(insj):
                    if (c >> k) & 1:
                        sv.append(p)
                bits = tuple((c >> k) & 1 for k in range(len(insj)))
                if func(bits):
                    ev.append(outj)
            steps.append(SET(in_m, M(*sv)))
            steps.append(EXP(out_m, M(*ev)))
    return (kind, base, label, map_idx, in_m, out_m, None, False, steps)


def od_gate_entry(kind, base, label, map_idx, gates, func):
    """Open-drain multi-gate part (03/05/09/33/266 pattern): a
    gate's output pulls LOW exactly when func(inputs) is 0 and
    is released (Z) when func is 1 — the fail-closed pattern of
    the 74HC156 entry. Each combo is applied to one gate at a
    time, the others held at combo 0; pulled-LOW outputs are
    expected with EXP, released ones with EXPZ."""
    in_m = M(*[p for ins, _ in gates for p in ins])
    out_m = M(*[o for _, o in gates])
    steps = []
    n_in = len(gates[0][0])
    for gi, (ins, outp) in enumerate(gates):
        for combo in range(1 << n_in):
            sv = []
            low, rel = [], []
            for gj, (insj, outj) in enumerate(gates):
                c = combo if gj == gi else 0
                for k, p in enumerate(insj):
                    if (c >> k) & 1:
                        sv.append(p)
                bits = tuple((c >> k) & 1 for k in range(len(insj)))
                (rel if func(bits) else low).append(outj)
            steps.append(SET(in_m, M(*sv)))
            if low:
                steps.append(EXP(M(*low), M()))
            if rel:
                steps.append(EXPZ(M(*rel)))
    return (kind, base, label, map_idx, in_m, out_m, None, True, steps)


def _sum_steps(cases, ap, bp, cp, sp, cop, bcd):
    """SET/EXP steps for a 4-bit adder from (a, b, cin) cases.
    ap/bp/sp are the A, B and sum pin tuples in bit order
    (bit 0 first); cp is the carry-in pin, cop the carry-out
    pin. With bcd=True the result is BCD-corrected (the
    CD4560B rule: totals over 9 subtract 10 and carry)."""
    steps = []
    in_m = M(*(ap + bp + (cp,)))
    out_m = M(*(sp + (cop,)))
    for a, b, cin in cases:
        sv = 0
        for i in range(4):
            if (a >> i) & 1:
                sv |= 1 << (ap[i] - 1)
            if (b >> i) & 1:
                sv |= 1 << (bp[i] - 1)
        if cin:
            sv |= 1 << (cp - 1)
        total = a + b + cin
        if bcd and total > 9:
            total -= 10
            carry = 1
        else:
            carry = 1 if total > 15 else 0
            if bcd:
                carry = 0
        ev = 0
        s = total & 0xF
        for i in range(4):
            if (s >> i) & 1:
                ev |= 1 << (sp[i] - 1)
        if carry:
            ev |= 1 << (cop - 1)
        steps.append(SET(in_m, sv))
        steps.append(EXP(out_m, ev))
    return steps


def _mfg4048_steps():
    """CD4048B vectors, generated from the datasheet logic
    diagram (TI SCHS045): per input bit x = (NOT in) XOR Ka;
    per group g = NOT(AND of the group's four x) XOR (NOT Kb);
    J = NOT(g1 AND g2 AND (NOT EXP)) XOR (NOT Kc), gated by
    Kd (LOW = Hi-Z). Spot-checked by hand against the mode
    table: (Ka,Kb,Kc) 000 -> NOR, 001 -> OR, 100 -> AND,
    101 -> NAND of all eight inputs (EXP held LOW)."""
    A = (14, 13, 12, 11)   # group 1: A, B, C, D
    E = (6, 5, 4, 3)       # group 2: E, F, G, H
    KA, KB, KC, EXPIN, KD = 10, 7, 9, 15, 2
    in_m = M(2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15)

    def j_of(level):
        def x(pin):
            return (1 - level[pin]) ^ level[KA]
        g1 = (0 if all(x(p) for p in A) else 1) ^ (1 - level[KB])
        g2 = (0 if all(x(p) for p in E) else 1) ^ (1 - level[KB])
        inner = 0 if (g1 and g2 and not level[EXPIN]) else 1
        return inner ^ (1 - level[KC])

    steps = []
    for mode in range(8):
        ka, kb, kc = (mode >> 2) & 1, (mode >> 1) & 1, mode & 1
        cases = [(0, 0), (0xFF, 0xFF), (0x01, 0), (0, 0x10)]
        if mode not in (0, 7):
            # The group-2 single-input case is pinned in
            # modes 0 and 7; the two groups are symmetric
            # in the datasheet diagram, and every mode
            # still exercises group 2 at all-0 and all-1.
            cases.remove((0, 0x10))
        if mode in (0, 7):
            cases.append((0x01, 1))   # EXP input HIGH case
        for ins, expin in cases:
            level = {p: 0 for p in range(1, 17)}
            for i, p in enumerate(A + E):
                level[p] = (ins >> i) & 1
            level[KA], level[KB], level[KC] = ka, kb, kc
            level[EXPIN] = expin
            level[KD] = 1
            sv = 0
            for p, v in level.items():
                if v:
                    sv |= 1 << (p - 1)
            steps.append(SET(in_m, sv & in_m))
            steps.append(EXP(M(1), M(1) if j_of(level) else M()))
    # Kd LOW: output releases regardless of the function.
    steps.append(SET(in_m, M(10)))
    steps.append(EXPZ(M(1)))
    return steps


ENTRIES = [
    # 193
    ("COUNTER", "193", "counter 193", 0,
     M(1,4,5,9,10,11,14,15), M(2,3,6,7,12,13), (3, 2, 6, 7), False, [
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(14), M(14)),
         SET(M(14), M()),
         EXP(M(2,3,6,7,12,13), M(12,13)),
         CNT(5, 0, 16, 20),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         PULSE(4, 3),
         EXP(M(2,3,6,7), M(2)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
     ]),
    # 192
    ("COUNTER", "192", "counter 192", 0,
     M(1,4,5,9,10,11,14,15), M(2,3,6,7,12,13), (3, 2, 6, 7), False, [
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(14), M(14)),
         SET(M(14), M()),
         EXP(M(2,3,6,7,12,13), M(12,13)),
         CNT(5, 0, 10, 20),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         PULSE(4, 3),
         EXP(M(2,3,6,7), M(2)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
     ]),
    # 191
    ("COUNTER", "191", "counter 191", 0,
     M(1,4,5,9,10,11,14,15), M(2,3,6,7,12,13), (3, 2, 6, 7), False, [
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(14), M(14)),
         SET(M(14), M()),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M()),
         SET(M(1,4,5,9,10,11,14,15), M(4,11)),
         SET(M(1,4,5,9,10,11,14,15), M(11)),
         CNT(14, 0, 16, 20),
         SET(M(1,4,5,9,10,11,14,15), M(4,10,11,15)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(1,4,5,9,10,11,14,15), M(5,10,11,15)),
         PULSE(14, 2),
         EXP(M(2,3,6,7), M(2,3)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
     ]),
    # 00
    ("NAND_TWIN", "00", "NAND (00/132)", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, False, [
         SET(M(1,2,4,5,9,10,12,13), M(5,9,12,13)),
         EXP(M(3,6,8,11), M(3,6,8)),
         SET(M(1,2,4,5,9,10,12,13), M(2,4,9,10)),
         EXP(M(3,6,8,11), M(3,6,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,5,13)),
         EXP(M(3,6,8,11), M(3,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,10,12)),
         EXP(M(3,6,8,11), M(6,8,11)),
     ]),
    # 08
    ("AND08", "08", "4X AND gates", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, False, [
         SET(M(1,2,4,5,9,10,12,13), M(5,9,12,13)),
         EXP(M(3,6,8,11), M(11)),
         SET(M(1,2,4,5,9,10,12,13), M(2,4,9,10)),
         EXP(M(3,6,8,11), M(8)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,5,13)),
         EXP(M(3,6,8,11), M(6)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,10,12)),
         EXP(M(3,6,8,11), M(3)),
     ]),
    # 32
    ("OR32", "32", "4X OR gates", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, False, [
         SET(M(1,2,4,5,9,10,12,13), M(5,9,12,13)),
         EXP(M(3,6,8,11), M(6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(2,4,9,10)),
         EXP(M(3,6,8,11), M(3,6,8)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,5,13)),
         EXP(M(3,6,8,11), M(3,6,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,10,12)),
         EXP(M(3,6,8,11), M(3,8,11)),
     ]),
    # 86
    ("XOR86", "86", "4X XOR gates", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, False, [
         SET(M(1,2,4,5,9,10,12,13), M(5,9,12,13)),
         EXP(M(3,6,8,11), M(6,8)),
         SET(M(1,2,4,5,9,10,12,13), M(2,4,9,10)),
         EXP(M(3,6,8,11), M(3,6)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,5,13)),
         EXP(M(3,6,8,11), M(3,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,10,12)),
         EXP(M(3,6,8,11), M(8,11)),
     ]),
    # 02
    ("NOR02", "02", "4X NOR gates", 1,
     M(2,3,5,6,8,9,11,12), M(1,4,10,13), None, False, [
         SET(M(2,3,5,6,8,9,11,12), M(6,8,11,12)),
         EXP(M(1,4,10,13), M(1)),
         SET(M(2,3,5,6,8,9,11,12), M(3,5,8,9)),
         EXP(M(1,4,10,13), M(13)),
         SET(M(2,3,5,6,8,9,11,12), M(2,5,6,12)),
         EXP(M(1,4,10,13), M(10)),
         SET(M(2,3,5,6,8,9,11,12), M(2,3,9,11)),
         EXP(M(1,4,10,13), M(4)),
     ]),
    # 04
    ("INV", "04", "6X inverter", 1,
     M(1,3,5,9,11,13), M(2,4,6,8,10,12), None, False, [
         SET(M(1,3,5,9,11,13), M()),
         EXP(M(2,4,6,8,10,12), M(2,4,6,8,10,12)),
         SET(M(1,3,5,9,11,13), M(1,3,5,9,11,13)),
         EXP(M(2,4,6,8,10,12), M()),
         SET(M(1,3,5,9,11,13), M(1,5,11)),
         EXP(M(2,4,6,8,10,12), M(4,8,12)),
         SET(M(1,3,5,9,11,13), M(3,9,13)),
         EXP(M(2,4,6,8,10,12), M(2,6,10)),
     ]),
    # 125
    ("BUF125", "125", "tri-state buffer, OE low", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, True, [
         SET(M(1,2,4,5,9,10,12,13), M(1,4,10,13)),
         EXPZ(M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,4,5,9,10,12,13)),
         EXPZ(M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M()),
         EXP(M(3,6,8,11), M()),
         SET(M(1,2,4,5,9,10,12,13), M(2,5,9,12)),
         EXP(M(3,6,8,11), M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(2,9)),
         EXP(M(3,6,8,11), M(3,8)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,10,13)),
         EXPZ(M(3,6,8,11)),
     ]),
    # 126
    ("BUF126", "126", "tri-state buffer, OE high", 1,
     M(1,2,4,5,9,10,12,13), M(3,6,8,11), None, True, [
         SET(M(1,2,4,5,9,10,12,13), M()),
         EXPZ(M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(2,5,9,12)),
         EXPZ(M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,4,10,13)),
         EXP(M(3,6,8,11), M()),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,4,5,9,10,12,13)),
         EXP(M(3,6,8,11), M(3,6,8,11)),
         SET(M(1,2,4,5,9,10,12,13), M(1,2,4,9,10,13)),
         EXP(M(3,6,8,11), M(3,8)),
         SET(M(1,2,4,5,9,10,12,13), M()),
         EXPZ(M(3,6,8,11)),
     ]),
    # ---- Batch A (owner's 29-type list completion) ----
    # 138 — 3-to-8 decoder, outputs active LOW (TI SCLS107G).
    # in: A1 B2 C3 /G2A4 /G2B5 G1-6; out /Y7-7 /Y6-9 /Y5-10
    # /Y4-11 /Y3-12 /Y2-13 /Y1-14 /Y0-15.
    ("PART", "138", "3-to-8 dec, act-L", 0,
     M(1,2,3,4,5,6), M(7,9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6), M(4,5)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14)),
         SET(M(1,2,3), M(1)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,15)),
         SET(M(1,2,3), M(2)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,14,15)),
         SET(M(1,2,3), M(1,2)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,13,14,15)),
         SET(M(1,2,3), M(3)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,12,13,14,15)),
         SET(M(1,2,3), M(1,3)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,11,12,13,14,15)),
         SET(M(1,2,3), M(2,3)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,10,11,12,13,14,15)),
         SET(M(1,2,3), M(1,2,3)),
         EXP(M(7,9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(4), M(4)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
         SET(M(4), M()),
         SET(M(5), M(5)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
         SET(M(5), M()),
         SET(M(6), M()),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
     ]),
    # 157 — quad 2-to-1 mux, non-inverting (TI SCHS153C).
    # S=1; ch1 2/3->4, ch2 5/6->7, ch3 11/10->9, ch4 14/13->12; /E=15.
    ("PART", "157", "4X 2-to-1 mux", 0,
     M(1,2,3,5,6,10,11,13,14,15), M(4,7,9,12), None, False, [
         SET(M(1,2,3,5,6,10,11,13,14,15), M(2,6,11,13,15)),
         EXP(M(4,7,9,12), M()),
         SET(M(15), M()),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(2,5,11,14), M(5,14)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(3,6,10,13), M(3,10)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(1), M(1)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(15), M(15)),
         EXP(M(4,7,9,12), M()),
     ]),
    # 160 — sync BCD counter, async clear, sync load (TI SCLS096).
    # /CLR1 CLK2 A3 B4 C5 D6 ENP7 /LOAD9 ENT10 QD11 QC12 QB13 QA14 RCO15.
    ("PART", "160", "BCD counter", 0,
     M(1,2,3,4,5,6,7,9,10), M(11,12,13,14,15), (14,13,12,11), False, [
         SET(M(1,2,3,4,5,6,7,9,10), M(7,9,10)),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
         CNT(2, 0, 10, 10),
         SET(M(3,4,5,6), M(3,5)),
         SET(M(9), M()),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M(12,14)),
         SET(M(9), M(9)),
         SET(M(3,4,5,6), M(3,6)),
         SET(M(9), M()),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M(11,14,15)),
         SET(M(9), M(9)),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M()),
         SET(M(7), M()),
         PULSE(2, 2),
         EXP(M(11,12,13,14,15), M()),
         SET(M(7), M(7)),
         SET(M(10), M()),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M()),
         SET(M(10), M(10)),
         SET(M(1), M()),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
     ]),
    # 161 — sync binary counter, same pinout as 160 (TI SCLS297D).
    ("PART", "161", "binary counter", 0,
     M(1,2,3,4,5,6,7,9,10), M(11,12,13,14,15), (14,13,12,11), False, [
         SET(M(1,2,3,4,5,6,7,9,10), M(7,9,10)),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
         CNT(2, 0, 16, 16),
         SET(M(3,4,5,6), M(3,4,5,6)),
         SET(M(9), M()),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M(11,12,13,14,15)),
         SET(M(9), M(9)),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M()),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
     ]),
    # 165 — 8-bit PISO shift register (TI SCLS116H). SH//LD1 CLK2
    # E3 F4 G5 H6 /QH7 QH9 SER10 A11 B12 C13 D14 CLK-INH15.
    ("PART", "165", "PISO shift register", 0,
     M(1,2,3,4,5,6,10,11,12,13,14,15), M(7,9), None, False, [
         SET(M(1,2,3,4,5,6,10,11,12,13,14,15), M(4,6,11,13,14)),
         EXP(M(7,9), M(9)),
         SET(M(1), M(1)),
         PULSE(2, 1),
         EXP(M(7,9), M(7)),
         PULSE(2, 1),
         EXP(M(7,9), M(9)),
         PULSE(2, 1),
         EXP(M(7,9), M(7)),
         PULSE(2, 1),
         EXP(M(7,9), M(9)),
         PULSE(2, 1),
         EXP(M(7,9), M(9)),
         PULSE(2, 1),
         EXP(M(7,9), M(7)),
         PULSE(2, 1),
         EXP(M(7,9), M(9)),
         PULSE(2, 1),
         EXP(M(7,9), M(7)),
         SET(M(3,4,5,6,11,12,13,14), M()),
         SET(M(1), M()),
         EXP(M(7,9), M(7)),
         SET(M(1), M(1)),
         SET(M(10), M(10)),
         PULSE(2, 8),
         EXP(M(7,9), M(9)),
         SET(M(15), M(15)),
         PULSE(2, 2),
         EXP(M(7,9), M(9)),
         SET(M(15), M()),
     ]),
    # 175 — quad D FF, common clock + async clear (TI SCLS299F).
    # /CLR1 1Q2 /1Q3 1D4 2D5 /2Q6 2Q7 CLK9 3Q10 /3Q11 3D12 4D13 /4Q14 4Q15.
    ("PART", "175", "4X D flip-flop", 0,
     M(1,4,5,9,12,13), M(2,3,6,7,10,11,14,15), None, False, [
         SET(M(1,4,5,9,12,13), M()),
         EXP(M(2,3,6,7,10,11,14,15), M(3,6,11,14)),
         SET(M(1), M(1)),
         SET(M(4,5,12,13), M(4,12)),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(2,6,10,14)),
         SET(M(4,5,12,13), M(5,13)),
         EXP(M(2,3,6,7,10,11,14,15), M(2,6,10,14)),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(3,7,11,15)),
         SET(M(1), M()),
         EXP(M(2,3,6,7,10,11,14,15), M(3,6,11,14)),
         SET(M(1), M(1)),
     ]),
    # 595 — 8-bit SIPO shift register + latch, tri-state outputs
    # (TI SCLS041F). QB1 QC2 QD3 QE4 QF5 QG6 QH7 QH'9 /SRCLR10
    # SRCLK11 RCLK12 /OE13 SER14 QA15.
    ("PART", "595", "SIPO shift register", 0,
     M(10,11,12,13,14), M(1,2,3,4,5,6,7,9,15), None, True, [
         SET(M(10,11,12,13,14), M(13)),
         EXPZ(M(1,2,3,4,5,6,7,15)),
         EXP(M(9), M()),
         SET(M(10), M(10)),
         SET(M(14), M(14)),
         PULSE(11, 1),
         SET(M(14), M()),
         PULSE(11, 1),
         SET(M(14), M(14)),
         PULSE(11, 1),
         PULSE(11, 1),
         SET(M(14), M()),
         PULSE(11, 1),
         PULSE(11, 1),
         SET(M(14), M(14)),
         PULSE(11, 1),
         SET(M(14), M()),
         PULSE(11, 1),
         EXP(M(9), M(9)),
         PULSE(12, 1),
         SET(M(13), M()),
         EXP(M(1,2,3,4,5,6,7,9,15), M(1,4,5,7,9)),
         SET(M(13), M(13)),
         EXPZ(M(1,2,3,4,5,6,7,15)),
         SET(M(10), M()),
         EXP(M(9), M()),
         SET(M(10), M(10)),
         SET(M(13), M()),
         EXP(M(1,2,3,4,5,6,7,9,15), M(1,4,5,7)),
         PULSE(12, 1),
         EXP(M(1,2,3,4,5,6,7,9,15), M()),
     ]),
    # 74 — dual D FF with async preset/clear, DIP-14 (TI SCLS094F).
    # /1CLR1 1D2 1CLK3 /1PRE4 1Q5 /1Q6 /2Q8 2Q9 /2PRE10 2CLK11 2D12 /2CLR13.
    ("PART", "74", "2X D flip-flop", 1,
     M(1,2,3,4,10,11,12,13), M(5,6,8,9), None, False, [
         SET(M(1,2,3,4,10,11,12,13), M(4,10)),
         EXP(M(5,6,8,9), M(6,8)),
         SET(M(1,13), M(1,13)),
         SET(M(4), M()),
         EXP(M(5,6), M(5)),
         SET(M(4), M(4)),
         PULSE(3, 1),
         EXP(M(5,6), M(6)),
         SET(M(2), M(2)),
         PULSE(3, 1),
         EXP(M(5,6), M(5)),
         SET(M(10), M()),
         EXP(M(8,9), M(9)),
         SET(M(10), M(10)),
         PULSE(11, 1),
         EXP(M(8,9), M(8)),
         SET(M(12), M(12)),
         PULSE(11, 1),
         EXP(M(8,9), M(9)),
         SET(M(1,13), M()),
         EXP(M(5,6,8,9), M(6,8)),
         SET(M(1,13), M(1,13)),
     ]),
    # 112 — dual JK FF, NEGATIVE edge, async preset/clear, DIP-16
    # (Nexperia 74HC112 Rev. 3). 1CLK1 1K2 1J3 /1PRE4 1Q5 /1Q6
    # /2Q7 2Q9 /2PRE10 2J11 2K12 2CLK13 /2CLR14 /1CLR15.
    # (Both-LOW preset+clear state is vendor-undetermined: unused.)
    ("PART", "112", "2X JK flip-flop", 0,
     M(1,2,3,4,10,11,12,13,14,15), M(5,6,7,9), None, False, [
         SET(M(1,2,3,4,10,11,12,13,14,15), M(4,10)),
         EXP(M(5,6,7,9), M(6,7)),
         SET(M(14,15), M(14,15)),
         SET(M(3), M(3)),
         PULSE(1, 1),
         EXP(M(5,6), M(5)),
         SET(M(3), M()),
         SET(M(2), M(2)),
         PULSE(1, 1),
         EXP(M(5,6), M(6)),
         SET(M(3), M(3)),
         PULSE(1, 1),
         EXP(M(5,6), M(5)),
         PULSE(1, 1),
         EXP(M(5,6), M(6)),
         SET(M(2,3), M()),
         PULSE(1, 1),
         EXP(M(5,6), M(6)),
         SET(M(4), M()),
         EXP(M(5,6), M(5)),
         SET(M(4), M(4)),
         SET(M(15), M()),
         EXP(M(5,6), M(6)),
         SET(M(15), M(15)),
         SET(M(11), M(11)),
         PULSE(13, 1),
         EXP(M(7,9), M(9)),
         SET(M(11), M()),
         SET(M(12), M(12)),
         PULSE(13, 1),
         EXP(M(7,9), M(7)),
     ]),
    # CD4060B — 14-stage ripple counter (TI SCHS049C). Q12-1 Q13-2
    # Q14-3 Q6-4 Q5-5 Q7-6 Q4-7 phiO9 /phiO10 phiI11 RESET12 Q9-13
    # Q8-14 Q10-15. Pins 9/10 are the oscillator outputs: with an
    # external clock on 11 they read 11 and NOT 11. Counter clocks
    # on the FALLING edge of pin 11; RESET is active HIGH.
    ("CD", "4060", "14-stage counter + osc", 0,
     M(11,12), M(1,2,3,4,5,6,7,9,10,13,14,15), None, False, [
         SET(M(11,12), M(12)),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(10)),
         SET(M(12), M()),
         PULSE(11, 8),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(7,10)),
         PULSE(11, 8),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(5,10)),
         PULSE(11, 16),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(4,10)),
         PULSE(11, 32),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(6,10)),
         PULSE(11, 64),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(10,14)),
         SET(M(12), M(12)),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(10)),
         SET(M(12), M()),
         PULSE(11, 8),
         EXP(M(1,2,3,4,5,6,7,9,10,13,14,15), M(7,10)),
     ]),
    # CD4511B — BCD-7seg latch/decoder, common cathode (TI SCHS072B).
    # B1 C2 /LT3 /BL4 LE5 D6 A7; e9 d10 c11 b12 a13 g14 f15.
    # Segments (a..g): 0=1111110 1=0110000 2=1101101 3=1111001
    # 4=0110011 5=1011011 6=0011111 7=1110000 8=1111111 9=1110011.
    ("CD", "4511", "BCD-7seg decoder", 0,
     M(1,2,3,4,5,6,7), M(9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6,7), M(3,4)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,15)),
         SET(M(1,2,6,7), M(7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12)),
         SET(M(1,2,6,7), M(1)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,12,13,14)),
         SET(M(1,2,6,7), M(1,7)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,12,13,14)),
         SET(M(1,2,6,7), M(2)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,14,15)),
         SET(M(1,2,6,7), M(2,7)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,13,14,15)),
         SET(M(1,2,6,7), M(1,2)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,14,15)),
         SET(M(1,2,6,7), M(1,2,7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,13)),
         SET(M(1,2,6,7), M(6)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,6,7), M(6,7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,13,14,15)),
         SET(M(1,2,6,7), M(1,6)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(1,2,6,7), M(1,2,6,7)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(1,2,6,7), M(6)),
         SET(M(3), M()),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(3), M(3)),
         SET(M(4), M()),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(4), M(4)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,6,7), M(2,7)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,13,14,15)),
         SET(M(5), M(5)),
         SET(M(1,2,6,7), M(1)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,13,14,15)),
         SET(M(5), M()),
         EXP(M(9,10,11,12,13,14,15), M(9,10,12,13,14)),
     ]),
    # CD4543B — BCD-7seg latch/decoder for LCD (TI SCHS072 family).
    # LD1 C2 B3 D4 A5 PH6 BL7; a9 b10 c11 d12 e13 g14 f15.
    # LD HIGH = transparent; BL active HIGH; out = PH XOR decode.
    # Segments (a..g): 6=1011111 and 9=1111011 HAVE tails (unlike 4511).
    ("CD", "4543", "BCD-7seg LCD decoder", 0,
     M(1,2,3,4,5,6,7), M(9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6,7), M(1)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,15)),
         SET(M(2,3,4,5), M(4)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(2,3,4,5), M(2,3)),
         EXP(M(9,10,11,12,13,14,15), M(9,11,12,13,14,15)),
         SET(M(2,3,4,5), M(4,5)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,14,15)),
         SET(M(2,3,4,5), M(3,4)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(7), M(7)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(7), M()),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(2,3,4,5), M(4)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(6), M(6)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(2,3,4,5), M()),
         EXP(M(9,10,11,12,13,14,15), M(14)),
         SET(M(6), M()),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,15)),
         SET(M(2,3,4,5), M(3,5)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,14)),
         SET(M(1), M()),
         SET(M(2,3,4,5), M(2,3,5)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,14)),
         SET(M(1), M(1)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11)),
     ]),
    # ---- Batch B (74 series, combinational) ----
    # 10 — triple 3-input NAND, DIP-14 (TI SCLS083).
    gate_entry("PART", "10", "3X 3-in NAND gates", 1,
               [((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)],
               lambda b: 0 if all(b) else 1),
    # 27 — triple 3-input NOR, same pinout as 10 (Nexperia 74HC27).
    gate_entry("PART", "27", "3X 3-in NOR gates", 1,
               [((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)],
               lambda b: 0 if any(b) else 1),
    # 4075 — triple 3-input OR; gate 2 straddles the package
    # (Nexperia 74HC4075): gates 3,4,5->6 / 1,2,8->9 / 11,12,13->10.
    gate_entry("PART", "4075", "3X 3-in OR gates", 1,
               [((3, 4, 5), 6), ((1, 2, 8), 9), ((11, 12, 13), 10)],
               lambda b: 1 if any(b) else 0),
    # 20 — dual 4-input NAND, DIP-14, NC 3/11 (TI SN74HC20).
    gate_entry("PART", "20", "2X 4-in NAND gates", 1,
               [((1, 2, 4, 5), 6), ((9, 10, 12, 13), 8)],
               lambda b: 0 if all(b) else 1),
    # 21 — dual 4-input AND, same pinout as 20 (TI SCLS087).
    gate_entry("PART", "21", "2X 4-in AND gates", 1,
               [((1, 2, 4, 5), 6), ((9, 10, 12, 13), 8)],
               lambda b: 1 if all(b) else 0),
    # 30 — single 8-input NAND, DIP-14, NC 9/10/13 (TI SN74HC30).
    gate_entry("PART", "30", "8-in NAND gate", 1,
               [((1, 2, 3, 4, 5, 6, 11, 12), 8)],
               lambda b: 0 if all(b) else 1,
               combos=[0xFF, 0x00, 0xFE, 0xFD, 0xFB, 0xF7,
                       0xEF, 0xDF, 0xBF, 0x7F,
                       0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80]),
    # 42 — BCD-to-decimal decoder, outputs active LOW (Renesas
    # HD74HC42). A=15(LSB) B=14 C=13 D=12; Y0..Y9 = 1..7,9,10,11.
    ("PART", "42", "BCD-decimal, act-L", 0,
     M(12,13,14,15), M(1,2,3,4,5,6,7,9,10,11), None, False, [
         SET(M(12,13,14,15), M()),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(2,3,4,5,6,7,9,10,11)),
         SET(M(12,13,14,15), M(15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,3,4,5,6,7,9,10,11)),
         SET(M(12,13,14,15), M(14)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,4,5,6,7,9,10,11)),
         SET(M(12,13,14,15), M(14,15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,5,6,7,9,10,11)),
         SET(M(12,13,14,15), M(13)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,6,7,9,10,11)),
         SET(M(12,13,14,15), M(13,15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,7,9,10,11)),
         SET(M(12,13,14,15), M(13,14)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,9,10,11)),
         SET(M(12,13,14,15), M(13,14,15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,7,10,11)),
         SET(M(12,13,14,15), M(12)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,7,9,11)),
         SET(M(12,13,14,15), M(12,15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,7,9,10)),
         SET(M(12,13,14,15), M(12,14)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,7,9,10,11)),
         SET(M(12,13,14,15), M(12,13,14,15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11), M(1,2,3,4,5,6,7,9,10,11)),
     ]),
    # 85 — 4-bit magnitude comparator (TI SN74HC85). A0=10 A1=12
    # A2=13 A3=15; B0=9 B1=11 B2=14 B3=1; cascade I<:2 I=:3 I>:4;
    # Q>:5 Q=:6 Q<:7. CD4063B is pin-compatible with the 7485 and
    # function-identical (TI states it in the CD4063B datasheet),
    # so the CD part folds into this entry's label, the same
    # treatment as CD4556B in the 139 entry.
    ("PART", "85", "4-bit comparator", 0,
     M(1,2,3,4,9,10,11,12,13,14,15), M(5,6,7), None, False, [
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(3,10,13,15)),
         EXP(M(5,6,7), M(5)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(3,9,10,12,14)),
         EXP(M(5,6,7), M(7)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(3,9,10,13,14)),
         EXP(M(5,6,7), M(6)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(3)),
         EXP(M(5,6,7), M(6)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(1,3,9,10,11,12,13,14,15)),
         EXP(M(5,6,7), M(6)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(4,10,13,14)),
         EXP(M(5,6,7), M(5)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(2,9,10,13,14)),
         EXP(M(5,6,7), M(7)),
         SET(M(1,2,3,4,9,10,11,12,13,14,15), M(3,9,10,11,13,15)),
         EXP(M(5,6,7), M(5)),
     ]),
    # 139 — dual 2-to-4 decoder, outputs active LOW (TI CD74HC139).
    # S1: /E1 A0=2 A1=3, Y0..Y3=4,5,6,7. S2: /E15 A0=14 A1=13,
    # Y0..Y3=12,11,10,9.
    ("PART", "139", "2X 2-to-4 decoder", 0,
     M(1,2,3,13,14,15), M(4,5,6,7,9,10,11,12), None, False, [
         SET(M(1,2,3,13,14,15), M(1,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(15)),
         EXP(M(4,5,6,7,9,10,11,12), M(5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(3,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2,3,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11)),
         SET(M(1,2,3,13,14,15), M(1,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,12)),
         SET(M(1,2,3,13,14,15), M(1,13)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,11,12)),
         SET(M(1,2,3,13,14,15), M(1,13,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,10,11,12)),
     ]),
    # 155 — dual 2-to-4 demux, common selects A=13(LSB) B=3(MSB);
    # section 1 data 1C=1 (active H), strobe /1G=2; section 2 data
    # /2C=15 (active L), strobe /2G=14 (ST M74HC155).
    # 1Y0..Y3 = 7,6,5,4; 2Y0..Y3 = 9,10,11,12.
    ("PART", "155", "2X 2-to-4 demux", 0,
     M(1,2,3,13,14,15), M(4,5,6,7,9,10,11,12), None, False, [
         SET(M(1,2,3,13,14,15), M(1,2,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,13,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,3,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,3,13,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(14)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2,13)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,11,12)),
         SET(M(1,2,3,13,14,15), M(2,3)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,12)),
         SET(M(1,2,3,13,14,15), M(2,3,13)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11)),
         SET(M(1,2,3,13,14,15), M(2,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4,5,6,7,9,10,11,12)),
     ]),
    # 156 — 155 with OPEN-DRAIN outputs: tri-flagged entry; the
    # selected output is expected LOW, every other output Z (the
    # Stage-4 read path has no pull-up, so an off OD output is
    # indistinguishable from Z — and that is exactly what the
    # vectors assert).
    ("PART", "156", "2X demux, open-drain", 0,
     M(1,2,3,13,14,15), M(4,5,6,7,9,10,11,12), None, True, [
         SET(M(1,2,3,13,14,15), M(1,2,14)),
         EXPZ(M(4,5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,14)),
         EXP(M(7), M()),
         EXPZ(M(4,5,6,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,13,14)),
         EXP(M(6), M()),
         EXPZ(M(4,5,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,3,14)),
         EXP(M(5), M()),
         EXPZ(M(4,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(1,3,13,14)),
         EXP(M(4), M()),
         EXPZ(M(5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(14)),
         EXPZ(M(4,5,6,7,9,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2)),
         EXP(M(9), M()),
         EXPZ(M(4,5,6,7,10,11,12)),
         SET(M(1,2,3,13,14,15), M(2,3,13)),
         EXP(M(12), M()),
         EXPZ(M(4,5,6,7,9,10,11)),
         SET(M(1,2,3,13,14,15), M(2,15)),
         EXPZ(M(4,5,6,7,9,10,11,12)),
     ]),
    # 158 — quad 2-to-1 mux, INVERTING (Nexperia 74HC158); same
    # pinout as 157; /E=H forces all Y=H.
    ("PART", "158", "4X 2-to-1 mux, inv", 0,
     M(1,2,3,5,6,10,11,13,14,15), M(4,7,9,12), None, False, [
         SET(M(1,2,3,5,6,10,11,13,14,15), M(2,6,11,13,15)),
         EXP(M(4,7,9,12), M(4,7,9,12)),
         SET(M(15), M()),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(2,5,11,14), M(5,14)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(3,6,10,13), M(3,10)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(1), M(1)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(15), M(15)),
         EXP(M(4,7,9,12), M(4,7,9,12)),
     ]),
    # 279 — quad /S-/R latch (ST M74HC279). Latches: (S pins, R, Q)
    # L1 (2,3 / 1 / 4), L2 (6 / 5 / 7), L3 (11,12 / 10 / 9),
    # L4 (15 / 14 / 13). Both-LOW release order is undefined and
    # is not asserted; the both-LOW state itself (Q=H) is.
    ("PART", "279", "4X SR latch", 0,
     M(1,2,3,5,6,10,11,12,14,15), M(4,7,9,13), None, False, [
         SET(M(1,2,3,5,6,10,11,12,14,15), M(2,3,6,11,12,15)),
         EXP(M(4,7,9,13), M()),
         SET(M(1), M(1)),
         SET(M(2), M()),
         EXP(M(4,7,9,13), M(4)),
         SET(M(2), M(2)),
         EXP(M(4,7,9,13), M(4)),
         SET(M(3), M()),
         EXP(M(4,7,9,13), M(4)),
         SET(M(1), M()),
         EXP(M(4,7,9,13), M(4)),
         SET(M(3), M(3)),
         EXP(M(4,7,9,13), M()),
         SET(M(1), M(1)),
         SET(M(5), M(5)),
         SET(M(6), M()),
         EXP(M(4,7,9,13), M(7)),
         SET(M(6), M(6)),
         EXP(M(4,7,9,13), M(7)),
         SET(M(5), M()),
         EXP(M(4,7,9,13), M()),
         SET(M(5), M(5)),
         SET(M(10), M(10)),
         SET(M(11), M()),
         EXP(M(4,7,9,13), M(9)),
         SET(M(11), M(11)),
         EXP(M(4,7,9,13), M(9)),
         SET(M(12), M()),
         EXP(M(4,7,9,13), M(9)),
         SET(M(12), M(12)),
         EXP(M(4,7,9,13), M(9)),
         SET(M(10), M()),
         EXP(M(4,7,9,13), M()),
         SET(M(10), M(10)),
         SET(M(14), M(14)),
         SET(M(15), M()),
         EXP(M(4,7,9,13), M(13)),
         SET(M(15), M(15)),
         EXP(M(4,7,9,13), M(13)),
         SET(M(14), M()),
         EXP(M(4,7,9,13), M()),
         SET(M(14), M(14)),
     ]),
    # 280 — 9-bit parity generator (onsemi MC74HC280). Inputs
    # A..I = 8,9,10,11,12,13,1,2,4; EVEN=5, ODD=6; NC pin 3.
    ("PART", "280", "9-bit parity gen", 1,
     M(1,2,4,8,9,10,11,12,13), M(5,6), None, False, [
         SET(M(1,2,4,8,9,10,11,12,13), M()),
         EXP(M(5,6), M(5)),
         SET(M(1,2,4,8,9,10,11,12,13), M(8)),
         EXP(M(5,6), M(6)),
         SET(M(1,2,4,8,9,10,11,12,13), M(2)),
         EXP(M(5,6), M(6)),
         SET(M(1,2,4,8,9,10,11,12,13), M(4)),
         EXP(M(5,6), M(6)),
         SET(M(1,2,4,8,9,10,11,12,13), M(8,9)),
         EXP(M(5,6), M(5)),
         SET(M(1,2,4,8,9,10,11,12,13), M(8,9,10)),
         EXP(M(5,6), M(6)),
         SET(M(1,2,4,8,9,10,11,12,13), M(1,2,4,8,9,10,11,12,13)),
         EXP(M(5,6), M(6)),
         SET(M(1,2,4,8,9,10,11,12,13), M(1,2,8,9,10,11,12,13)),
         EXP(M(5,6), M(5)),
     ]),
    # ---- Batch B-74 (sequential / tri-state / decoders) ----
    # 162 — decade counter, SYNCHRONOUS clear (discriminated from
    # the 160 by the no-clock clear test). Same pinout as 160.
    ("PART", "162", "BCD counter, sync clear", 0,
     M(1,2,3,4,5,6,7,9,10), M(11,12,13,14,15), (14,13,12,11), False, [
         SET(M(1,2,3,4,5,6,7,9,10), M(1,4,5,9)),
         SET(M(9), M()),
         PULSE(2, 1),
         SET(M(9), M(9)),
         EXP(M(11,12,13,14,15), M(12,13)),
         SET(M(1), M()),
         EXP(M(11,12,13,14,15), M(12,13)),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
         SET(M(7,10), M(7,10)),
         CNT(2, 0, 10, 10),
         PULSE(2, 9),
         EXP(M(11,12,13,14,15), M(11,14,15)),
     ]),
    # 163 — binary counter, sync clear; sibling of 161/162.
    ("PART", "163", "binary counter, sync clear", 0,
     M(1,2,3,4,5,6,7,9,10), M(11,12,13,14,15), (14,13,12,11), False, [
         SET(M(1,2,3,4,5,6,7,9,10), M(1,4,5,9)),
         SET(M(9), M()),
         PULSE(2, 1),
         SET(M(9), M(9)),
         EXP(M(11,12,13,14,15), M(12,13)),
         SET(M(1), M()),
         EXP(M(11,12,13,14,15), M(12,13)),
         PULSE(2, 1),
         EXP(M(11,12,13,14,15), M()),
         SET(M(1), M(1)),
         SET(M(7,10), M(7,10)),
         CNT(2, 0, 16, 16),
         PULSE(2, 15),
         EXP(M(11,12,13,14,15), M(11,12,13,14,15)),
     ]),
    # 164 — 8-bit SIPO shift register, DIP-14 (TI SN74HC164).
    # Serial input is A AND B; /CLR async.
    ("PART", "164", "8-bit SIPO shift reg", 1,
     M(1,2,8,9), M(3,4,5,6,10,11,12,13), None, False, [
         SET(M(1,2,8,9), M()),
         EXP(M(3,4,5,6,10,11,12,13), M()),
         SET(M(9), M(9)),
         SET(M(1,2), M(1,2)),
         PULSE(8, 1),
         EXP(M(3,4,5,6,10,11,12,13), M(3)),
         SET(M(1), M()),
         PULSE(8, 1),
         EXP(M(3,4,5,6,10,11,12,13), M(4)),
         SET(M(1), M(1)),
         PULSE(8, 1),
         EXP(M(3,4,5,6,10,11,12,13), M(3,5)),
         PULSE(8, 1),
         EXP(M(3,4,5,6,10,11,12,13), M(3,4,6)),
         SET(M(2), M()),
         PULSE(8, 1),
         EXP(M(3,4,5,6,10,11,12,13), M(4,5,10)),
         SET(M(9), M()),
         EXP(M(3,4,5,6,10,11,12,13), M()),
     ]),
    # 166 — 8-bit PISO, only QH observable (TI SN74HC166).
    # Parallel load is SYNCHRONOUS; clock is gated (CLK OR INH).
    ("PART", "166", "8-bit PISO shift reg", 0,
     M(1,2,3,4,5,6,7,9,10,11,12,14,15), M(13), None, False, [
         SET(M(1,2,3,4,5,6,7,9,10,11,12,14,15), M(1)),
         EXP(M(13), M()),
         SET(M(9), M(9)),
         SET(M(2,3,4,5,10,11,12,14), M(2,4,10,12,14)),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         SET(M(15), M(15)),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         PULSE(7, 1),
         EXP(M(13), M()),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         SET(M(1), M(1)),
         PULSE(7, 1),
         EXP(M(13), M()),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         PULSE(7, 1),
         EXP(M(13), M()),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         PULSE(7, 1),
         EXP(M(13), M(13)),
         SET(M(6), M(6)),
         PULSE(7, 3),
         EXP(M(13), M(13)),
         SET(M(6), M()),
         SET(M(9), M()),
         EXP(M(13), M()),
     ]),
    # 174 — hex D flip-flop (the bench-proven fingerprint part).
    ("PART", "174", "6X D flip-flop", 0,
     M(1,3,4,6,9,11,13,14), M(2,5,7,10,12,15), None, False, [
         SET(M(1,3,4,6,9,11,13,14), M()),
         EXP(M(2,5,7,10,12,15), M()),
         SET(M(1), M(1)),
         SET(M(3,4,6,11,13,14), M(3,6,13,14)),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M(2,7,12,15)),
         SET(M(3,4,6,11,13,14), M()),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M()),
         SET(M(3,4,6,11,13,14), M(3,4,6,11,13,14)),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M(2,5,7,10,12,15)),
         SET(M(1), M()),
         EXP(M(2,5,7,10,12,15), M()),
     ]),
    # 173 — quad D register, tri-state outputs, CLR active HIGH.
    ("PART", "173", "4X D register tri", 0,
     M(1,2,7,9,10,11,12,13,14,15), M(3,4,5,6), None, True, [
         SET(M(1,2,7,9,10,11,12,13,14,15), M(15)),
         EXP(M(3,4,5,6), M()),
         SET(M(15), M()),
         SET(M(11,12,13,14), M(12,14)),
         PULSE(7, 1),
         EXP(M(3,4,5,6), M(3,5)),
         SET(M(9), M(9)),
         SET(M(11,12,13,14), M(11,12,13,14)),
         PULSE(7, 1),
         EXP(M(3,4,5,6), M(3,5)),
         SET(M(9), M()),
         SET(M(1), M(1)),
         EXPZ(M(3,4,5,6)),
         PULSE(7, 1),
         SET(M(1), M()),
         EXP(M(3,4,5,6), M(3,4,5,6)),
         SET(M(15), M(15)),
         EXP(M(3,4,5,6), M()),
     ]),
    # 194 — 4-bit universal shift register (TI SN74HC194).
    ("PART", "194", "4-bit universal shift", 0,
     M(1,2,3,4,5,6,7,9,10,11), M(12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6,7,9,10,11), M()),
         EXP(M(12,13,14,15), M()),
         SET(M(1), M(1)),
         SET(M(9,10), M(9,10)),
         SET(M(3,4,5,6), M(3,4,6)),
         PULSE(11, 1),
         EXP(M(12,13,14,15), M(12,14,15)),
         SET(M(10), M()),
         PULSE(11, 1),
         EXP(M(12,13,14,15), M(13,14)),
         SET(M(2), M(2)),
         PULSE(11, 1),
         EXP(M(12,13,14,15), M(12,13,15)),
         SET(M(9), M()),
         SET(M(10), M(10)),
         PULSE(11, 1),
         EXP(M(12,13,14,15), M(13,14)),
         SET(M(10), M()),
         PULSE(11, 1),
         EXP(M(12,13,14,15), M(13,14)),
         SET(M(1), M()),
         EXP(M(12,13,14,15), M()),
     ]),
    # 195 — 4-bit parallel-access shift register (TI SN74HC195);
    # the K input is inverted on the pin (J active HIGH).
    ("PART", "195", "4-bit shift reg, J/K", 0,
     M(1,2,3,4,5,6,7,9,10), M(11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6,7,9,10), M()),
         EXP(M(11,12,13,14,15), M(11)),
         SET(M(1), M(1)),
         SET(M(4,5,6,7), M(4,6,7)),
         PULSE(10, 1),
         EXP(M(11,12,13,14,15), M(12,13,15)),
         SET(M(9), M(9)),
         SET(M(2,3), M(3)),
         PULSE(10, 1),
         EXP(M(11,12,13,14,15), M(12,14,15)),
         SET(M(2), M(2)),
         PULSE(10, 1),
         EXP(M(11,12,13,14,15), M(11,13,14,15)),
         SET(M(2,3), M()),
         PULSE(10, 1),
         EXP(M(11,12,13,14,15), M(12,13,14)),
         SET(M(2), M(2)),
         PULSE(10, 1),
         EXP(M(11,12,13,14,15), M(12,13,15)),
         SET(M(1), M()),
         EXP(M(11,12,13,14,15), M(11)),
     ]),
    # 251 — 8-to-1 mux with tri-state Y and /Y (TI SN74HC251).
    ("PART", "251", "8-to-1 mux, tri", 0,
     M(1,2,3,4,7,9,10,11,12,13,14,15), M(5,6), None, True, [
         SET(M(1,2,3,4,7,9,10,11,12,13,14,15), M(7)),
         EXPZ(M(5,6)),
         SET(M(7), M()),
         SET(M(1,2,3,4,12,13,14,15), M(4)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(11)),
         SET(M(1,2,3,4,12,13,14,15), M(3)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(10)),
         SET(M(1,2,3,4,12,13,14,15), M(2)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(10,11)),
         SET(M(1,2,3,4,12,13,14,15), M(1)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(9)),
         SET(M(1,2,3,4,12,13,14,15), M(15)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(9,11)),
         SET(M(1,2,3,4,12,13,14,15), M(14)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(9,10)),
         SET(M(1,2,3,4,12,13,14,15), M(13)),
         EXP(M(5,6), M(5)),
         SET(M(9,10,11), M(9,10,11)),
         SET(M(1,2,3,4,12,13,14,15), M(12)),
         EXP(M(5,6), M(5)),
         SET(M(1,2,3,4,12,13,14,15), M()),
         SET(M(9,10,11), M(10,11)),
         EXP(M(5,6), M(6)),
         SET(M(7), M(7)),
         EXPZ(M(5,6)),
     ]),
    # 253 — dual 4-to-1 mux, tri-state, common selects (TI SN74HC253).
    ("PART", "253", "2X 4-to-1 mux, tri", 0,
     M(1,2,3,4,5,6,10,11,12,13,14,15), M(7,9), None, True, [
         SET(M(1,2,3,4,5,6,10,11,12,13,14,15), M(1,15)),
         EXPZ(M(7,9)),
         SET(M(1), M()),
         SET(M(3,4,5,6), M(6)),
         EXP(M(7), M(7)),
         EXPZ(M(9)),
         SET(M(2,14), M(14)),
         SET(M(3,4,5,6), M(5)),
         EXP(M(7), M(7)),
         EXPZ(M(9)),
         SET(M(2,14), M(2)),
         SET(M(3,4,5,6), M(4)),
         EXP(M(7), M(7)),
         EXPZ(M(9)),
         SET(M(2,14), M(2,14)),
         SET(M(3,4,5,6), M(3)),
         EXP(M(7), M(7)),
         EXPZ(M(9)),
         SET(M(1), M(1)),
         SET(M(15), M()),
         SET(M(2,14), M()),
         SET(M(10,11,12,13), M(10)),
         EXP(M(9), M(9)),
         EXPZ(M(7)),
         SET(M(2,14), M(14)),
         SET(M(10,11,12,13), M(11)),
         EXP(M(9), M(9)),
         EXPZ(M(7)),
         SET(M(2,14), M(2)),
         SET(M(10,11,12,13), M(12)),
         EXP(M(9), M(9)),
         EXPZ(M(7)),
         SET(M(2,14), M(2,14)),
         SET(M(10,11,12,13), M(13)),
         EXP(M(9), M(9)),
         EXPZ(M(7)),
         SET(M(15), M(15)),
         EXPZ(M(7,9)),
     ]),
    # 257 — quad 2-to-1 mux, tri-state /OE (157 pinout, pin 15 = /OE).
    # CD40257B is pin- and function-identical (the CD-series
    # counterpart of the 74257) -> folded into this entry,
    # its number carried in the label.
    ("PART", "257", "4X mux tri", 0,
     M(1,2,3,5,6,10,11,13,14,15), M(4,7,9,12), None, True, [
         SET(M(1,2,3,5,6,10,11,13,14,15), M(2,6,11,13,15)),
         EXPZ(M(4,7,9,12)),
         SET(M(15), M()),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(2,5,11,14), M(5,14)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(3,6,10,13), M(3,10)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(1), M(1)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(15), M(15)),
         EXPZ(M(4,7,9,12)),
     ]),
    # 258 — 257 with inverting outputs.
    ("PART", "258", "4X mux tri, inv", 0,
     M(1,2,3,5,6,10,11,13,14,15), M(4,7,9,12), None, True, [
         SET(M(1,2,3,5,6,10,11,13,14,15), M(2,6,11,13,15)),
         EXPZ(M(4,7,9,12)),
         SET(M(15), M()),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(2,5,11,14), M(5,14)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(3,6,10,13), M(3,10)),
         EXP(M(4,7,9,12), M(4,9)),
         SET(M(1), M(1)),
         EXP(M(4,7,9,12), M(7,12)),
         SET(M(15), M(15)),
         EXPZ(M(4,7,9,12)),
     ]),
    # 47 — BCD-7seg decoder, active-LOW outputs (7447 patterns).
    # Pin 4 is the BI input (driven, never read; its RBO output
    # function is not asserted). HC47 output stages vary by vendor
    # (the LS original is open-collector): the entry is tri-flagged
    # and expects Z on unlit segments, so an open-collector part
    # passes and a push-pull part fails closed (no false ID).
    ("PART", "47", "BCD-7seg dec, act-L", 0,
     M(1,2,3,4,5,6,7), M(9,10,11,12,13,14,15), None, True, [
         SET(M(1,2,3,4,5,6,7), M(3,4,5)),
         SET(M(1,2,6,7), M()),
         EXP(M(9,10,11,12,13,15), M()),
         EXPZ(M(14)),
         SET(M(1,2,6,7), M(7)),
         EXP(M(11,12), M()),
         EXPZ(M(9,10,13,14,15)),
         SET(M(1,2,6,7), M(1)),
         EXP(M(9,10,12,13,14), M()),
         EXPZ(M(11,15)),
         SET(M(1,2,6,7), M(1,7)),
         EXP(M(10,11,12,13,14), M()),
         EXPZ(M(9,15)),
         SET(M(1,2,6,7), M(2)),
         EXP(M(11,12,14,15), M()),
         EXPZ(M(9,10,13)),
         SET(M(1,2,6,7), M(2,7)),
         EXP(M(10,11,13,14,15), M()),
         EXPZ(M(9,12)),
         SET(M(1,2,6,7), M(1,2)),
         EXP(M(9,10,11,14,15), M()),
         EXPZ(M(12,13)),
         SET(M(1,2,6,7), M(1,2,7)),
         EXP(M(11,12,13), M()),
         EXPZ(M(9,10,14,15)),
         SET(M(1,2,6,7), M(6)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(1,2,6,7), M(6,7)),
         EXP(M(11,12,13,14,15), M()),
         EXPZ(M(9,10)),
         SET(M(1,2,6,7), M(1,2,6,7)),
         EXPZ(M(9,10,11,12,13,14,15)),
         SET(M(3), M()),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(3), M(3)),
         SET(M(4), M()),
         EXPZ(M(9,10,11,12,13,14,15)),
         SET(M(4), M(4)),
         SET(M(1,2,6,7), M()),
         SET(M(5), M()),
         EXPZ(M(9,10,11,12,13,14,15)),
         SET(M(5), M(5)),
         SET(M(1,2,6,7), M(6)),
         EXP(M(9,10,11,12,13,14,15), M()),
         EXPZ(M()),
     ]),
    # 48 — BCD-7seg decoder, active-HIGH outputs with internal
    # pull-ups (7448 patterns); pin 4 = BI input as on the 47.
    ("PART", "48", "BCD-7seg dec, act-H", 0,
     M(1,2,3,4,5,6,7), M(9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6,7), M(3,4,5)),
         SET(M(1,2,6,7), M()),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,15)),
         SET(M(1,2,6,7), M(7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12)),
         SET(M(1,2,6,7), M(1)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,12,13,14)),
         SET(M(1,2,6,7), M(1,7)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,12,13,14)),
         SET(M(1,2,6,7), M(2)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,14,15)),
         SET(M(1,2,6,7), M(2,7)),
         EXP(M(9,10,11,12,13,14,15), M(10,11,13,14,15)),
         SET(M(1,2,6,7), M(1,2)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,14,15)),
         SET(M(1,2,6,7), M(1,2,7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,13)),
         SET(M(1,2,6,7), M(6)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,6,7), M(6,7)),
         EXP(M(9,10,11,12,13,14,15), M(11,12,13,14,15)),
         SET(M(1,2,6,7), M(1,2,6,7)),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(3), M()),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(3), M(3)),
         SET(M(4), M()),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(4), M(4)),
         SET(M(1,2,6,7), M()),
         SET(M(5), M()),
         EXP(M(9,10,11,12,13,14,15), M()),
         SET(M(5), M(5)),
         SET(M(1,2,6,7), M(6)),
         EXP(M(9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
     ]),
    # 365/366 — hex buffers, COMMON enables (both /OE must be LOW).
    ("PART", "365", "6X buffer, tri", 0,
     M(1,2,4,6,10,12,14,15), M(3,5,7,9,11,13), None, True, [
         SET(M(1,2,4,6,10,12,14,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M()),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M(1)),
         SET(M(15), M()),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M()),
         SET(M(2,4,6,10,12,14), M(2,6,12)),
         EXP(M(3,5,7,9,11,13), M(3,7,11)),
         SET(M(2,4,6,10,12,14), M(4,10,14)),
         EXP(M(3,5,7,9,11,13), M(5,9,13)),
         SET(M(1,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
     ]),
    ("PART", "366", "6X buffer inv, tri", 0,
     M(1,2,4,6,10,12,14,15), M(3,5,7,9,11,13), None, True, [
         SET(M(1,2,4,6,10,12,14,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M()),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M(1)),
         SET(M(15), M()),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(1), M()),
         SET(M(2,4,6,10,12,14), M(2,6,12)),
         EXP(M(3,5,7,9,11,13), M(5,9,13)),
         SET(M(2,4,6,10,12,14), M(4,10,14)),
         EXP(M(3,5,7,9,11,13), M(3,7,11)),
         SET(M(1,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
     ]),
    # 367/368 — hex buffers, SPLIT enables (/OE1: gates 1-4,
    # /OE2: gates 5-6).
    ("PART", "367", "6X buffer tri 4+2", 0,
     M(1,2,4,6,10,12,14,15), M(3,5,7,9,11,13), None, True, [
         SET(M(1,2,4,6,10,12,14,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(2,4,6,10,12,14), M(2,6,12)),
         SET(M(1), M()),
         EXP(M(3,5,7,9), M(3,7)),
         EXPZ(M(11,13)),
         SET(M(1), M(1)),
         SET(M(15), M()),
         EXPZ(M(3,5,7,9)),
         EXP(M(11,13), M(11)),
         SET(M(1), M()),
         EXP(M(3,5,7,9,11,13), M(3,7,11)),
         SET(M(1,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
     ]),
    ("PART", "368", "6X inv buf tri 4+2", 0,
     M(1,2,4,6,10,12,14,15), M(3,5,7,9,11,13), None, True, [
         SET(M(1,2,4,6,10,12,14,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
         SET(M(2,4,6,10,12,14), M(2,6,12)),
         SET(M(1), M()),
         EXP(M(3,5,7,9), M(5,9)),
         EXPZ(M(11,13)),
         SET(M(1), M(1)),
         SET(M(15), M()),
         EXPZ(M(3,5,7,9)),
         EXP(M(11,13), M(13)),
         SET(M(1), M()),
         EXP(M(3,5,7,9,11,13), M(5,9,13)),
         SET(M(1,15), M(1,15)),
         EXPZ(M(3,5,7,9,11,13)),
     ]),
    # 393 — dual 4-bit ripple counter, DIP-14, falling-edge
    # clocks, CLR active HIGH async (TI SN74HC393).
    ("PART", "393", "2X 4-bit counter", 1,
     M(1,2,12,13), M(3,4,5,6,8,9,10,11), (3,4,5,6), False, [
         SET(M(1,2,12,13), M(2,12)),
         EXP(M(3,4,5,6,8,9,10,11), M()),
         SET(M(2,12), M()),
         CNT(1, 0, 16, 16),
         PULSE(13, 5),
         EXP(M(8,9,10,11), M(9,11)),
         SET(M(12), M(12)),
         EXP(M(3,4,5,6,8,9,10,11), M()),
         SET(M(12), M()),
         PULSE(1, 3),
         EXP(M(3,4,5,6), M(3,4)),
         SET(M(2), M(2)),
         EXP(M(3,4,5,6,8,9,10,11), M()),
     ]),
    # ---- Batch B-CD (combinational + latches) ----
    # CD4011B quad NAND on the CD layout; CD4093B (Schmitt NAND)
    # is vector-identical on the same layout -> twin entry.
    gate_entry("CD", "4011", "4X NAND gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: 0 if all(b) else 1),
    # CD4012B dual 4-input NAND (NC 6, 8).
    gate_entry("CD", "4012", "2X 4-in NAND gates", 1,
               [((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
               lambda b: 0 if all(b) else 1),
    # CD4023B triple 3-input NAND; gate 1 straddles the package.
    gate_entry("CD", "4023", "3X 3-in NAND gates", 1,
               [((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
               lambda b: 0 if all(b) else 1),
    # CD4025B triple 3-input NOR, same pinout as CD4023B.
    gate_entry("CD", "4025", "3X 3-in NOR gates", 1,
               [((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
               lambda b: 0 if any(b) else 1),
    # CD4030B quad XOR; CD4070B is the same function and pinout
    # -> twin entry.
    gate_entry("CD", "4030", "4X XOR gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: b[0] ^ b[1]),
    # CD4071B quad OR, CD layout.
    gate_entry("CD", "4071", "4X OR gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: 1 if any(b) else 0),
    # CD4077B quad XNOR, CD layout.
    gate_entry("CD", "4077", "4X XNOR gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: 1 - (b[0] ^ b[1])),
    # CD4081B quad AND, CD layout.
    gate_entry("CD", "4081", "4X AND gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: 1 if all(b) else 0),
    # CD4082B dual 4-input AND, CD4012B pinout.
    gate_entry("CD", "4082", "2X 4-in AND gates", 1,
               [((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
               lambda b: 1 if all(b) else 0),
    # CD4085B dual 2-wide AOI with per-gate INHIBIT.
    ("CD", "4085", "2X AOI + inhibit", 1,
     M(1,2,5,6,8,9,10,11,12,13), M(3,4), None, False, [
         SET(M(1,2,5,6,8,9,10,11,12,13), M()),
         EXP(M(3,4), M(3,4)),
         SET(M(1,2), M(1,2)),
         EXP(M(3,4), M(4)),
         SET(M(1,2), M()),
         SET(M(12,13), M(12,13)),
         EXP(M(3,4), M(4)),
         SET(M(12,13), M()),
         SET(M(10), M(10)),
         EXP(M(3,4), M(4)),
         SET(M(10), M()),
         SET(M(1), M(1)),
         EXP(M(3,4), M(3,4)),
         SET(M(1), M()),
         SET(M(5,6), M(5,6)),
         EXP(M(3,4), M(3)),
         SET(M(5,6), M()),
         SET(M(8,9), M(8,9)),
         EXP(M(3,4), M(3)),
         SET(M(8,9), M()),
         SET(M(11), M(11)),
         EXP(M(3,4), M(3)),
         SET(M(11), M()),
     ]),
    # CD4086B single 4-wide AOI, expandable (NC pin 4).
    ("CD", "4086", "4-wide AOI, expand", 1,
     M(1,2,5,6,8,9,10,11,12,13), M(3), None, False, [
         SET(M(1,2,5,6,8,9,10,11,12,13), M(11)),
         EXP(M(3), M(3)),
         SET(M(1,2), M(1,2)),
         EXP(M(3), M()),
         SET(M(1,2), M()),
         SET(M(12,13), M(12,13)),
         EXP(M(3), M()),
         SET(M(12,13), M()),
         SET(M(5,6), M(5,6)),
         EXP(M(3), M()),
         SET(M(5,6), M()),
         SET(M(8,9), M(8,9)),
         EXP(M(3), M()),
         SET(M(8,9), M()),
         SET(M(10), M(10)),
         EXP(M(3), M()),
         SET(M(10), M()),
         SET(M(11), M()),
         EXP(M(3), M()),
         SET(M(11), M(11)),
         SET(M(1), M(1)),
         EXP(M(3), M(3)),
     ]),
    # CD4041B quad true/complement buffer, DIP-14.
    ("CD", "4041", "4X true/comp buffer", 1,
     M(3,4,10,11), M(1,2,5,6,8,9,12,13), None, False, [
         SET(M(3,4,10,11), M()),
         EXP(M(1,2,5,6,8,9,12,13), M(2,5,9,12)),
         SET(M(3), M(3)),
         EXP(M(1,2,5,6,8,9,12,13), M(1,5,9,12)),
         SET(M(4), M(4)),
         EXP(M(1,2,5,6,8,9,12,13), M(1,6,9,12)),
         SET(M(10), M(10)),
         EXP(M(1,2,5,6,8,9,12,13), M(1,6,8,12)),
         SET(M(11), M(11)),
         EXP(M(1,2,5,6,8,9,12,13), M(1,6,8,13)),
         SET(M(3,4,10,11), M()),
         EXP(M(1,2,5,6,8,9,12,13), M(2,5,9,12)),
     ]),
    # CD4013B dual D flip-flop, DIP-14; async SET/RESET active
    # HIGH; the SET+RESET state (Q and /Q both HIGH) is not used.
    ("CD", "4013", "2X D flip-flop", 1,
     M(3,4,5,6,8,9,10,11), M(1,2,12,13), None, False, [
         SET(M(3,4,5,6,8,9,10,11), M(6,8)),
         EXP(M(1,2,12,13), M(1,13)),
         SET(M(6,8), M()),
         SET(M(4,10), M(4,10)),
         EXP(M(1,2,12,13), M(2,12)),
         SET(M(4,10), M()),
         SET(M(5,9), M(5,9)),
         PULSE(3, 1),
         PULSE(11, 1),
         EXP(M(1,2,12,13), M(1,13)),
         SET(M(5,9), M()),
         PULSE(3, 1),
         PULSE(11, 1),
         EXP(M(1,2,12,13), M(2,12)),
         SET(M(6), M(6)),
         EXP(M(1,2,12,13), M(1,12)),
         SET(M(6), M()),
         SET(M(10), M(10)),
         EXP(M(1,2,12,13), M(1,12)),
         SET(M(10), M()),
     ]),
    # CD4028B BCD-to-decimal decoder, outputs active HIGH.
    # A=10(1) B=13(2) C=12(4) D=11(8); Q0..Q9 = 3,14,2,15,1,6,7,4,9,5.
    ("CD", "4028", "BCD-decimal, act-H", 0,
     M(10,11,12,13), M(1,2,3,4,5,6,7,9,14,15), None, False, [
         SET(M(10,11,12,13), M()),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(3)),
         SET(M(10,11,12,13), M(10)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(14)),
         SET(M(10,11,12,13), M(13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(2)),
         SET(M(10,11,12,13), M(10,13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(15)),
         SET(M(10,11,12,13), M(12)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(1)),
         SET(M(10,11,12,13), M(10,12)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(6)),
         SET(M(10,11,12,13), M(12,13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(7)),
         SET(M(10,11,12,13), M(10,12,13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(4)),
         SET(M(10,11,12,13), M(11)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(9)),
         SET(M(10,11,12,13), M(10,11)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M(5)),
         SET(M(10,11,12,13), M(11,13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M()),
         SET(M(10,11,12,13), M(10,11,12,13)),
         EXP(M(1,2,3,4,5,6,7,9,14,15), M()),
     ]),
    # CD4555B dual 1-of-4 decoder, outputs active HIGH.
    # (CD4556B is vector-identical to the 74HC139 entry and is
    # covered by that twin's label.)
    ("CD", "4555", "2X 1-of-4 decoder", 0,
     M(1,2,3,13,14,15), M(4,5,6,7,9,10,11,12), None, False, [
         SET(M(1,2,3,13,14,15), M(1,15)),
         EXP(M(4,5,6,7,9,10,11,12), M()),
         SET(M(1,2,3,13,14,15), M(15)),
         EXP(M(4,5,6,7,9,10,11,12), M(4)),
         SET(M(1,2,3,13,14,15), M(2,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(5)),
         SET(M(1,2,3,13,14,15), M(3,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(6)),
         SET(M(1,2,3,13,14,15), M(2,3,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(7)),
         SET(M(1,2,3,13,14,15), M(1)),
         EXP(M(4,5,6,7,9,10,11,12), M(12)),
         SET(M(1,2,3,13,14,15), M(1,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(11)),
         SET(M(1,2,3,13,14,15), M(1,13)),
         EXP(M(4,5,6,7,9,10,11,12), M(10)),
         SET(M(1,2,3,13,14,15), M(1,13,14)),
         EXP(M(4,5,6,7,9,10,11,12), M(9)),
     ]),
    # ---- Batch B-CD (sequential) ----
    # CD4015B dual 4-bit SIPO shift registers, async RESET HIGH.
    ("CD", "4015", "2X 4-bit shift reg", 0,
     M(1,6,7,9,14,15), M(2,3,4,5,10,11,12,13), None, False, [
         SET(M(1,6,7,9,14,15), M(6,14)),
         EXP(M(2,3,4,5,10,11,12,13), M()),
         SET(M(6,14), M()),
         SET(M(7), M(7)),
         PULSE(9, 1),
         EXP(M(2,3,4,5,10,11,12,13), M(5)),
         PULSE(9, 1),
         EXP(M(2,3,4,5,10,11,12,13), M(4,5)),
         SET(M(7), M()),
         PULSE(9, 1),
         EXP(M(2,3,4,5,10,11,12,13), M(3,4)),
         SET(M(15), M(15)),
         PULSE(1, 1),
         EXP(M(2,3,4,5,10,11,12,13), M(3,4,13)),
         PULSE(1, 1),
         EXP(M(2,3,4,5,10,11,12,13), M(3,4,12,13)),
         SET(M(6), M(6)),
         EXP(M(2,3,4,5,10,11,12,13), M(12,13)),
         SET(M(6), M()),
         SET(M(14), M(14)),
         EXP(M(2,3,4,5,10,11,12,13), M()),
         SET(M(14), M()),
     ]),
    # CD4017B decade counter/divider, async RESET HIGH.
    ("CD", "4017", "decade counter", 0,
     M(13,14,15), M(1,2,3,4,5,6,7,9,10,11,12), None, False, [
         SET(M(13,14,15), M(15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(3,12)),
         SET(M(15), M()),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(2,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(4,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(7,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(10,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(1)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(5)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(6)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(9)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(11)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(3,12)),
         SET(M(13), M(13)),
         PULSE(14, 2),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(3,12)),
         SET(M(13), M()),
         PULSE(14, 3),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(7,12)),
         SET(M(15), M(15)),
         EXP(M(1,2,3,4,5,6,7,9,10,11,12), M(3,12)),
         SET(M(15), M()),
     ]),
    # CD4020B 14-stage ripple counter; Q2/Q3 have no pins, so
    # counts are verified at the pinned stages only.
    ("CD", "4020", "14-stage counter", 0,
     M(10,11), M(1,2,3,4,5,6,7,9,12,13,14,15), None, False, [
         SET(M(10,11), M(11)),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         SET(M(11), M()),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(9)),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         PULSE(10, 2),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         PULSE(10, 4),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(7)),
         PULSE(10, 8),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(5)),
         PULSE(10, 16),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(4)),
         SET(M(11), M(11)),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         SET(M(11), M()),
     ]),
    # CD4040B 12-stage ripple counter, all stages pinned.
    ("CD", "4040", "12-stage counter", 0,
     M(10,11), M(1,2,3,4,5,6,7,9,12,13,14,15), None, False, [
         SET(M(10,11), M(11)),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         SET(M(11), M()),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(9)),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(7)),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(7,9)),
         PULSE(10, 1),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(6)),
         PULSE(10, 4),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(5)),
         PULSE(10, 8),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M(3)),
         SET(M(11), M(11)),
         EXP(M(1,2,3,4,5,6,7,9,12,13,14,15), M()),
         SET(M(11), M()),
     ]),
    # CD4021B 8-bit PISO, ASYNCHRONOUS parallel load (level).
    ("CD", "4021", "8-bit PISO shift reg", 0,
     M(1,4,5,6,7,9,10,11,13,14,15), M(2,3,12), None, False, [
         SET(M(1,4,5,6,7,9,10,11,13,14,15), M(9)),
         SET(M(1,4,5,7,14), M(1,4,5,7,14)),
         EXP(M(2,3,12), M(2,3)),
         SET(M(9), M()),
         PULSE(10, 1),
         EXP(M(2,3,12), M(12)),
         PULSE(10, 1),
         EXP(M(2,3,12), M(2,3)),
         SET(M(9), M(9)),
         SET(M(1), M()),
         EXP(M(2,3,12), M(2)),
         SET(M(9), M()),
     ]),
    # CD4014B: same pinout as CD4021B but the parallel load is
    # SYNCHRONOUS — the pair cross-rejects on the load timing.
    ("CD", "4014", "8-bit PISO, sync load", 0,
     M(1,4,5,6,7,9,10,11,13,14,15), M(2,3,12), None, False, [
         SET(M(1,4,5,6,7,9,10,11,13,14,15), M()),
         PULSE(10, 8),
         EXP(M(2,3,12), M()),
         SET(M(9), M(9)),
         SET(M(1,4,5,7,14), M(1,4,5,7,14)),
         EXP(M(2,3,12), M()),
         PULSE(10, 1),
         EXP(M(2,3,12), M(2,3)),
         SET(M(9), M()),
         PULSE(10, 1),
         EXP(M(2,3,12), M(12)),
         PULSE(10, 1),
         EXP(M(2,3,12), M(2,3)),
     ]),
    # CD4026B decade counter + 7-segment decoder (common
    # cathode). DE gates the segments but not CO or the ungated
    # c-segment (pin 14).
    ("CD", "4026", "counter + 7seg dec", 0,
     M(1,2,3,15), M(4,5,6,7,9,10,11,12,13,14), None, False, [
         SET(M(1,2,3,15), M(3,15)),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,9,10,11,12,13,14)),
         SET(M(15), M()),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,7,9,10,11,12)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,7,9,10,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,7,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,6,7,9,10,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,6,7,9,10,11,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,10,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,6,7,9,10,11,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,6,7,9,10,12,13,14)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,9,10,11,12,13,14)),
         SET(M(3), M()),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(5,14)),
         SET(M(3), M(3)),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,9,10,11,12,13,14)),
         SET(M(2), M(2)),
         PULSE(1, 2),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,9,10,11,12,13,14)),
         SET(M(2), M()),
         PULSE(1, 3),
         SET(M(15), M(15)),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(4,5,6,9,10,11,12,13,14)),
         SET(M(15), M()),
     ]),
    # CD4033B: 4026 core + ripple blanking (RBI/RBO) + lamp test.
    ("CD", "4033", "counter 7seg + RBI", 0,
     M(1,2,3,14,15), M(4,5,6,7,9,10,11,12,13), None, False, [
         SET(M(1,2,3,14,15), M(3,15)),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,6,9,10,11,12,13)),
         SET(M(15), M()),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,12,13)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,7,9,10,11,12)),
         PULSE(1, 2),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,6,7,12,13)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,6,7,9,10,13)),
         SET(M(15), M(15)),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,6,9,10,11,12,13)),
         SET(M(15), M()),
         SET(M(3), M()),
         EXP(M(4,5,6,7,9,10,11,12,13), M(5)),
         SET(M(3), M(3)),
         EXP(M(4,5,6,7,9,10,11,12,13), M(4,5,6,9,10,11,12,13)),
         SET(M(3), M()),
         SET(M(14), M(14)),
         EXP(M(5,6,7,9,10,11,12,13), M(5,6,7,9,10,11,12,13)),
         SET(M(14), M()),
         EXP(M(5,6,7,9,10,11,12,13), M(5)),
     ]),
    # CD4029B presettable up/down counter (binary/decade).
    # Pin 9 is the mode select — holding it HIGH for the binary
    # count is also what rejects the CD4510/CD4516 (pin 9 = RESET
    # there). /CO is asserted (LOW) at terminal count while
    # CARRY IN is LOW.
    ("CD", "4029", "preset up/down counter", 0,
     M(1,3,4,5,9,10,12,13,15), M(2,6,7,11,14), (6,11,14,2), False, [
         SET(M(1,3,4,5,9,10,12,13,15), M(9,10)),
         SET(M(1), M(1)),
         EXP(M(2,6,7,11,14), M(7)),
         SET(M(1), M()),
         CNT(15, 0, 16, 16),
         SET(M(4,12,13,3), M(4,13)),
         SET(M(1), M(1)),
         EXP(M(2,6,7,11,14), M(6,7,14)),
         SET(M(1), M()),
         SET(M(9), M()),
         SET(M(4,12,13,3), M()),
         SET(M(1), M(1)),
         EXP(M(2,6,7,11,14), M(7)),
         SET(M(1), M()),
         PULSE(15, 9),
         EXP(M(2,6,7,11,14), M(2,6)),
         PULSE(15, 1),
         EXP(M(2,6,7,11,14), M(7)),
         SET(M(10), M()),
         PULSE(15, 1),
         EXP(M(2,6,7,11,14), M(2,6,7)),
         PULSE(15, 1),
         EXP(M(2,6,7,11,14), M(2,7)),
         SET(M(5), M(5)),
         PULSE(15, 2),
         EXP(M(2,6,7,11,14), M(2,7)),
         SET(M(5), M()),
     ]),
    # CD4510B presettable BCD up/down counter. Pin 7 (CARRY OUT)
    # is in the output mask but never asserted: the datasheet's
    # cascade polarity note is not vector-proven here.
    ("CD", "4510", "preset BCD up/down", 0,
     M(1,3,4,5,9,10,12,13,15), M(2,6,7,11,14), (6,11,14,2), False, [
         SET(M(1,3,4,5,9,10,12,13,15), M(9,10)),
         EXP(M(2,6,11,14), M()),
         SET(M(9), M()),
         CNT(15, 0, 10, 10),
         SET(M(4,12,13,3), M(4,13)),
         SET(M(1), M(1)),
         EXP(M(2,6,11,14), M(6,14)),
         SET(M(1), M()),
         SET(M(9), M(9)),
         EXP(M(2,6,11,14), M()),
         SET(M(9), M()),
         SET(M(10), M()),
         PULSE(15, 1),
         EXP(M(2,6,11,14), M(2,6)),
         PULSE(15, 1),
         EXP(M(2,6,11,14), M(2)),
         SET(M(5), M(5)),
         PULSE(15, 2),
         EXP(M(2,6,11,14), M(2)),
         SET(M(5), M()),
     ]),
    # CD4516B: binary sibling of the CD4510B.
    ("CD", "4516", "preset binary up/down", 0,
     M(1,3,4,5,9,10,12,13,15), M(2,6,7,11,14), (6,11,14,2), False, [
         SET(M(1,3,4,5,9,10,12,13,15), M(9,10)),
         EXP(M(2,6,11,14), M()),
         SET(M(9), M()),
         CNT(15, 0, 16, 16),
         SET(M(4,12,13,3), M(4,13)),
         SET(M(1), M(1)),
         EXP(M(2,6,11,14), M(6,14)),
         SET(M(1), M()),
         SET(M(9), M(9)),
         EXP(M(2,6,11,14), M()),
         SET(M(9), M()),
         SET(M(10), M()),
         PULSE(15, 1),
         EXP(M(2,6,11,14), M(2,6,11,14)),
         PULSE(15, 1),
         EXP(M(2,6,11,14), M(2,11,14)),
         SET(M(5), M(5)),
         PULSE(15, 2),
         EXP(M(2,6,11,14), M(2,11,14)),
         SET(M(5), M()),
     ]),
    # CD4518B dual BCD counter (clock on rising CLK with ENABLE
    # HIGH, or on falling ENABLE with CLK HIGH).
    ("CD", "4518", "2X BCD counter", 0,
     M(1,2,3,9,10,15), M(4,5,6,7,11,12,13,14), None, False, [
         SET(M(1,2,3,9,10,15), M(3,15)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(3,15), M()),
         SET(M(2), M(2)),
         PULSE(1, 9),
         EXP(M(4,5,6,7,11,12,13,14), M(4,7)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(2), M()),
         PULSE(1, 2),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(1), M(1)),
         PULSE(2, 3),
         EXP(M(4,5,6,7,11,12,13,14), M(4,5)),
         SET(M(3), M(3)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(3), M()),
         SET(M(1), M()),
         SET(M(2), M()),
         SET(M(10), M(10)),
         PULSE(9, 5),
         EXP(M(4,5,6,7,11,12,13,14), M(11,13)),
         SET(M(15), M(15)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(15), M()),
     ]),
    # CD4520B: binary sibling of the CD4518B.
    ("CD", "4520", "2X binary counter", 0,
     M(1,2,3,9,10,15), M(4,5,6,7,11,12,13,14), None, False, [
         SET(M(1,2,3,9,10,15), M(3,15)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(3,15), M()),
         SET(M(2), M(2)),
         PULSE(1, 9),
         EXP(M(4,5,6,7,11,12,13,14), M(4,7)),
         PULSE(1, 1),
         EXP(M(4,5,6,7,11,12,13,14), M(5,7)),
         SET(M(2), M()),
         PULSE(1, 2),
         EXP(M(4,5,6,7,11,12,13,14), M(5,7)),
         SET(M(1), M(1)),
         PULSE(2, 3),
         EXP(M(4,5,6,7,11,12,13,14), M(4,6,7)),
         SET(M(3), M(3)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(3), M()),
         SET(M(1), M()),
         SET(M(2), M()),
         SET(M(10), M(10)),
         PULSE(9, 5),
         EXP(M(4,5,6,7,11,12,13,14), M(11,13)),
         SET(M(15), M(15)),
         EXP(M(4,5,6,7,11,12,13,14), M()),
         SET(M(15), M()),
     ]),
    # CD4042B quad level-sensitive D latch, common CLOCK and
    # POLARITY: transparent while CLOCK == POLARITY.
    ("CD", "4042", "4X D latch", 0,
     M(4,5,6,7,13,14), M(1,2,3,9,10,11,12,15), None, False, [
         SET(M(4,5,6,7,13,14), M()),
         EXP(M(1,2,3,9,10,11,12,15), M(3,9,12,15)),
         SET(M(4,7,13,14), M(4,13)),
         EXP(M(1,2,3,9,10,11,12,15), M(2,9,11,15)),
         SET(M(4), M()),
         EXP(M(1,2,3,9,10,11,12,15), M(3,9,11,15)),
         SET(M(5), M(5)),
         SET(M(4,7,13,14), M(4,7,13,14)),
         EXP(M(1,2,3,9,10,11,12,15), M(3,9,11,15)),
         SET(M(6), M(6)),
         EXP(M(1,2,3,9,10,11,12,15), M(1,2,10,11)),
         SET(M(5), M()),
         SET(M(4,7,13,14), M()),
         EXP(M(1,2,3,9,10,11,12,15), M(1,2,10,11)),
         SET(M(6), M()),
         EXP(M(1,2,3,9,10,11,12,15), M(3,9,12,15)),
     ]),
    # CD4043B quad NOR R/S latch, tri-state outputs, common
    # ENABLE (HIGH drives). R dominates at S=R=1 (not asserted).
    ("CD", "4043", "4X SR latch tri act-H", 0,
     M(3,4,5,6,7,11,12,14,15), M(1,2,9,10), None, True, [
         SET(M(3,4,5,6,7,11,12,14,15), M(3,5,7,11,15)),
         EXP(M(1,2,9,10), M()),
         SET(M(3,7,11,15), M()),
         SET(M(4), M(4)),
         EXP(M(1,2,9,10), M(2)),
         SET(M(4), M()),
         EXP(M(1,2,9,10), M(2)),
         SET(M(6), M(6)),
         EXP(M(1,2,9,10), M(2,9)),
         SET(M(6), M()),
         SET(M(7), M(7)),
         EXP(M(1,2,9,10), M(2)),
         SET(M(7), M()),
         SET(M(5), M()),
         EXPZ(M(1,2,9,10)),
         SET(M(12), M(12)),
         SET(M(5), M(5)),
         EXP(M(1,2,9,10), M(2,10)),
         SET(M(12), M()),
         SET(M(11), M(11)),
         EXP(M(1,2,9,10), M(2)),
         SET(M(11), M()),
         SET(M(14), M(14)),
         EXP(M(1,2,9,10), M(1,2)),
         SET(M(14), M()),
         SET(M(15), M(15)),
         EXP(M(1,2,9,10), M(2)),
         SET(M(15), M()),
     ]),
    # CD4044B quad NAND R/S latch (active-LOW S/R), tri-state.
    ("CD", "4044", "4X SR latch tri act-L", 0,
     M(3,4,5,6,7,11,12,14,15), M(1,9,10,13), None, True, [
         SET(M(3,4,5,6,7,11,12,14,15), M(5)),
         EXP(M(1,9,10,13), M()),
         SET(M(3,7,11,15), M(3,7,11,15)),
         SET(M(4,6,12,14), M(4,6,12,14)),
         SET(M(3), M()),
         EXP(M(1,9,10,13), M(13)),
         SET(M(3), M(3)),
         EXP(M(1,9,10,13), M(13)),
         SET(M(4), M()),
         EXP(M(1,9,10,13), M()),
         SET(M(4), M(4)),
         SET(M(7), M()),
         EXP(M(1,9,10,13), M(9)),
         SET(M(7), M(7)),
         SET(M(6), M()),
         EXP(M(1,9,10,13), M()),
         SET(M(6), M(6)),
         SET(M(5), M()),
         EXPZ(M(1,9,10,13)),
         SET(M(11), M()),
         SET(M(5), M(5)),
         EXP(M(1,9,10,13), M(10)),
         SET(M(11), M(11)),
         SET(M(12), M()),
         EXP(M(1,9,10,13), M()),
         SET(M(12), M(12)),
         SET(M(15), M()),
         EXP(M(1,9,10,13), M(1)),
         SET(M(15), M(15)),
         SET(M(14), M()),
         EXP(M(1,9,10,13), M()),
         SET(M(14), M(14)),
     ]),
    # CD4094B 8-bit shift + storage latch, tri-state parallel
    # outputs; QS (pin 9) is the rising-edge serial output and
    # Q'S (pin 10) the falling-edge one — after a full pulse
    # both equal stage 8.
    ("CD", "4094", "shift + latch, tri", 0,
     M(1,2,3,15), M(4,5,6,7,9,10,11,12,13,14), None, True, [
         SET(M(1,2,3,15), M(1,15)),
         PULSE(3, 8),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M()),
         SET(M(2), M(2)),
         PULSE(3, 1),
         SET(M(2), M()),
         PULSE(3, 1),
         SET(M(2), M(2)),
         PULSE(3, 1),
         PULSE(3, 1),
         SET(M(2), M()),
         PULSE(3, 1),
         PULSE(3, 1),
         SET(M(2), M(2)),
         PULSE(3, 1),
         SET(M(2), M()),
         PULSE(3, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(5,9,10,11,13,14)),
         SET(M(1), M()),
         SET(M(2), M(2)),
         PULSE(3, 1),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(5,11,13,14)),
         SET(M(15), M()),
         EXPZ(M(4,5,6,7,11,12,13,14)),
         EXP(M(9,10), M()),
         SET(M(15), M(15)),
         EXP(M(4,5,6,7,9,10,11,12,13,14), M(5,11,13,14)),
     ]),
    # CD4502B strobed hex inverter, tri-state: OUTPUT DISABLE
    # (pin 4) wins over INHIBIT (pin 12, forces LOW) over NOT D.
    ("CD", "4502", "6X inverter, strobed", 0,
     M(1,3,4,6,10,12,13,15), M(2,5,7,9,11,14), None, True, [
         SET(M(1,3,4,6,10,12,13,15), M(4)),
         EXPZ(M(2,5,7,9,11,14)),
         SET(M(4), M()),
         SET(M(12), M(12)),
         EXP(M(2,5,7,9,11,14), M()),
         SET(M(12), M()),
         SET(M(1,3,6,10,13,15), M(3,10,15)),
         EXP(M(2,5,7,9,11,14), M(2,7,11)),
         SET(M(1,3,6,10,13,15), M(1,6,13)),
         EXP(M(2,5,7,9,11,14), M(5,9,14)),
         SET(M(4), M(4)),
         EXPZ(M(2,5,7,9,11,14)),
     ]),
    # ==== Batch B-74 (catalogue completion, class (b) 74) ====
    # 03 — quad 2-input NAND, OPEN-DRAIN outputs, standard quad
    # layout (Nexperia 74HC03: function table L,L->Z / L,H->Z /
    # H,L->Z / H,H->L). The 74HC38 is the same pinout and
    # function (open-drain NAND buffer), so it folds into this
    # entry's label.
    od_gate_entry("PART", "03", "4X NAND, open-drain", 1,
                  [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)],
                  lambda b: 0 if all(b) else 1),
    # 05 — hex inverter, OPEN-DRAIN outputs, 04 layout
    # (74HC05: Y = NOT A, released when A is LOW).
    od_gate_entry("PART", "05", "6X inverter, open-drain", 1,
                  [((1,), 2), ((3,), 4), ((5,), 6), ((9,), 8),
                   ((11,), 10), ((13,), 12)],
                  lambda b: 1 - b[0]),
    # 09 — quad 2-input AND, OPEN-DRAIN outputs, quad layout.
    od_gate_entry("PART", "09", "4X AND gates, open-drain", 1,
                  [((1, 2), 3), ((4, 5), 6), ((9, 10), 8), ((12, 13), 11)],
                  lambda b: 1 if all(b) else 0),
    # 33 — quad 2-input NOR, OPEN-DRAIN outputs, 02 layout.
    od_gate_entry("PART", "33", "4X NOR gates, open-drain", 1,
                  [((2, 3), 1), ((5, 6), 4), ((8, 9), 10), ((11, 12), 13)],
                  lambda b: 0 if any(b) else 1),
    # 266 — quad 2-input XNOR, OPEN-DRAIN outputs. Note the
    # pinout is NOT the quad-gate layout: the 266 uses the
    # rotated arrangement (2Y=4 with 2A=5,2B=6; 3A=8,3B=9,
    # 3Y=10) shared with the CD4077. (The 266 is the
    # open-collector XNOR in every family; the push-pull XNOR
    # is the 7266. A push-pull part would fail the EXPZ
    # checks closed — no name — the accepted 156/47
    # trade-off.)
    od_gate_entry("PART", "266", "4X XNOR gates, open-drain", 1,
                  [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
                  lambda b: 1 - (b[0] ^ b[1])),
    # 260 — dual 5-input NOR, DIP-14 (catalogue pin list;
    # LS-only in practice — no HC260 datasheet exists).
    # Reduced combos: all-0, each single input, all-1.
    gate_entry("PART", "260", "2X 5-in NOR gates", 1,
               [((1, 2, 3, 12, 13), 5), ((4, 8, 9, 10, 11), 6)],
               lambda b: 0 if any(b) else 1,
               combos=[0, 1, 2, 4, 8, 16, 31]),
    # 137 — 3-to-8 decoder with address latch (Nexperia 74HC137):
    # A0=1 A1=2 A2=3 LE=4 (transparent while LOW) /E1=5 E2=6;
    # outputs active LOW, all HIGH while disabled.
    ("PART", "137", "3-to-8 dec + latch", 0,
     M(1,2,3,4,5,6), M(7,9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6), M(5)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14)),
         SET(M(1,2,3,4,5,6), M(1,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,15)),
         SET(M(1,2,3,4,5,6), M(2,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,14,15)),
         SET(M(1,2,3,4,5,6), M(1,2,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,13,14,15)),
         SET(M(1,2,3,4,5,6), M(3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(1,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(2,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(1,2,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(4), M(4)),
         EXP(M(7,9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(1,2,4,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(1,3,4,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(9,10,11,12,13,14,15)),
         SET(M(1,2,3,4,5,6), M(5)),
         EXP(M(7,9,10,11,12,13,14,15), M(7,9,10,11,12,13,14,15)),
     ]),
    # 147 — 10-to-4 priority encoder (Philips/ST/TI): inputs
    # active LOW, 9 highest priority; input value->pin
    # 1:11 2:12 3:13 4:1 5:2 6:3 7:4 8:5 9:10; outputs
    # Y0=9 Y1=7 Y2=6 Y3=14, active LOW (code = NOT value).
    ("PART", "147", "priority encoder", 0,
     M(1,2,3,4,5,10,11,12,13), M(6,7,9,14), None, False, [
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(6,7,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,10,12,13)),
         EXP(M(6,7,9,14), M(6,7,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,10,11,13)),
         EXP(M(6,7,9,14), M(6,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,10,11,12)),
         EXP(M(6,7,9,14), M(6,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(2,3,4,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(7,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,3,4,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(7,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,4,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,10,11,12,13)),
         EXP(M(6,7,9,14), M(6,7,9)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,11,12,13)),
         EXP(M(6,7,9,14), M(6,7)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,11,12)),
         EXP(M(6,7,9,14), M(6,7)),
         SET(M(1,2,3,4,5,10,11,12,13), M(2,3,5,10,11,12,13)),
         EXP(M(6,7,9,14), M(14)),
     ]),
    # 148 — 8-to-3 priority encoder with EI/EO/GS (TI SN74HC148):
    # I0=10 I1=11 I2=12 I3=13 I4=1 I5=2 I6=3 I7=4 (active LOW,
    # I7 highest), /EI=5; A2=6 A1=7 A0=9 (active LOW), /GS=14,
    # /EO=15.
    ("PART", "148", "priority encoder EI", 0,
     M(1,2,3,4,5,10,11,12,13), M(6,7,9,14,15), None, False, [
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,5,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(6,7,9,14,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(6,7,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,11,12,13)),
         EXP(M(6,7,9,14,15), M(6,7,9,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,10,12,13)),
         EXP(M(6,7,9,14,15), M(6,7,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,10,11,13)),
         EXP(M(6,7,9,14,15), M(6,9,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,4,10,11,12)),
         EXP(M(6,7,9,14,15), M(6,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(2,3,4,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(7,9,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,3,4,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(7,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,4,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(9,15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,10,11,12,13)),
         EXP(M(6,7,9,14,15), M(15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,2,3,10,11,13)),
         EXP(M(6,7,9,14,15), M(15)),
     ]),
    # 182 — look-ahead carry generator (Philips 74HC/HCT182;
    # CD40182B is the identical part — same pinout and function
    # — and folds into the label). /G0=3 /G1=1 /G2=14 /G3=5,
    # /P0=4 /P1=2 /P2=15 /P3=6, Cn=13; /P=7 /G=10 Cn+x=12
    # Cn+y=11 Cn+z=9. Targeted combos: every product term of
    # the carry equations is exercised (exhaustive 512 combos
    # would overflow the pair table).
    ("PART", "182", "look-ahead carry", 0,
     M(1,2,3,4,5,6,13,14,15), M(7,9,10,11,12), None, False, [
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,5,6,14,15)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,5,6,13,14,15)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,5,14)),
         EXP(M(7,9,10,11,12), M(10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,5,13,14)),
         EXP(M(7,9,10,11,12), M(9,10,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,4,5,6,14,15)),
         EXP(M(7,9,10,11,12), M(7,10,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,3,4,5,6,14,15)),
         EXP(M(7,9,10,11,12), M(7,10,11)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,5,6,15)),
         EXP(M(7,9,10,11,12), M(7,9,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,6,14,15)),
         EXP(M(7,9,10,11,12), M(7)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,4,6,15)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,5,6,14,15)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,4,5,6,14,15)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,5,6,14)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,3,4,5,14,15)),
         EXP(M(7,9,10,11,12), M(7,10)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,4,5,14)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,4,5,14)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,4,5,15)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M()),
         EXP(M(7,9,10,11,12), M(9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,4,5,15)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,3,6,13,14)),
         EXP(M(7,9,10,11,12), M(7,9,11,12)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,6,14)),
         EXP(M(7,9,10,11,12), M(7)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,3,5,15)),
         EXP(M(7,9,10,11,12), M(7,9)),
         SET(M(1,2,3,4,5,6,13,14,15), M(2,3,5,14)),
         EXP(M(7,9,10,11,12), M(7,9,11)),
         SET(M(1,2,3,4,5,6,13,14,15), M(1,2,4,5,6,13,14,15)),
         EXP(M(7,9,10,11,12), M(7,10,12)),
     ]),
    # 238 — 3-to-8 decoder, outputs active HIGH, 138 pinout
    # (Philips 74HC238): enabled iff /E1=0, /E2=0, E3=1.
    ("PART", "238", "3-to-8 dec, act-H", 0,
     M(1,2,3,4,5,6), M(7,9,10,11,12,13,14,15), None, False, [
         SET(M(1,2,3,4,5,6), M(4,6)),
         EXP(M(7,9,10,11,12,13,14,15), M()),
         SET(M(1,2,3,4,5,6), M(5,6)),
         EXP(M(7,9,10,11,12,13,14,15), M()),
         SET(M(1,2,3,4,5,6), M()),
         EXP(M(7,9,10,11,12,13,14,15), M()),
         SET(M(1,2,3,4,5,6), M(6)),
         EXP(M(7,9,10,11,12,13,14,15), M(15)),
         SET(M(1,2,3,4,5,6), M(1,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(14)),
         SET(M(1,2,3,4,5,6), M(2,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(13)),
         SET(M(1,2,3,4,5,6), M(1,2,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(12)),
         SET(M(1,2,3,4,5,6), M(3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(11)),
         SET(M(1,2,3,4,5,6), M(1,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(10)),
         SET(M(1,2,3,4,5,6), M(2,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(9)),
         SET(M(1,2,3,4,5,6), M(1,2,3,6)),
         EXP(M(7,9,10,11,12,13,14,15), M(7)),
     ]),
    # 259 — 8-bit addressable latch (Nexperia 74HC259):
    # A0=1 A1=2 A2=3, Q0..Q7 = 4,5,6,7,9,10,11,12, D=13,
    # /LE=14, /MR=15. /MR LOW + LE HIGH resets all; /MR LOW +
    # /LE LOW is demux mode (addressed follows D, others LOW).
    ("PART", "259", "8-bit addressable latch", 0,
     M(1,2,3,13,14,15), M(4,5,6,7,9,10,11,12), None, False, [
         SET(M(1,2,3,13,14,15), M()),
         EXP(M(4,5,6,7,9,10,11,12), M()),
         SET(M(1,2,3,13,14,15), M(2,13,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(6)),
         SET(M(1,2,3,13,14,15), M(2,15)),
         EXP(M(4,5,6,7,9,10,11,12), M()),
         SET(M(1,2,3,13,14,15), M(2,13,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(6)),
         SET(M(14), M(14)),
         SET(M(1,2,3,13,14,15), M(2,14,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(6)),
         SET(M(1,2,3,13,14,15), M(1,3,13,15)),
         EXP(M(4,5,6,7,9,10,11,12), M(6,10)),
         SET(M(1,2,3,13,14,15), M(1,13)),
         EXP(M(4,5,6,7,9,10,11,12), M(5)),
         SET(M(1,2,3,13,14,15), M(1)),
         EXP(M(4,5,6,7,9,10,11,12), M()),
     ]),
    # 375 — quad D latch with Q and /Q (Hitachi HD74HC375):
    # D = 1,7,9,15; Q = 3,5,11,13; /Q = 2,6,10,14; G12=4,
    # G34=12, enables active HIGH (transparent while HIGH).
    ("PART", "375", "4X D latch, dual out", 0,
     M(1,4,7,9,12,15), M(2,3,5,6,10,11,13,14), None, False, [
         SET(M(1,4,7,9,12,15), M(1,4,9,12)),
         EXP(M(2,3,5,6,10,11,13,14), M(3,6,11,14)),
         SET(M(1,4,7,9,12,15), M(4,7,12,15)),
         EXP(M(2,3,5,6,10,11,13,14), M(2,5,10,13)),
         SET(M(9,15), M(9,15)),
         SET(M(4), M()),
         EXP(M(2,3,5,6,10,11,13,14), M(2,5,11,13)),
         SET(M(12), M()),
         SET(M(4), M(4)),
         SET(M(1,7), M(1)),
         EXP(M(2,3,5,6,10,11,13,14), M(3,6,11,13)),
         SET(M(4,12), M()),
         SET(M(1,7,9,15), M()),
         EXP(M(2,3,5,6,10,11,13,14), M(3,6,11,13)),
     ]),
    # 378 — hex D flip-flop, common clock + active-LOW enable
    # (74HC378): /E=1, D = 3,4,6,11,13,14, CLK=9 (rising),
    # Q = 2,5,7,10,12,15.
    ("PART", "378", "6X D FF, enable", 0,
     M(1,3,4,6,9,11,13,14), M(2,5,7,10,12,15), None, False, [
         SET(M(1,3,4,6,9,11,13,14), M(3,6,13)),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M(2,7,12)),
         SET(M(1,3,4,6,9,11,13,14), M(1,4,11,14)),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M(2,7,12)),
         SET(M(1,3,4,6,9,11,13,14), M(4,11,14)),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M(5,10,15)),
         SET(M(1,3,4,6,9,11,13,14), M()),
         PULSE(9, 1),
         EXP(M(2,5,7,10,12,15), M()),
     ]),
    # 379 — quad D flip-flop with Q and /Q, common clock +
    # active-LOW enable (74HC379): /E=1, D = 4,5,12,13,
    # CLK=9 (rising), Q = 2,7,10,15, /Q = 3,6,11,14.
    ("PART", "379", "4X D FF, dual out", 0,
     M(1,4,5,9,12,13), M(2,3,6,7,10,11,14,15), None, False, [
         SET(M(1,4,5,9,12,13), M(4,12)),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(2,6,10,14)),
         SET(M(1,4,5,9,12,13), M(1,5,13)),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(2,6,10,14)),
         SET(M(1,4,5,9,12,13), M(5,13)),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(3,7,11,15)),
         SET(M(1,4,5,9,12,13), M()),
         PULSE(9, 1),
         EXP(M(2,3,6,7,10,11,14,15), M(3,6,11,14)),
     ]),
    # 399 — quad 2-input mux register (TI SN74LS399; LS-only
    # in practice): S=1 selects source 1 (pins 3,6,11,14) when
    # LOW, source 2 (pins 4,5,12,13) when HIGH; CLK=9 rising;
    # Q = 2,7,10,15.
    ("PART", "399", "4X mux register", 0,
     M(1,3,4,5,6,9,11,12,13,14), M(2,7,10,15), None, False, [
         SET(M(1,3,4,5,6,9,11,12,13,14), M(3,11)),
         PULSE(9, 1),
         EXP(M(2,7,10,15), M(2,10)),
         SET(M(1,3,4,5,6,9,11,12,13,14), M(1,5,13)),
         PULSE(9, 1),
         EXP(M(2,7,10,15), M(7,15)),
         SET(M(1,3,4,5,6,9,11,12,13,14), M(1,4,5,12,13)),
         EXP(M(2,7,10,15), M(7,15)),
         SET(M(1,3,4,5,6,9,11,12,13,14), M()),
         PULSE(9, 1),
         EXP(M(2,7,10,15), M()),
     ]),
    # ==== Batch B-74 (sequential) ====
    # 107 — dual JK flip-flop, falling edge, async reset
    # (Nexperia 74HC107): FF1 J=1 K=4 CP=12 /R=13 Q=3 /Q=2;
    # FF2 J=8 K=11 CP=9 /R=10 Q=5 /Q=6.
    ("PART", "107", "2X JK flip-flop", 1,
     M(1,4,8,9,10,11,12,13), M(2,3,5,6), None, False, [
         SET(M(1,4,8,9,10,11,12,13), M(9,10,12,13)),
         SET(M(13), M()),
         EXP(M(2,3), M(2)),
         SET(M(13), M(13)),
         SET(M(10), M()),
         EXP(M(5,6), M(6)),
         SET(M(10), M(10)),
         SET(M(1,4,8,9,10,11,12,13), M(1,9,10,12,13)),
         PULSE(12, 1),
         EXP(M(2,3), M(3)),
         SET(M(1,4,8,9,10,11,12,13), M(4,9,10,12,13)),
         PULSE(12, 1),
         EXP(M(2,3), M(2)),
         SET(M(1,4,8,9,10,11,12,13), M(1,4,9,10,12,13)),
         PULSE(12, 1),
         EXP(M(2,3), M(3)),
         PULSE(12, 1),
         EXP(M(2,3), M(2)),
         SET(M(1,4,8,9,10,11,12,13), M(8,9,10,12,13)),
         PULSE(9, 1),
         EXP(M(5,6), M(5)),
         SET(M(1,4,8,9,10,11,12,13), M(9,10,11,12,13)),
         PULSE(9, 1),
         EXP(M(5,6), M(6)),
         SET(M(1,4,8,9,10,11,12,13), M(8,9,10,11,12,13)),
         PULSE(9, 1),
         EXP(M(5,6), M(5)),
     ]),
    # 109 — dual J-/K flip-flop (the K pin is inverted),
    # rising edge, async /SD and /RD (both LOW -> Q = /Q = 1)
    # (Nexperia 74HC109): FF1 /RD=1 J=2 /K=3 CP=4 /SD=5
    # Q=6 /Q=7; FF2 /RD=15 J=14 /K=13 CP=12 /SD=11 Q=10 /Q=9.
    # (J, /K) at CP rising: (0,0)->0, (0,1)->hold,
    # (1,0)->toggle, (1,1)->1.
    ("PART", "109", "2X J-/K flip-flop", 0,
     M(1,2,3,4,5,11,12,13,14,15), M(6,7,9,10), None, False, [
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,11,13,15)),
         EXP(M(6,7), M(6)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(5,11,13,15)),
         EXP(M(6,7), M(7)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(11,13,15)),
         EXP(M(6,7), M(6,7)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,2,3,5,11,13,15)),
         PULSE(4, 1),
         EXP(M(6,7), M(6)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11,13,15)),
         PULSE(4, 1),
         EXP(M(6,7), M(6)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,2,5,11,13,15)),
         PULSE(4, 1),
         EXP(M(6,7), M(7)),
         PULSE(4, 1),
         EXP(M(6,7), M(6)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,5,11,13,15)),
         PULSE(4, 1),
         EXP(M(6,7), M(7)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,15)),
         EXP(M(9,10), M(10)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11)),
         EXP(M(9,10), M(9)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5)),
         EXP(M(9,10), M(9,10)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11,13,14,15)),
         PULSE(12, 1),
         EXP(M(9,10), M(10)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11,13,15)),
         PULSE(12, 1),
         EXP(M(9,10), M(10)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11,14,15)),
         PULSE(12, 1),
         EXP(M(9,10), M(9)),
         SET(M(1,2,3,4,5,11,12,13,14,15), M(1,3,5,11,15)),
         PULSE(12, 1),
         EXP(M(9,10), M(9)),
     ]),
    # 113 — dual JK flip-flop, falling edge, async preset only
    # (ST 74HC113): FF1 CK=1 K=2 J=3 /PR=4 Q=5 /Q=6;
    # FF2 CK=13 K=12 J=11 /PR=10 Q=9 /Q=8.
    ("PART", "113", "2X JK, preset", 1,
     M(1,2,3,4,10,11,12,13), M(5,6,8,9), None, False, [
         SET(M(1,2,3,4,10,11,12,13), M(1,10,13)),
         EXP(M(5,6), M(5)),
         SET(M(4), M(4)),
         SET(M(1,2,3,4,10,11,12,13), M(1,4,13)),
         EXP(M(8,9), M(9)),
         SET(M(10), M(10)),
         SET(M(1,2,3,4,10,11,12,13), M(1,2,4,10,13)),
         PULSE(1, 1),
         EXP(M(5,6), M(6)),
         SET(M(1,2,3,4,10,11,12,13), M(1,2,3,4,10,13)),
         PULSE(1, 1),
         EXP(M(5,6), M(5)),
         PULSE(1, 1),
         EXP(M(5,6), M(6)),
         SET(M(1,2,3,4,10,11,12,13), M(1,3,4,10,13)),
         PULSE(1, 1),
         EXP(M(5,6), M(5)),
         SET(M(1,2,3,4,10,11,12,13), M(1,4,10,12,13)),
         PULSE(13, 1),
         EXP(M(8,9), M(8)),
         SET(M(1,2,3,4,10,11,12,13), M(1,4,10,11,12,13)),
         PULSE(13, 1),
         EXP(M(8,9), M(9)),
     ]),
    # 190 — presettable BCD up/down counter: the 191's pinout
    # and vectors at modulus 10 (TI SCHS275E covers both parts
    # in one document; MAX/MIN and /RCO are never asserted, as
    # in the 191 entry).
    ("COUNTER", "190", "counter 190", 0,
     M(1,4,5,9,10,11,14,15), M(2,3,6,7,12,13), (3, 2, 6, 7), False, [
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(14), M(14)),
         SET(M(14), M()),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M()),
         SET(M(1,4,5,9,10,11,14,15), M(4,11)),
         SET(M(1,4,5,9,10,11,14,15), M(11)),
         CNT(14, 0, 10, 20),
         SET(M(1,4,5,9,10,11,14,15), M(4,10,11,15)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,10,11,15)),
         SET(M(11), M()),
         SET(M(11), M(11)),
         EXP(M(2,3,6,7), M(3,6)),
         SET(M(1,4,5,9,10,11,14,15), M(5,10,11,15)),
         PULSE(14, 2),
         EXP(M(2,3,6,7), M(2,3)),
         SET(M(1,4,5,9,10,11,14,15), M(4,5,11)),
     ]),
    # 294 — programmable divider (ST M74HC294): program pins
    # B=1 A=2 (value bits 2 and 1), C=15 (bit 4), D=14 (bit 8);
    # TP=3 is an open-drain test-point mirror of Q and is never
    # asserted; Q=7; CLK1=4 counts on rising edges while
    # CLK2=5 is HIGH; /CLR=11. Program n -> Q divides by 2^n
    # (n = 2..15; 0/1 inhibit). The divisors used (3, 4, 8)
    # sit on single/symmetric program pins, so the vectors do
    # not depend on the A/B pin order. Tri-flagged for TP.
    ("PART", "294", "prog divider", 0,
     M(1,2,4,5,11,14,15), M(3,7), None, True, [
         SET(M(1,2,4,5,11,14,15), M(5)),
         EXP(M(7), M()),
         SET(M(1,2,4,5,11,14,15), M(1,2,5,11)),
         PULSE(4, 4),
         EXP(M(7), M(7)),
         PULSE(4, 4),
         EXP(M(7), M()),
         SET(M(1,2,4,5,11,14,15), M(5,11,15)),
         PULSE(4, 8),
         EXP(M(7), M(7)),
         PULSE(4, 8),
         EXP(M(7), M()),
         SET(M(1,2,4,5,11,14,15), M(5,11,14)),
         PULSE(4, 128),
         EXP(M(7), M(7)),
         PULSE(4, 128),
         EXP(M(7), M()),
         SET(M(1,2,4,5,11,14,15), M(5)),
         EXP(M(7), M()),
     ]),
    # 390 — dual decade counter (ST/TI/Hitachi agree):
    # half 1 CKA=1 CLR=2 QA=3 CKB=4 QB=5 QC=6 QD=7; half 2
    # CKA=15 CLR=14 QA=13 CKB=12 QB=11 QC=10 QD=9. Falling-edge
    # clocks, CLR active HIGH async; each half is /2 (CKA->QA)
    # plus /5 (CKB->QB,QC,QD).
    ("PART", "390", "2X decade counter", 0,
     M(1,2,4,12,14,15), M(3,5,6,7,9,10,11,13), None, False, [
         SET(M(1,2,4,12,14,15), M(2,14)),
         EXP(M(3,5,6,7,9,10,11,13), M()),
         SET(M(1,2,4,12,14,15), M()),
         PULSE(1, 1),
         EXP(M(3,5,6,7), M(3)),
         PULSE(1, 1),
         EXP(M(3,5,6,7), M()),
         PULSE(4, 1),
         EXP(M(5,6,7), M(5)),
         PULSE(4, 1),
         EXP(M(5,6,7), M(6)),
         PULSE(4, 2),
         EXP(M(5,6,7), M(7)),
         PULSE(4, 1),
         EXP(M(5,6,7), M()),
         SET(M(2), M(2)),
         EXP(M(3,5,6,7), M()),
         SET(M(2), M()),
         PULSE(15, 1),
         EXP(M(9,10,11,13), M(13)),
         PULSE(15, 1),
         EXP(M(9,10,11,13), M()),
         PULSE(12, 1),
         EXP(M(9,10,11), M(11)),
         PULSE(12, 1),
         EXP(M(9,10,11), M(10)),
         PULSE(12, 2),
         EXP(M(9,10,11), M(9)),
         PULSE(12, 1),
         EXP(M(9,10,11), M()),
         SET(M(14), M(14)),
         EXP(M(9,10,11,13), M()),
         SET(M(14), M()),
     ]),
    # 590 — 8-bit counter with storage register, tri-state
    # outputs (TI SN74HC590A): /CCLR=10 CCLK=11 /CCKEN=12
    # RCLK=13 /OE=14; QA..QH = 1..7,9; /RCO=15 (LOW iff the
    # counter is 255 while /CCKEN is LOW; /RCO is not
    # tri-stated and is only asserted with /OE LOW).
    ("PART", "590", "8-bit counter + reg", 0,
     M(10,11,12,13,14), M(1,2,3,4,5,6,7,9,15), None, True, [
         SET(M(10,11,12,13,14), M(12,13,14)),
         EXPZ(M(1,2,3,4,5,6,7,9)),
         SET(M(10,11,12,13,14), M(10,12,13,14)),
         SET(M(12), M()),
         PULSE(11, 3),
         PULSE(13, 1),
         SET(M(14), M()),
         EXP(M(1,2,3,4,5,6,7,9,15), M(1,2,15)),
         PULSE(11, 252),
         EXP(M(15), M()),
         PULSE(13, 1),
         EXP(M(1,2,3,4,5,6,7,9,15), M(1,2,3,4,5,6,7,9)),
         PULSE(11, 1),
         EXP(M(15), M(15)),
         SET(M(12), M(12)),
         PULSE(11, 2),
         PULSE(13, 1),
         EXP(M(1,2,3,4,5,6,7,9,15), M(15)),
     ]),
    # 594 — 8-bit shift register with storage register
    # (TI SN74HC594): /SRCLR=10 SRCLK=11 RCLK=12 /RCLR=13
    # SER=14; QA=15 QB=1 QC=2 QD=3 QE=4 QF=5 QG=6 QH=7,
    # QH' (shift-register QH, non-inverted) = 9. /SRCLR clears
    # the shift register only; /RCLR the storage register only.
    ("PART", "594", "SIPO shift + storage", 0,
     M(10,11,12,13,14), M(1,2,3,4,5,6,7,9,15), None, False, [
         SET(M(10,11,12,13,14), M(11,12)),
         EXP(M(1,2,3,4,5,6,7,9,15), M()),
         SET(M(10,11,12,13,14), M(10,12,13,14)),
         PULSE(11, 3),
         EXP(M(9), M()),
         PULSE(12, 1),
         EXP(M(1,2,3,4,5,6,7,9,15), M(1,2,15)),
         SET(M(14), M()),
         PULSE(11, 5),
         EXP(M(9), M(9)),
         EXP(M(1,2,3,4,5,6,7,15), M(1,2,15)),
         PULSE(12, 1),
         EXP(M(1,2,3,4,5,6,7,15), M(5,6,7)),
         SET(M(10), M()),
         EXP(M(9), M()),
         EXP(M(1,2,3,4,5,6,7,15), M(5,6,7)),
         SET(M(13), M()),
         EXP(M(1,2,3,4,5,6,7,9,15), M()),
     ]),
    # 597 — 8-bit storage + shift register, parallel inputs
    # A=15 B=1 C=2 D=3 E=4 F=5 G=6 H=7; QH=9 is the only
    # output; /SRCLR=10 SRCLK=11 RCLK=12 /SRLOAD=13 SER=14.
    # RCLK rising latches A..H into the storage register;
    # /SRLOAD LOW (level) transfers storage -> shift;
    # /SRCLR LOW clears the shift register while /SRLOAD is
    # HIGH (both LOW is never vectored — indeterminate on the
    # real part).
    ("PART", "597", "PISO shift + storage", 0,
     M(1,2,3,4,5,6,7,10,11,12,13,14,15), M(9), None, False, [
         SET(M(1,2,3,4,5,6,7,10,11,12,13,14,15), M(11,12,13)),
         EXP(M(9), M()),
         SET(M(1,2,3,4,5,6,7,10,11,12,13,14,15), M(2,3,6,10,11,12,13,15)),
         PULSE(12, 1),
         SET(M(13), M()),
         EXP(M(9), M()),
         SET(M(13), M(13)),
         PULSE(11, 1),
         EXP(M(9), M(9)),
         PULSE(11, 1),
         EXP(M(9), M()),
         PULSE(11, 1),
         EXP(M(9), M()),
         PULSE(11, 1),
         EXP(M(9), M(9)),
         PULSE(11, 1),
         EXP(M(9), M(9)),
         PULSE(11, 1),
         EXP(M(9), M()),
         PULSE(11, 1),
         EXP(M(9), M(9)),
         SET(M(14), M(14)),
         PULSE(11, 8),
         EXP(M(9), M(9)),
         SET(M(10), M()),
         EXP(M(9), M()),
     ]),
    # 40102 / 40103 — presettable down counters (Philips/ST/
    # Toshiba agree): CP=1 /MR=2 /TE=3, jam P0..P7 =
    # 4,5,6,7,10,11,12,13, /PL=9, /TC=14, /PE=15. /MR LOW sets
    # MAX asynchronously (255 binary / 99 BCD); /PL LOW loads
    # the jam value asynchronously; /PE LOW presets
    # synchronously on the CP rising edge; /TC is LOW at zero
    # count. The split is the modulus: jam 0x10 counts 16 on
    # the binary 40103 but 10 on the BCD 40102 (tens digit 1).
    ("PART", "40102", "down counter, BCD", 0,
     M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(14), None, False, [
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(3,9,15)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(2,3,9,10,15)),
         SET(M(9), M()),
         EXP(M(14), M(14)),
         SET(M(9), M(9)),
         SET(M(3), M()),
         PULSE(1, 9),
         EXP(M(14), M(14)),
         PULSE(1, 1),
         EXP(M(14), M()),
         PULSE(1, 1),
         EXP(M(14), M(14)),
         SET(M(3), M(3)),
         PULSE(1, 3),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(2,4,6,9)),
         PULSE(1, 1),
         SET(M(15), M(15)),
         PULSE(1, 5),
         EXP(M(14), M()),
     ]),
    ("PART", "40103", "down counter, bin", 0,
     M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(14), None, False, [
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(3,9,15)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(2,3,9,10,15)),
         SET(M(9), M()),
         EXP(M(14), M(14)),
         SET(M(9), M(9)),
         SET(M(3), M()),
         PULSE(1, 15),
         EXP(M(14), M(14)),
         PULSE(1, 1),
         EXP(M(14), M()),
         PULSE(1, 1),
         EXP(M(14), M(14)),
         SET(M(3), M(3)),
         PULSE(1, 3),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(2,4,6,9)),
         PULSE(1, 1),
         SET(M(15), M(15)),
         PULSE(1, 5),
         EXP(M(14), M()),
     ]),
    # ---- Batch B-CD (catalogue completion) ----
    # CD4001B quad NOR, CD quad-gate layout (map 1).
    gate_entry("CD", "4001", "4X NOR gates", 1,
               [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)],
               lambda b: 0 if any(b) else 1),
    # CD4002B dual 4-input NOR, CD4012B pinout.
    gate_entry("CD", "4002", "2X 4-in NOR gates", 1,
               [((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
               lambda b: 0 if any(b) else 1),
    # CD4072B dual 4-input OR, CD4012B pinout.
    gate_entry("CD", "4072", "2X 4-in OR gates", 1,
               [((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
               lambda b: 1 if any(b) else 0),
    # CD4073B triple 3-input AND, CD4023B pinout.
    gate_entry("CD", "4073", "3X 3-in AND gates", 1,
               [((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
               lambda b: 1 if all(b) else 0),
    # CD4078B 8-input NOR/OR (NOR out pin 1, OR out pin 13,
    # DIP-14 CD power, map 1).
    ("CD", "4078", "8-in NOR/OR gate", 1,
     M(2,3,4,5,9,10,11,12), M(1,13), None, False, [
         SET(M(2,3,4,5,9,10,11,12), M()),
         EXP(M(1,13), M(1)),
         SET(M(2,3,4,5,9,10,11,12), M(2)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(3)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(4)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(5)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(9)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(10)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(11)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(12)),
         EXP(M(1,13), M(13)),
         SET(M(2,3,4,5,9,10,11,12), M(2,3,4,5,9,10,11,12)),
         EXP(M(1,13), M(13)),
     ]),
    # CD4008B 4-bit full adder (four agreeing sources; A4=1,
    # B3=2, A3=3, B2=4, A2=5, B1=6, A1=7, CIN=9, S1..S4 =
    # 10..13, COUT=14, B4=15).
    ("CD", "4008", "4-bit full adder", 0,
     M(1,2,3,4,5,6,7,9,15), M(10,11,12,13,14), None, False,
     _sum_steps([(0, 0, 0), (1, 1, 0), (15, 1, 0), (15, 15, 0),
                 (15, 15, 1), (5, 3, 0), (9, 7, 1), (8, 8, 0),
                 (10, 5, 1), (0, 0, 1), (3, 12, 0), (7, 9, 0),
                 (6, 4, 1), (12, 3, 0)],
                (7, 5, 3, 1), (6, 4, 2, 15), 9,
                (10, 11, 12, 13), 14, False)),
    # CD4019B quad AND-OR select (D = A.Ka + B.Kb per bit;
    # Renesas CD4019BMS pinout).
    ("CD", "4019", "4X AND-OR select", 0,
     M(1,2,3,4,5,6,7,9,14,15), M(10,11,12,13), None, False, [
         SET(M(1,2,3,4,5,6,7,9,14,15), M(1,2,5,6,9)),
         EXP(M(10,11,12,13), M(10,12)),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(3,4,7,9,15)),
         EXP(M(10,11,12,13), M(11,13)),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(1,2,5,6,14)),
         EXP(M(10,11,12,13), M(11,13)),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(2,4,5,6,7,14,15)),
         EXP(M(10,11,12,13), M(10,11)),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(1,2,3,4,5,6,7,15)),
         EXP(M(10,11,12,13), M()),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(1,2,5,6,9,14)),
         EXP(M(10,11,12,13), M(10,11,12,13)),
         SET(M(1,2,3,4,5,6,7,9,14,15), M(9,14)),
         EXP(M(10,11,12,13), M()),
     ]),
    # CD4022B octal counter/divider (Q0..Q7 = 2,1,3,7,11,4,5,
    # 10; CO = 12, HIGH for counts 0-3; CLK 14 rising, INH 13,
    # RST 15 HIGH).
    ("CD", "4022", "octal counter", 0,
     M(13,14,15), M(1,2,3,4,5,7,10,11,12), None, False, [
         SET(M(13,14,15), M(15)),
         EXP(M(1,2,3,4,5,7,10,11,12), M(2,12)),
         SET(M(15), M()),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(1,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(3,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(7,12)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(11)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(4)),
         PULSE(14, 2),
         EXP(M(1,2,3,4,5,7,10,11,12), M(10)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(2,12)),
         SET(M(13), M(13)),
         PULSE(14, 1),
         EXP(M(1,2,3,4,5,7,10,11,12), M(2,12)),
         SET(M(13), M()),
     ]),
    # CD4024B 7-stage ripple counter, DIP-14 CD power (map 1):
    # CLK 1 falling, RST 2 HIGH; Q1..Q7 = 12,11,9,6,5,3,13.
    ("CD", "4024", "7-stage ripple ctr", 1,
     M(1,2), M(3,5,6,9,11,12,13), None, False, [
         SET(M(1,2), M(2)),
         EXP(M(3,5,6,9,11,12,13), M()),
         SET(M(2), M()),
         PULSE(1, 1),
         EXP(M(3,5,6,9,11,12,13), M(12)),
         PULSE(1, 1),
         EXP(M(3,5,6,9,11,12,13), M(11)),
         PULSE(1, 2),
         EXP(M(3,5,6,9,11,12,13), M(9)),
         PULSE(1, 4),
         EXP(M(3,5,6,9,11,12,13), M(6)),
         PULSE(1, 8),
         EXP(M(3,5,6,9,11,12,13), M(5)),
         PULSE(1, 16),
         EXP(M(3,5,6,9,11,12,13), M(3)),
         PULSE(1, 32),
         EXP(M(3,5,6,9,11,12,13), M(13)),
         SET(M(2), M(2)),
         EXP(M(3,5,6,9,11,12,13), M()),
         SET(M(2), M()),
     ]),
    # CD4027B dual JK, set/reset active HIGH (TI SCHS032D).
    # FF1: S9 R12 J10 K11 CLK13 -> Q15 /Q14; FF2: S7 R4 J6 K5
    # CLK3 -> Q1 /Q2. S and R both HIGH give Q = /Q = HIGH.
    ("CD", "4027", "2X JK flip-flop", 0,
     M(3,4,5,6,7,9,10,11,12,13), M(1,2,14,15), None, False, [
         SET(M(3,4,5,6,7,9,10,11,12,13), M(7,9)),
         EXP(M(1,2,14,15), M(1,15)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(4,12)),
         EXP(M(1,2,14,15), M(2,14)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(4,7,9,12)),
         EXP(M(1,2,14,15), M(1,2,14,15)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(4,12)),
         EXP(M(1,2,14,15), M(2,14)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(5,6,10,11)),
         PULSE(13, 1),
         PULSE(3, 1),
         EXP(M(1,2,14,15), M(1,15)),
         PULSE(13, 1),
         PULSE(3, 1),
         EXP(M(1,2,14,15), M(2,14)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(6,10)),
         PULSE(13, 1),
         PULSE(3, 1),
         EXP(M(1,2,14,15), M(1,15)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(5,11)),
         PULSE(13, 1),
         PULSE(3, 1),
         EXP(M(1,2,14,15), M(2,14)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M(4,12)),
         SET(M(3,4,5,6,7,9,10,11,12,13), M()),
     ]),
    # CD4048B multifunction gate (TI SCHS045): vectors from
    # the datasheet logic diagram (_mfg4048_steps); Kd (pin 2)
    # LOW releases the output -> tri-flag entry.
    ("CD", "4048", "multifunction gate", 0,
     M(2,3,4,5,6,7,9,10,11,12,13,14,15), M(1), None, True,
     _mfg4048_steps()),
    # CD4099B 8-bit addressable latch; CD4724B is the same
    # pinout and function (TI: "CD4724B NOT RECOMMENDED FOR
    # NEW DESIGNS, SEE CD4099B") -> one entry, fold in the
    # label. Q0..Q7 = 9..15,1; RESET 2 HIGH, DATA 3, WRITE
    # DISABLE 4 (write while LOW), A0..A2 = 5,6,7.
    ("CD", "4099", "8-bit latch /4724", 0,
     M(2,3,4,5,6,7), M(1,9,10,11,12,13,14,15), None, False, [
         SET(M(2,3,4,5,6,7), M(2,4)),
         EXP(M(1,9,10,11,12,13,14,15), M()),
         SET(M(2,3,4,5,6,7), M(3,4,5,7)),
         SET(M(4), M()),
         EXP(M(1,9,10,11,12,13,14,15), M(14)),
         SET(M(2,3,4,5,6,7), M(4,5,7)),
         SET(M(4), M()),
         EXP(M(1,9,10,11,12,13,14,15), M()),
         SET(M(2,3,4,5,6,7), M(3,4,5,7)),
         SET(M(4), M()),
         EXP(M(1,9,10,11,12,13,14,15), M(14)),
         SET(M(4), M(4)),
         SET(M(2,3,4,5,6,7), M(4,5,7)),
         EXP(M(1,9,10,11,12,13,14,15), M(14)),
         SET(M(2,3,4,5,6,7), M(2,3,6)),
         EXP(M(1,9,10,11,12,13,14,15), M(11)),
         SET(M(2,3,4,5,6,7), M(2,6)),
         EXP(M(1,9,10,11,12,13,14,15), M()),
         SET(M(2,3,4,5,6,7), M(2,4)),
         EXP(M(1,9,10,11,12,13,14,15), M()),
     ]),
    # CD4512B 8-channel data selector (National TL/F/5993):
    # X0..X7 = 1..7,9; INH 10, A/B/C = 11/12/13, Z = 14,
    # DIS 15 (HIGH releases Z) -> tri-flag entry.
    ("CD", "4512", "8-ch data selector", 0,
     M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(14), None, True, [
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(1)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M()),
         EXP(M(14), M()),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(2,11)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(3,12)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(4,11,12)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(5,13)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(6,11,13)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(7,12,13)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(9,11,12,13)),
         EXP(M(14), M(14)),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(11,12,13)),
         EXP(M(14), M()),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(1,10)),
         EXP(M(14), M()),
         SET(M(1,2,3,4,5,6,7,9,10,11,12,13,15), M(1,15)),
         EXPZ(M(14)),
     ]),
    # CD4522B programmable BCD down counter (TI SCHS079C):
    # Q3=1, P3=2, PE=3, INH=4, P0=5, CLK=6, Q0=7, Q1=9,
    # RES=10, P1=11, "0" out=12, CF=13, P2=14, Q2=15.
    # CF is tied HIGH (single-stage); the wrap out of 0
    # splits BCD (4522 -> 9) from binary (4526 -> 15).
    ("CD", "4522", "down counter, BCD", 0,
     M(2,3,4,5,6,10,11,13,14), M(1,7,9,12,15), None, False, [
         SET(M(2,3,4,5,6,10,11,13,14), M(10,13)),
         EXP(M(1,7,9,12,15), M(12)),
         SET(M(10,13), M(13)),
         SET(M(2,3,4,5,6,10,11,13,14), M(2,3,5,13)),
         EXP(M(1,7,9,12,15), M(1,7)),
         SET(M(3), M()),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(7,9,15)),
         PULSE(6, 2),
         EXP(M(1,7,9,12,15), M(7,15)),
         PULSE(6, 4),
         EXP(M(1,7,9,12,15), M(7)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(12)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1,7)),
         SET(M(4), M(4)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1,7)),
         SET(M(4), M()),
     ]),
    # CD4526B: same pinout, binary modulus (wraps 0 -> 15).
    ("CD", "4526", "down counter, bin", 0,
     M(2,3,4,5,6,10,11,13,14), M(1,7,9,12,15), None, False, [
         SET(M(2,3,4,5,6,10,11,13,14), M(10,13)),
         EXP(M(1,7,9,12,15), M(12)),
         SET(M(10,13), M(13)),
         SET(M(2,3,4,5,6,10,11,13,14), M(2,3,5,13)),
         EXP(M(1,7,9,12,15), M(1,7)),
         SET(M(3), M()),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(7,9,15)),
         PULSE(6, 2),
         EXP(M(1,7,9,12,15), M(7,15)),
         PULSE(6, 4),
         EXP(M(1,7,9,12,15), M(7)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(12)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1,7,9,15)),
         SET(M(4), M(4)),
         PULSE(6, 1),
         EXP(M(1,7,9,12,15), M(1,7,9,15)),
         SET(M(4), M()),
     ]),
    # CD4532B priority encoder, all active HIGH (TI SCHS082C):
    # D4..D7 = 1..4, EI = 5, Q2/Q1 = 6/7, Q0 = 9, D0..D3 =
    # 10..13, GS = 14, EO = 15.
    ("CD", "4532", "priority encoder", 0,
     M(1,2,3,4,5,10,11,12,13), M(6,7,9,14,15), None, False, [
         SET(M(1,2,3,4,5,10,11,12,13), M()),
         EXP(M(6,7,9,14,15), M()),
         SET(M(1,2,3,4,5,10,11,12,13), M(5)),
         EXP(M(6,7,9,14,15), M(15)),
         SET(M(1,2,3,4,5,10,11,12,13), M(5,10)),
         EXP(M(6,7,9,14,15), M(14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(5,11)),
         EXP(M(6,7,9,14,15), M(9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(5,12)),
         EXP(M(6,7,9,14,15), M(7,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(5,13)),
         EXP(M(6,7,9,14,15), M(7,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(1,5)),
         EXP(M(6,7,9,14,15), M(6,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(2,5)),
         EXP(M(6,7,9,14,15), M(6,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(3,5)),
         EXP(M(6,7,9,14,15), M(6,7,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(4,5)),
         EXP(M(6,7,9,14,15), M(6,7,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(2,5,12)),
         EXP(M(6,7,9,14,15), M(6,9,14)),
         SET(M(1,2,3,4,5,10,11,12,13), M(4)),
         EXP(M(6,7,9,14,15), M()),
     ]),
    # CD4560B BCD adder: A = pins (15,1,3,5), B = (14,2,4,6),
    # CI = 7, S = (13,12,11,10), CO = 9.
    ("CD", "4560", "BCD adder", 0,
     M(1,2,3,4,5,6,7,14,15), M(9,10,11,12,13), None, False,
     _sum_steps([(0, 0, 0), (1, 1, 0), (5, 3, 0), (9, 1, 0),
                 (9, 9, 1), (8, 8, 0), (4, 5, 1), (9, 0, 1),
                 (2, 7, 0), (6, 6, 0)],
                (15, 1, 3, 5), (14, 2, 4, 6), 7,
                (13, 12, 11, 10), 9, True)),
    # ---- Batch C (irregular power maps) ----
    # Under the 6-gate design the irregular DIP-14 parts sit
    # ROTATED 180 degrees in the socket (maps 3 and 4 share
    # VCC contact T4 / GND contact B4); the vectors below are
    # in DUT pin numbers and do not change with the seat. The
    # 74x76 and the 74x75/96 pair were dropped with the scheme
    # (owner's call, 2027-01-01): their power maps have no
    # gated pair under it.
    # 74HC73 dual JK, negative edge, /R clear (map 3: VCC
    # pin 4, GND pin 11). FF1: CP1 /R2 K3 J14 -> Q12 /Q13;
    # FF2: CP5 /R6 K10 J7 -> Q9 /Q8.
    ("PART", "73", "2X JK flip-flop", 3,
     M(1,2,3,5,6,7,10,14), M(8,9,12,13), None, False, [
         SET(M(1,2,3,5,6,7,10,14), M()),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(2,6), M(2,6)),
         SET(M(1,2,3,5,6,7,10,14), M(2,3,6,7,10,14)),
         PULSE(1, 1),
         PULSE(5, 1),
         EXP(M(8,9,12,13), M(9,12)),
         PULSE(1, 1),
         PULSE(5, 1),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(1,2,3,5,6,7,10,14), M(2,6,7,14)),
         PULSE(1, 1),
         PULSE(5, 1),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(1,2,3,5,6,7,10,14), M(2,3,6,10)),
         PULSE(1, 1),
         PULSE(5, 1),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(1,2,3,5,6,7,10,14), M(2,6,7,14)),
         PULSE(1, 1),
         PULSE(5, 1),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(2,6), M()),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(2,6), M(2,6)),
     ]),
    # 74HC77 quad D latch (map 3: VCC pin 4, GND pin 11 -
    # Hitachi HD74HC77 / ST M74HC77 / Renesas HD74LS77 all
    # agree; the catalogue audit's standard-map filing was
    # wrong, the firmware map table was right). D = 1,2,5,6
    # -> Q = 14,13,9,8; G12 = 12 (bits 1-2), G34 = 3.
    ("PART", "77", "4X D latch", 3,
     M(1,2,3,5,6,12), M(8,9,13,14), None, False, [
         SET(M(1,2,3,5,6,12), M(1,3,5,12)),
         EXP(M(8,9,13,14), M(9,14)),
         SET(M(1,2,3,5,6,12), M(2,3,6,12)),
         EXP(M(8,9,13,14), M(8,13)),
         SET(M(5), M(5)),
         SET(M(3), M()),
         EXP(M(8,9,13,14), M(8,9,13)),
         SET(M(12), M()),
         SET(M(3), M(3)),
         SET(M(1,2), M(1)),
         EXP(M(8,9,13,14), M(8,9,13)),
         SET(M(12), M(12)),
         EXP(M(8,9,13,14), M(8,9,14)),
     ]),
    # 74HC78 dual JK with common clock/clear (map 3). CK = 1,
    # /CLR = 5 (common); FF1: /PR 2, J 3, K 14 -> Q13 /Q12;
    # FF2: /PR 6, K 7, J 10 -> Q8 /Q9. Negative edge; /PR
    # and /CLR both LOW give Q = /Q = HIGH. Same fingerprint
    # as the 73 - the vectors split them: pin 5 is a clock
    # there, the common clear here; pin 2 resets FF1 there,
    # presets it here.
    ("PART", "78", "2X JK, preset", 3,
     M(1,2,3,5,6,7,10,14), M(8,9,12,13), None, False, [
         SET(M(1,2,3,5,6,7,10,14), M()),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(5), M(5)),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(2,6), M(2,6)),
         SET(M(5), M()),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(5), M(5)),
         SET(M(2,5,6), M()),
         EXP(M(8,9,12,13), M(8,9,12,13)),
         SET(M(2,6), M(2,6)),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(5), M(5)),
         SET(M(1,2,3,5,6,7,10,14), M(2,3,5,6,7,10,14)),
         PULSE(1, 1),
         EXP(M(8,9,12,13), M(8,13)),
         PULSE(1, 1),
         EXP(M(8,9,12,13), M(9,12)),
         SET(M(1,2,3,5,6,7,10,14), M(2,3,5,6,10)),
         PULSE(1, 1),
         EXP(M(8,9,12,13), M(8,13)),
         SET(M(1,2,3,5,6,7,10,14), M(2,5,6,7,14)),
         PULSE(1, 1),
         EXP(M(8,9,12,13), M(9,12)),
     ]),
    # 74HC90 decade counter (map 4: VCC pin 5, GND pin 10):
    # CKB = 1 (divide-by-5 clock), R0 = 2,3 (AND), R9 = 6,7
    # (AND, set-to-9), QC = 8, QB = 9, QD = 11, QA = 12,
    # CKA = 14 (divide-by-2 clock). Negative edges. The two
    # sections are tested separately (the QA -> CKB cascade
    # wire is external to the chip).
    ("PART", "90", "decade counter", 4,
     M(1,2,3,6,7,14), M(8,9,11,12), None, False, [
         SET(M(1,2,3,6,7,14), M(2,3)),
         EXP(M(8,9,11,12), M()),
         SET(M(2,3), M()),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M(12)),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M()),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(9)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8,9)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(11)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M()),
         SET(M(6,7), M(6,7)),
         EXP(M(8,9,11,12), M(11,12)),
         SET(M(6,7), M()),
         SET(M(2,3), M(2,3)),
         EXP(M(8,9,11,12), M()),
         SET(M(2,3), M()),
     ]),
    # 74LS92 divide-by-12 counter (map 4; no HC version
    # exists - LS only, the composed HC name never occurs
    # on real hardware): CKB = 1 (divide-by-6 clock),
    # R0 = 6,7 (AND), QD = 8, QC = 9, QB = 11, QA = 12,
    # CKA = 14. Negative edges.
    ("PART", "92", "divide-by-12 ctr", 4,
     M(1,6,7,14), M(8,9,11,12), None, False, [
         SET(M(1,6,7,14), M(6,7)),
         EXP(M(8,9,11,12), M()),
         SET(M(6,7), M()),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M(12)),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M()),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(11)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(9)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(9,11)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8,11)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M()),
         SET(M(6,7), M(6,7)),
         EXP(M(8,9,11,12), M()),
         SET(M(6,7), M()),
     ]),
    # 74HC93 binary counter (map 4): CP1 = 1 (divide-by-8
    # clock), MR = 2,3 (AND), QC = 8, QB = 9, QD = 11,
    # QA = 12, CP0 = 14 (divide-by-2 clock). Negative edges.
    ("PART", "93", "binary counter", 4,
     M(1,2,3,14), M(8,9,11,12), None, False, [
         SET(M(1,2,3,14), M(2,3)),
         EXP(M(8,9,11,12), M()),
         SET(M(2,3), M()),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M(12)),
         PULSE(14, 1),
         EXP(M(8,9,11,12), M()),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(9)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(8,9)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M(11)),
         PULSE(1, 3),
         EXP(M(8,9,11,12), M(8,9,11)),
         PULSE(1, 1),
         EXP(M(8,9,11,12), M()),
         SET(M(2,3), M(2,3)),
         EXP(M(8,9,11,12), M()),
         SET(M(2,3), M()),
     ]),
    # 74HC95 4-bit shift register (map 1, standard DIP-14):
    # SER = 1, A..D = 2..5, MODE = 6, CK2 = 8 (parallel
    # load, MODE HIGH), CK1 = 9 (shift right, MODE LOW),
    # QD = 10, QC = 11, QB = 12, QA = 13. Falling edges.
    ("PART", "95", "4-bit shift register", 1,
     M(1,2,3,4,5,6,8,9), M(10,11,12,13), None, False, [
         SET(M(1,2,3,4,5,6,8,9), M(2,4,6)),
         PULSE(8, 1),
         EXP(M(10,11,12,13), M(11,13)),
         SET(M(1,2,3,4,5,6,8,9), M(1)),
         PULSE(9, 1),
         EXP(M(10,11,12,13), M(10,12,13)),
         SET(M(1), M()),
         PULSE(9, 1),
         EXP(M(10,11,12,13), M(11,12)),
         SET(M(1,2,3,4,5,6,8,9), M(2,3,4,5,6)),
         PULSE(8, 1),
         EXP(M(10,11,12,13), M(10,11,12,13)),
         SET(M(1,2,3,4,5,6,8,9), M(6)),
         PULSE(8, 1),
         EXP(M(10,11,12,13), M()),
     ]),
    # CD4049B / 74HC4049 hex inverter buffer (map 5: VCC
    # pin 1, GND pin 8; pins 13 and 16 NC) - one entry for
    # both, they are pin-identical; the family comes from
    # the Stage 3 fingerprint.
    gate_entry("PART", "4049", "6X inverter buffer", 5,
               [((3,), 2), ((5,), 4), ((7,), 6), ((9,), 10),
                ((11,), 12), ((14,), 15)],
               lambda b: 1 - b[0]),
    # CD4050B / 74HC4050 hex buffer, same pinout, non-
    # inverting.
    gate_entry("PART", "4050", "6X buffer", 5,
               [((3,), 2), ((5,), 4), ((7,), 6), ((9,), 10),
                ((11,), 12), ((14,), 15)],
               lambda b: b[0]),
    # CD40107B dual 2-input NAND buffer/driver (map 2: DIP-8,
    # pin 1 at B1; VDD pin 8, VSS pin 4). Pinout per TI
    # SCHS098: 1A = 1, 1B = 2, 1Y = 3, VSS = 4, 2Y = 5,
    # 2B = 6, 2A = 7, VDD = 8. The outputs are open-drain
    # single N-channel transistors (sink-only, wired-OR
    # capable), so the entry uses the fail-closed open-drain
    # pattern: Y pulls LOW exactly when A.B is true and is
    # released otherwise. Back in the library with the 6-gate
    # design (2027-01-01): its seat needs VCC T1 and GND B4,
    # both single-role gates now.
    od_gate_entry("CD", "40107", "2X NAND gates, open-drain", 2,
                  [((1, 2), 3), ((7, 6), 5)],
                  lambda b: 0 if all(b) else 1),
]

# ------------------------------------------------------------------
# Name facts — the audited per-entry data the name generator
# (gen_library.py -> S4_NFLG / S4_TSTRS -> the composers in
# master/main.c and master/oled.h) builds every row-1 name
# from, per Claude's PROPOSED-CHANGES sections 2-8 (owner
# approved 2027-01-01). No name is edited by hand any more:
# a name is a deduction from the entry's kind/base plus these
# facts and the family verdict. Provenance: two datasheet
# audits (manufacturer sources only - TI, Nexperia, onsemi,
# Toshiba, ST), 2027-01-01: the CD-native audit (which of the
# 54 CD entries have a same-number 74HC/HCT twin) and the
# mirror audit (CD twins for 74 entries; LS existence for
# all 143 entries). The asserts at the bottom pin the
# audited counts so a careless edit fails loudly.

# LS_EXISTS: a genuine TTL-type (74LS or other bipolar TTL)
# version of the entry's function+pinout exists. 83 YES /
# 60 NO: NO for every CD-native entry (no bipolar TTL line
# ever used 4000-series numbers) and for the 74-numbered
# 4049, 4050, 4075, 40102, 40103 and 238 (the 74LS238 does
# not exist - a circulating marketplace listing is a doctored
# HC datasheet). A TTL-type verdict on a NO entry is a
# family conflict, never a name.
LS_EXISTS = {
    "193", "192", "191", "190", "00", "08", "32", "86", "02",
    "04", "125", "126", "138", "157", "160", "161", "165",
    "175", "595", "74", "112", "10", "27", "20", "21", "30",
    "42", "85", "139", "155", "156", "158", "279", "280",
    "162", "163", "164", "166", "174", "173", "194", "195",
    "251", "253", "257", "258", "47", "48", "365", "366",
    "367", "368", "393", "03", "05", "09", "33", "266",
    "260", "137", "147", "148", "182", "259", "375", "378",
    "379", "399", "107", "109", "113", "294", "390", "590",
    "594", "597", "73", "77", "78", "90", "92", "93", "95",
}

# LS_ONLY: the mirror fact - an LS version exists but no
# CMOS version at all (74HC or CD) was ever made. A CMOS
# verdict on one of these is the symmetric family conflict.
LS_ONLY = {"92", "260", "399"}

# TWIN_X: the cross-series twin - the same function+pinout
# catalogued in the OTHER series, verified pin-identical.
# For a 74-numbered entry the value is its CD4000 number;
# for a CD-native entry the twin is the same-number 74HC
# part, so the value equals the base (kept explicit so the
# table reads as the full audit record, not a rule).
TWIN_X = {
    # 74-numbered -> CD twin (the fourteen folds the library
    # already carried, plus 192/193/194/40102/40103, whose
    # CD twins the mirror audit found pin-identical - the
    # folds were simply missed when the entries were built)
    "85": "4063", "139": "4556", "160": "40160",
    "161": "40161", "162": "40162", "163": "40163",
    "173": "4076", "174": "40174", "175": "40175",
    "182": "40182", "257": "40257", "4049": "4049",
    "4050": "4050", "4075": "4075", "192": "40192",
    "193": "40193", "194": "40194", "40102": "40102",
    "40103": "40103",
    # CD-native -> same-number 74HC twin (18, from the
    # CD-native audit; all four of Claude's examples -
    # 4017, 4040, 4060, 4511 - are in this set)
    "4002": "4002", "4015": "4015", "4017": "4017",
    "4020": "4020", "4022": "4022", "4024": "4024",
    "4028": "4028", "4040": "4040", "4060": "4060",
    "4072": "4072", "4078": "4078", "4094": "4094",
    "4510": "4510", "4511": "4511", "4516": "4516",
    "4518": "4518", "4520": "4520", "4543": "4543",
}

# TWIN_S: a second candidate in the SAME series sharing the
# entry (the tester cannot separate the pair on this
# hardware): the 74LS/HC03 and 74LS/HC38 open-drain NANDs,
# the plain/Schmitt CD4011/CD4093, the CD4030/CD4070 XORs.
TWIN_S = {"03": "38", "4011": "4093", "4030": "4070"}

# SCHMITT_SPLIT: the TWIN_S pair splits on Schmitt input
# type (plain vs Schmitt) - the fact behind the result
# screen's "SCHMITT NOT TESTABLE" note row. The 00/132 twin
# and the hex-inverter union carry the same caveat but are
# kinds of their own, handled structurally by the composers.
SCHMITT_SPLIT = {"4011"}

# COUNTER_CLOCKS: clock inputs per counter entry - the
# 190/191 take one clock (direction from the D/U pin), the
# 192/193 take two (separate up/down clocks). Drives the
# function row's 1-CLK / 2-CLK discriminator (section 6).
COUNTER_CLOCKS = {"190": 1, "191": 1, "192": 2, "193": 2}

# --- audited-count guards -------------------------------------
_BASES = [e[1] for e in ENTRIES]
_CD_BASES = {e[1] for e in ENTRIES if e[0] == "CD"}
assert len(_BASES) == len(set(_BASES)) == 143
assert LS_EXISTS <= set(_BASES) and len(LS_EXISTS) == 83
assert not (_CD_BASES & LS_EXISTS) and len(_CD_BASES) == 54
assert not ({"4049", "4050", "4075", "40102", "40103", "238"}
            & LS_EXISTS)
assert len(set(_BASES) - LS_EXISTS) == 60
assert LS_ONLY <= LS_EXISTS and len(LS_ONLY) == 3
assert not (_CD_BASES & LS_ONLY)
assert set(TWIN_X) <= set(_BASES) and len(TWIN_X) == 37
assert {b for b in TWIN_X if b in _CD_BASES} == {
    "4002", "4015", "4017", "4020", "4022", "4024", "4028",
    "4040", "4060", "4072", "4078", "4094", "4510", "4511",
    "4516", "4518", "4520", "4543"}
assert set(TWIN_S) <= set(_BASES) and SCHMITT_SPLIT <= set(TWIN_S)
assert set(COUNTER_CLOCKS) == \
    {e[1] for e in ENTRIES if e[0] == "COUNTER"}
