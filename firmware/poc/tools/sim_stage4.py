#!/usr/bin/env python3
"""
sim_stage4.py — host-side mirror of the POC master's Stage 4
(firmware/poc/master/main.c): the pattern matcher, the step engine
(SET / PULSE_N / EXPECT / EXPECT_Z / COUNT) and the name composer,
run against faithful pin-level models of the parts.

The C library is PK1-packed (tools/gen_library.py). This sim
PARSES the packed data out of master/main.c — dictionary, blob and
index rows — decodes every entry's stream, asserts it equals the
GOLDEN stream kept below (the pre-packing tables), and runs the
model matrix against the DECODED streams. The MODELS are written
from the datasheets independently of the tables, so a table error
that breaks the true part, or admits a wrong one, fails here:

  - 74191 (TI SN74HC191): async load (LOAD̅ = pin 11), sync count
    on CLK (pin 14) rising edges while CTEN̅ (pin 4) is LOW;
    D/U̅ (pin 5): LOW = up, HIGH = down; modulus 16.
  - 74192 / 74193 (TI SN74HC192/193): async clear (CLR = pin 14,
    HIGH), async load (LOAD̅ = pin 11), dual clocks CPU = pin 5 /
    CPD = pin 4 counting on rising edges with the other clock
    HIGH; modulus 10 (192, BCD) / 16 (193). CO̅ (pin 12) is LOW
    only at max count with CPU LOW; BO̅ (pin 13) only at zero
    with CPD LOW.
  - All three counters share A=15, B=1, C=10, D=9, LOAD̅=11 and
    QA=3, QB=2, QC=6, QD=7 (datasheet-verified; see main.c).
  - A non-counter with the counters' exact pin pattern and static
    outputs — every counter entry must reject it.
  - Gates: 74HC00/08/32/86/132 on ONE shared quad 2-input
    layout (inputs {1,2,4,5,9,10,12,13}, outputs {3,6,8,11};
    gate 2 = pins 4/5 -> 6 — TI SN74HC32 SCLS200F and siblings).
    The 00 and the 132 are a single twin entry: same layout,
    same truth table, Schmitt split unavailable (as for 04/14).
    Plus 74HC02 (mirrored NOR layout), a hex inverter
    (74HC04/14/CD40106 layout), and the tri-state buffers
    74HC125 (OE̅ active LOW) / 74HC126 (OE active HIGH) with
    real Z states.

Assertions: each model is identified as exactly its own entry
(and given the correct composed name for the CMOS case — the
loaded-fight reading is never classified, so CMOS names are
always class-hedged, never bare 74HC numbers), every other
entry rejects it, tri-state entries accept their outputs
classified INPUT or OUTPUT, and the engine never drives a pin
outside the running entry's declared inputs.

Run: python3 sim_stage4.py
"""

# ------------------------------------------------------------------
# Step tables — transliteration of main.c (bit = pin - 1)


def mask(*pins):
    m = 0
    for p in pins:
        m |= 1 << (p - 1)
    return m


def SET(m, v):
    return ("SET", m, v)


def PULSE(pin, n):
    return ("PULSE", pin, n)


def EXP(m, v):
    return ("EXP", m, v)


def EXPZ(m):
    return ("EXPZ", m)


def CNT(pin, direction, exp_mod, maxp):
    return ("CNT", pin, direction, exp_mod, maxp)


CTR_IN = mask(1, 4, 5, 9, 10, 11, 14, 15)
CTR_OUT = mask(2, 3, 6, 7, 12, 13)
CTR_Q = mask(3, 2, 6, 7)
CTR_REST = mask(4, 5, 11)
CTR_LD5 = mask(15, 10, 4, 5, 11)
Q5 = mask(3, 6)
Q2 = mask(2)
Q3 = mask(3, 2)

STEPS_193 = [
    SET(CTR_IN, CTR_REST),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    SET(mask(14), mask(14)),
    SET(mask(14), 0),
    EXP(CTR_Q | mask(12, 13), mask(12, 13)),
    CNT(5, 0, 16, 20),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    PULSE(4, 3),
    EXP(CTR_Q, Q2),
    SET(CTR_IN, CTR_REST),
]
STEPS_192 = [
    SET(CTR_IN, CTR_REST),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    SET(mask(14), mask(14)),
    SET(mask(14), 0),
    EXP(CTR_Q | mask(12, 13), mask(12, 13)),
    CNT(5, 0, 10, 20),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    PULSE(4, 3),
    EXP(CTR_Q, Q2),
    SET(CTR_IN, CTR_REST),
]
STEPS_191 = [
    SET(CTR_IN, CTR_REST),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    SET(mask(14), mask(14)),
    SET(mask(14), 0),
    EXP(CTR_Q, Q5),
    SET(CTR_IN, CTR_REST),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, 0),
    # Direction BEFORE enable, two separate SETs (mirrors main.c):
    # pin5=L (up) while CTEN̅ (pin 4) is still HIGH, then enable.
    SET(CTR_IN, mask(4, 11)),
    SET(CTR_IN, mask(11)),
    CNT(14, 0, 16, 20),
    # Disable first (pin4=H, pin5 still L, data=5), then direction
    # pin5=H (down) while disabled; enable last, direction set.
    SET(CTR_IN, mask(15, 10, 4, 11)),
    SET(CTR_IN, CTR_LD5),
    SET(mask(11), 0),
    SET(mask(11), mask(11)),
    EXP(CTR_Q, Q5),
    SET(CTR_IN, mask(15, 10, 5, 11)),
    PULSE(14, 2),
    EXP(CTR_Q, Q3),
    SET(CTR_IN, CTR_REST),
]

QG_IN = mask(1, 2, 4, 5, 9, 10, 12, 13)
QG_OUT = mask(3, 6, 8, 11)
QG_R1 = mask(5, 9, 12, 13)
QG_R2 = mask(2, 4, 9, 10)
QG_R3 = mask(1, 4, 5, 13)
QG_R4 = mask(1, 2, 10, 12)


def quad(exp1, exp2, exp3, exp4):
    return [
        SET(QG_IN, QG_R1), EXP(QG_OUT, exp1),
        SET(QG_IN, QG_R2), EXP(QG_OUT, exp2),
        SET(QG_IN, QG_R3), EXP(QG_OUT, exp3),
        SET(QG_IN, QG_R4), EXP(QG_OUT, exp4),
    ]


STEPS_AND08 = quad(mask(11), mask(8), mask(6), mask(3))
STEPS_OR32 = quad(mask(6, 8, 11), mask(3, 6, 8), mask(3, 6, 11), mask(3, 8, 11))
STEPS_XOR86 = quad(mask(6, 8), mask(3, 6), mask(3, 11), mask(8, 11))

STEPS_NAND = [
    SET(QG_IN, mask(5, 9, 12, 13)),  EXP(QG_OUT, mask(3, 6, 8)),
    SET(QG_IN, mask(2, 4, 9, 10)),   EXP(QG_OUT, mask(3, 6, 11)),
    SET(QG_IN, mask(1, 4, 5, 13)),   EXP(QG_OUT, mask(3, 8, 11)),
    SET(QG_IN, mask(1, 2, 10, 12)),  EXP(QG_OUT, mask(6, 8, 11)),
]

N02_IN = mask(2, 3, 5, 6, 8, 9, 11, 12)
N02_OUT = mask(1, 4, 10, 13)
STEPS_NOR02 = [
    SET(N02_IN, mask(6, 8, 11, 12)),  EXP(N02_OUT, mask(1)),
    SET(N02_IN, mask(3, 5, 8, 9)),    EXP(N02_OUT, mask(13)),
    SET(N02_IN, mask(2, 5, 6, 12)),   EXP(N02_OUT, mask(10)),
    SET(N02_IN, mask(2, 3, 9, 11)),   EXP(N02_OUT, mask(4)),
]

INV_IN = mask(1, 3, 5, 9, 11, 13)
INV_OUT = mask(2, 4, 6, 8, 10, 12)
STEPS_INV = [
    SET(INV_IN, 0),                   EXP(INV_OUT, INV_OUT),
    SET(INV_IN, INV_IN),              EXP(INV_OUT, 0),
    SET(INV_IN, mask(1, 5, 11)),      EXP(INV_OUT, mask(4, 8, 12)),
    SET(INV_IN, mask(3, 9, 13)),      EXP(INV_OUT, mask(2, 6, 10)),
]

BUF_IN = mask(1, 2, 4, 5, 9, 10, 12, 13)
BUF_OUT = mask(3, 6, 8, 11)
BUF_OE = mask(1, 4, 10, 13)
BUF_A = mask(2, 5, 9, 12)
STEPS_BUF125 = [
    SET(BUF_IN, BUF_OE),       EXPZ(BUF_OUT),
    SET(BUF_IN, BUF_OE | BUF_A), EXPZ(BUF_OUT),
    SET(BUF_IN, 0),            EXP(BUF_OUT, 0),
    SET(BUF_IN, BUF_A),        EXP(BUF_OUT, BUF_OUT),
    SET(BUF_IN, mask(2, 9)),   EXP(BUF_OUT, mask(3, 8)),
    SET(BUF_IN, BUF_OE),       EXPZ(BUF_OUT),
]
STEPS_BUF126 = [
    SET(BUF_IN, 0),            EXPZ(BUF_OUT),
    SET(BUF_IN, BUF_A),        EXPZ(BUF_OUT),
    SET(BUF_IN, BUF_OE),       EXP(BUF_OUT, 0),
    SET(BUF_IN, BUF_OE | BUF_A), EXP(BUF_OUT, BUF_OUT),
    SET(BUF_IN, BUF_OE | mask(2, 9)), EXP(BUF_OUT, mask(3, 8)),
    SET(BUF_IN, 0),            EXPZ(BUF_OUT),
]

# GOLDEN step streams — the pre-packing tables, kept verbatim as
# the equivalence reference. The C library in master/main.c is
# PK1-packed; parse_c_library() below decodes the ACTUAL C data
# (dictionary + blob, parsed from the C source, never hand-copied)
# and the test run asserts decoded == GOLDEN for every entry, then
# runs the model matrix against the DECODED streams.
GOLDEN = {
    "193": STEPS_193, "192": STEPS_192, "191": STEPS_191,
    "00": STEPS_NAND, "08": STEPS_AND08, "32": STEPS_OR32,
    "86": STEPS_XOR86, "02": STEPS_NOR02, "04": STEPS_INV,
    "125": STEPS_BUF125, "126": STEPS_BUF126,
}

# New entries (Phase 2 onward) take their golden stream from the
# authoring source: the C data is generated FROM library_def, so
# decoded == library_def is exactly the packer/decoder proof.
try:
    import library_def as _ld
    for _e in _ld.ENTRIES:
        GOLDEN.setdefault(_e[1], [tuple(x) for x in _e[8]])
except ImportError:
    pass

# ------------------------------------------------------------------
# C library parser — reads the PK1 data out of master/main.c (and,
# for slave-resident entries, common/library_slave.h)

import os
import re

_TOOLS = os.path.dirname(os.path.abspath(__file__))
MAIN_C = os.path.join(_TOOLS, "..", "master", "main.c")
SLAVE_H = os.path.join(_TOOLS, "..", "common", "library_slave.h")

EK_TO_KIND = {
    "EK_COUNTER": "COUNTER", "EK_NAND_TWIN": "NAND_TWIN",
    "EK_AND08": "AND08", "EK_OR32": "OR32", "EK_XOR86": "XOR86",
    "EK_NOR02": "NOR02", "EK_INV": "INV", "EK_BUF125": "BUF125",
    "EK_BUF126": "BUF126", "EK_PART": "PART", "EK_CD": "CD",
}


def _array_body(src, name):
    m = re.search(name + r"\[[^\]]*\]\s*=\s*\{(.*?)\};", src, re.S)
    assert m, f"array {name} not found"
    return m.group(1)


def _eval_pb(expr):
    expr = expr.strip()
    if expr == "0":
        return 0
    expr = re.sub(r"PB\((\d+)\)", r"(1<<(\1-1))", expr)
    assert re.fullmatch(r"[0-9()<>&| -]+", expr), expr
    return eval(expr)  # noqa: S307 — PB() masks from our own C source


def _decode_stream(blob, off, dictionary):
    steps = []
    p = off
    while True:
        t = blob[p]
        p += 1
        if t == 0:
            return steps
        op = t >> 5
        if op in (1, 2, 3):
            idx = t & 0x1F
            if idx == 0x1F:
                idx = 0x1F + blob[p]
                p += 1
            m, v = dictionary[idx]
            if op == 1:
                steps.append(("SET", m, v))
            elif op == 2:
                steps.append(("EXP", m, v))
            else:
                steps.append(("EXPZ", m))
        elif op == 4:
            steps.append(("PULSE", (t & 0x0F) + 1, blob[p]))
            p += 1
        elif op == 5:
            steps.append(("CNT", (t & 0x0F) + 1, (t >> 4) & 1,
                          blob[p], blob[p + 1]))
            p += 2
        else:
            raise AssertionError(f"bad tag 0x{t:02X} at blob {p - 1}")


EK_BY_VALUE = ["EK_COUNTER", "EK_NAND_TWIN", "EK_AND08", "EK_OR32",
               "EK_XOR86", "EK_NOR02", "EK_INV", "EK_BUF125",
               "EK_BUF126", "EK_PART", "EK_CD"]


def _u16s(body):
    return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{4}),", body)]


def _cstr(data, off):
    end = data.index(0, off)
    return bytes(data[off:end]).decode(), end + 1


def parse_c_library():
    """Parse the packed index + dictionaries out of the C sources
    and decode every entry from exactly the bytes its executor
    will see: master-resident entries from S4_DICT/S4_BLOB,
    slave-resident entries from their CMD_FETCH image in
    library_slave.h (local pair table + strings + stream) — the
    fetch path is modelled by construction."""
    src = open(MAIN_C).read()
    dict_vals = [int(x, 16) for x in re.findall(
        r"0x([0-9A-Fa-f]{8})u", _array_body(src, "S4_DICT"))]
    dictionary = [(v >> 16, v & 0xFFFF) for v in dict_vals]
    blob = [int(x, 16) for x in re.findall(
        r"0x([0-9A-Fa-f]{2}),", _array_body(src, "S4_BLOB"))]
    strs = [int(x, 16) for x in re.findall(
        r"0x([0-9A-Fa-f]{2}),", _array_body(src, "S4_STRS"))]
    words = _u16s(_array_body(src, "S4_LIB"))
    moff = _u16s(_array_body(src, "S4_MOFF"))
    assert len(words) % 4 == 0
    n = len(words) // 4
    maps_body = _array_body(src, "MAPS")
    spans = [int(m.group(3)) for m in re.finditer(
        r'\{\s*"[^"]+",\s*(\d+),\s*(\d+),\s*(\d+)\s*\}', maps_body)]
    hsrc = open(SLAVE_H).read()
    slave_off = _u16s(_array_body(hsrc, "S4S_OFF"))
    slave_img = [int(x, 16) for x in re.findall(
        r"0x([0-9A-Fa-f]{2}),", _array_body(hsrc, "S4S_IMAGE"))]
    assert len(slave_off) == n
    entries = []
    str_off = 0
    mi = 0
    for i in range(n):
        w = words[4 * i:4 * i + 4]
        qp = w[2] | ((w[3] & 0xF) << 16)
        q = tuple((qp >> (5 * j)) & 0x1F for j in range(4))
        if q == (0, 0, 0, 0):
            q = None
        kind = EK_TO_KIND[EK_BY_VALUE[(w[3] >> 4) & 0x1F]]
        mp = (w[3] >> 9) & 3
        tri = ((w[3] >> 11) & 1) == 1
        is_slave = ((w[3] >> 12) & 1) == 1
        if not is_slave:
            assert slave_off[i] == 0xFFFF
            base, str_off = _cstr(strs, str_off)
            label, str_off = _cstr(strs, str_off)
            stream = _decode_stream(blob, moff[mi], dictionary)
            mi += 1
        else:
            off = slave_off[i]
            total = slave_img[off] | (slave_img[off + 1] << 8)
            npairs = slave_img[off + 2]
            pairs = []
            p = off + 3
            for _ in range(npairs):
                v = int.from_bytes(slave_img[p:p + 4], "little")
                pairs.append((v >> 16, v & 0xFFFF))
                p += 4
            base, p = _cstr(slave_img, p)
            label, p = _cstr(slave_img, p)
            # decode from the image bytes at the stream position
            stream = _decode_stream(slave_img, p, pairs)
            assert off + total <= len(slave_img)
        entries.append((kind, base, spans[mp], w[0], w[1], q, tri,
                        stream, label))
    assert entries, "no LIB rows parsed"
    return entries


LIB = parse_c_library()

# ------------------------------------------------------------------
# Models (written from the datasheets, not from the tables)


class Model:
    name = "?"
    span = 16

    def __init__(self):
        self.level = {p: 0 for p in range(1, 17)}

    def drive(self, pin, level):
        old = self.level[pin]
        self.level[pin] = level
        if old != level:
            self.settle(pin, old, level)

    def settle(self, pin, old, new):
        pass

    def read(self, pin):
        return self.level[pin]

    def classification(self):
        raise NotImplementedError


class Counter192or193(Model):
    def __init__(self, modulus):
        super().__init__()
        self.mod = modulus
        self.name = f"7419{3 if modulus == 16 else 2}"
        self.q = 13  # arbitrary power-on state: entries must establish state

    def data(self):
        return (self.level[15] | (self.level[1] << 1) |
                (self.level[10] << 2) | (self.level[9] << 3))

    def settle(self, pin, old, new):
        if self.level[14] == 1:            # CLR (async, wins over all)
            self.q = 0
        elif self.level[11] == 0:          # LOAD̅ (async, level)
            self.q = self.data()
        elif pin == 5 and old == 0 and new == 1 and self.level[4] == 1:
            self.q = (self.q + 1) % self.mod   # CPU rising, CPD high
        elif pin == 4 and old == 0 and new == 1 and self.level[5] == 1:
            self.q = (self.q - 1) % self.mod   # CPD rising, CPU high

    def read(self, pin):
        if pin == 3:
            return self.q & 1
        if pin == 2:
            return (self.q >> 1) & 1
        if pin == 6:
            return (self.q >> 2) & 1
        if pin == 7:
            return (self.q >> 3) & 1
        if pin == 12:  # CO̅: LOW only at max count while CPU is LOW
            return 0 if (self.q == self.mod - 1 and self.level[5] == 0) else 1
        if pin == 13:  # BO̅: LOW only at zero while CPD is LOW
            return 0 if (self.q == 0 and self.level[4] == 0) else 1
        return self.level[pin]

    def classification(self):
        return (CTR_IN, CTR_OUT, 16)


class Counter191(Model):
    name = "74191"

    def __init__(self):
        super().__init__()
        self.q = 13

    def data(self):
        return (self.level[15] | (self.level[1] << 1) |
                (self.level[10] << 2) | (self.level[9] << 3))

    def settle(self, pin, old, new):
        if self.level[11] == 0:            # LOAD̅ (async, level)
            self.q = self.data()
        elif pin == 14 and old == 0 and new == 1 and self.level[4] == 0:
            # CLK rising while CTEN̅ (pin 4) LOW; D/U̅ (pin 5): L=up, H=down
            if self.level[5] == 0:
                self.q = (self.q + 1) % 16
            else:
                self.q = (self.q - 1) % 16

    def read(self, pin):
        if pin == 3:
            return self.q & 1
        if pin == 2:
            return (self.q >> 1) & 1
        if pin == 6:
            return (self.q >> 2) & 1
        if pin == 7:
            return (self.q >> 3) & 1
        if pin == 12:  # MAX/MIN
            up_term = self.level[5] == 0 and self.q == 15
            dn_term = self.level[5] == 1 and self.q == 0
            return 1 if (up_term or dn_term) else 0
        if pin == 13:  # RCO̅ (approximation; no entry reads it)
            term = (self.level[5] == 0 and self.q == 15) or \
                   (self.level[5] == 1 and self.q == 0)
            return 0 if (term and self.level[4] == 0 and self.level[14] == 0) else 1
        return self.level[pin]

    def classification(self):
        return (CTR_IN, CTR_OUT, 16)


class NonCounter(Model):
    """Same pin pattern as the counters; outputs are static."""

    name = "non-counter (static outputs)"

    def read(self, pin):
        if pin == 3:
            return 1
        if pin == 2:
            return 0
        if pin == 6:
            return 1
        if pin == 7:
            return 0
        if pin in (12, 13):
            return 1
        return self.level[pin]

    def classification(self):
        return (CTR_IN, CTR_OUT, 16)


class QuadGate(Model):
    def __init__(self, name, pairs, func, in_m, out_m):
        super().__init__()
        self.name = name
        self.pairs = pairs
        self.func = func
        self.in_m = in_m
        self.out_m = out_m
        self.span = 14

    def read(self, pin):
        for a, b, y in self.pairs:
            if pin == y:
                return self.func(self.level[a], self.level[b])
        return self.level[pin]

    def classification(self):
        return (self.in_m, self.out_m, 14)


class HexInverter(Model):
    name = "hex inverter"
    span = 14
    PAIRS = {1: 2, 3: 4, 5: 6, 9: 8, 11: 10, 13: 12}

    def read(self, pin):
        for a, y in self.PAIRS.items():
            if pin == y:
                return 1 - self.level[a]
        return self.level[pin]

    def classification(self):
        return (INV_IN, INV_OUT, 14)


class TriBuffer(Model):
    CHANS = [(1, 2, 3), (4, 5, 6), (10, 9, 8), (13, 12, 11)]  # (OE, A, Y)
    span = 14

    def __init__(self, name, oe_active_high, y_classified_output=False):
        super().__init__()
        self.name = name
        self.oe_high = oe_active_high
        self.y_out = y_classified_output

    def read(self, pin):
        for oe, a, y in self.CHANS:
            if pin == y:
                enabled = (self.level[oe] == 1) if self.oe_high \
                    else (self.level[oe] == 0)
                return self.level[a] if enabled else "Z"
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (BUF_IN, BUF_OUT, 14)
        return (BUF_IN | BUF_OUT, 0, 14)  # Y pins read as INPUT at Stage 3


# ------------------------------------------------------------------
# Batch A models (from /tmp/audit/batchA.md — datasheets cited there)


class Decoder138(Model):
    name = "74HC138"
    Y = {0: 15, 1: 14, 2: 13, 3: 12, 4: 11, 5: 10, 6: 9, 7: 7}

    def read(self, pin):
        for n, y in self.Y.items():
            if pin == y:
                en = (self.level[6] == 1 and self.level[4] == 0
                      and self.level[5] == 0)
                sel = (self.level[1] | (self.level[2] << 1)
                       | (self.level[3] << 2))
                return 0 if (en and sel == n) else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6), mask(7, 9, 10, 11, 12, 13, 14, 15), 16)


class Mux157(Model):
    CH = [(2, 3, 4), (5, 6, 7), (11, 10, 9), (14, 13, 12)]  # (I0, I1, Y)

    def __init__(self, invert):
        super().__init__()
        self.invert = invert
        self.name = "74HC158" if invert else "74HC157"

    def read(self, pin):
        for i0, i1, y in self.CH:
            if pin == y:
                if self.level[15] == 1:      # /E high: 157 -> L, 158 -> H
                    return 1 if self.invert else 0
                v = self.level[i1] if self.level[1] == 1 else self.level[i0]
                return 1 - v if self.invert else v
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 10, 11, 13, 14, 15), mask(4, 7, 9, 12), 16)


class SyncCounter160(Model):
    """74HC160 (mod 10) / 74HC161 (mod 16): async clear, sync load."""

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.name = "74HC160" if mod == 10 else "74HC161"
        self.q = 0

    def reset_state(self):
        self.q = 0

    def data(self):
        return (self.level[3] | (self.level[4] << 1)
                | (self.level[5] << 2) | (self.level[6] << 3))

    def settle(self, pin, old, new):
        if self.level[1] == 0:               # /CLR async, level
            self.q = 0
        elif pin == 2 and old == 0 and new == 1:
            if self.level[9] == 0:           # /LOAD sync
                self.q = self.data()
            elif self.level[7] == 1 and self.level[10] == 1:
                self.q = (self.q + 1) % self.mod

    def read(self, pin):
        q = 0 if self.level[1] == 0 else self.q
        if pin == 14:
            return q & 1
        if pin == 13:
            return (q >> 1) & 1
        if pin == 12:
            return (q >> 2) & 1
        if pin == 11:
            return (q >> 3) & 1
        if pin == 15:  # RCO: ENT high at terminal count
            return 1 if (self.level[10] == 1 and q == self.mod - 1) else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10), mask(11, 12, 13, 14, 15), 16)


class PISO165(Model):
    name = "74HC165"
    LOAD_PINS = (11, 12, 13, 14, 3, 4, 5, 6)   # stages A..H

    def __init__(self):
        super().__init__()
        self.stages = [0] * 8
        self.eff = 0

    def reset_state(self):
        self.stages = [0] * 8
        self.eff = 0

    def settle(self, pin, old, new):
        if self.level[1] == 0:               # SH//LD low: async load
            self.stages = [self.level[p] for p in self.LOAD_PINS]
        eff = 1 if (self.level[2] == 1 or self.level[15] == 1) else 0
        if eff == 1 and self.eff == 0 and self.level[1] == 1:
            self.stages = [self.level[10]] + self.stages[:7]
        self.eff = eff

    def read(self, pin):
        if pin == 9:
            return self.stages[7]
        if pin == 7:
            return 1 - self.stages[7]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15), mask(7, 9), 16)


class QuadD175(Model):
    name = "74HC175"
    QP = {2: 0, 7: 1, 10: 2, 15: 3}
    NQP = {3: 0, 6: 1, 11: 2, 14: 3}
    DP = (4, 5, 12, 13)

    def __init__(self):
        super().__init__()
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        if self.level[1] == 0:               # /CLR async, level
            self.qs = [0] * 4
        elif pin == 9 and old == 0 and new == 1:
            self.qs = [self.level[p] for p in self.DP]

    def read(self, pin):
        if self.level[1] == 0:
            if pin in self.QP:
                return 0
            if pin in self.NQP:
                return 1
        if pin in self.QP:
            return self.qs[self.QP[pin]]
        if pin in self.NQP:
            return 1 - self.qs[self.NQP[pin]]
        return self.level[pin]

    def classification(self):
        return (mask(1, 4, 5, 9, 12, 13), mask(2, 3, 6, 7, 10, 11, 14, 15), 16)


class SIPO595(Model):
    QA = {15: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7}  # pin -> stage

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "74HC595" + (" (Y=OUTPUT)" if y_classified_output else "")
        self.y_out = y_classified_output
        self.shift = [0] * 8
        self.storage = [0] * 8

    def reset_state(self):
        self.shift = [0] * 8
        self.storage = [0] * 8

    def settle(self, pin, old, new):
        if self.level[10] == 0:              # /SRCLR async, level
            self.shift = [0] * 8
        elif pin == 11 and old == 0 and new == 1:
            self.shift = [self.level[14]] + self.shift[:7]
        if pin == 12 and old == 0 and new == 1:
            self.storage = list(self.shift)

    def read(self, pin):
        if pin == 9:                         # QH' always driven
            return self.shift[7]
        if pin in self.QA:
            if self.level[13] == 1:          # /OE high: Hi-Z
                return "Z"
            return self.storage[self.QA[pin]]
        return self.level[pin]

    def classification(self):
        ins = mask(10, 11, 12, 13, 14)
        outs = mask(1, 2, 3, 4, 5, 6, 7, 9, 15)
        if self.y_out:
            return (ins, outs, 16)
        return (ins | (outs & ~mask(9)), mask(9), 16)


class DualD74(Model):
    name = "74HC74"
    span = 14
    # (clr, d, clk, pre, q pin, /q pin)
    FFS = [(1, 2, 3, 4, 5, 6), (13, 12, 11, 10, 9, 8)]

    def __init__(self):
        super().__init__()
        self.qs = [0, 0]

    def reset_state(self):
        self.qs = [0, 0]

    def settle(self, pin, old, new):
        for i, (clr, d, clk, pre, qp, nqp) in enumerate(self.FFS):
            if self.level[pre] == 0 and self.level[clr] == 1:
                self.qs[i] = 1
            elif self.level[clr] == 0 and self.level[pre] == 1:
                self.qs[i] = 0
            elif pin == clk and old == 0 and new == 1:
                self.qs[i] = self.level[d]

    def read(self, pin):
        for i, (clr, d, clk, pre, qp, nqp) in enumerate(self.FFS):
            if pin == qp:
                return self.qs[i]
            if pin == nqp:
                return 1 - self.qs[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 10, 11, 12, 13), mask(5, 6, 8, 9), 14)


class DualJK112(Model):
    name = "74HC112"
    # (clk, j, k, pre, clr, q pin, /q pin) — falling edge
    FFS = [(1, 3, 2, 4, 15, 5, 6), (13, 11, 12, 10, 14, 9, 7)]

    def __init__(self):
        super().__init__()
        self.qs = [0, 0]

    def reset_state(self):
        self.qs = [0, 0]

    def settle(self, pin, old, new):
        for i, (clk, j, k, pre, clr, qp, nqp) in enumerate(self.FFS):
            if self.level[pre] == 0 and self.level[clr] == 1:
                self.qs[i] = 1
            elif self.level[clr] == 0 and self.level[pre] == 1:
                self.qs[i] = 0
            elif pin == clk and old == 1 and new == 0:
                jj, kk = self.level[j], self.level[k]
                if jj == 1 and kk == 1:
                    self.qs[i] = 1 - self.qs[i]
                elif jj == 1:
                    self.qs[i] = 1
                elif kk == 1:
                    self.qs[i] = 0

    def read(self, pin):
        for i, (clk, j, k, pre, clr, qp, nqp) in enumerate(self.FFS):
            if pin == qp:
                return self.qs[i]
            if pin == nqp:
                return 1 - self.qs[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 10, 11, 12, 13, 14, 15), mask(5, 6, 7, 9), 16)


class Counter4060(Model):
    name = "CD4060B"
    QBITS = {7: 3, 5: 4, 4: 5, 6: 6, 14: 7, 13: 8, 15: 9,
             1: 11, 2: 12, 3: 13}            # pin -> counter bit

    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[12] == 1:              # RESET active HIGH, level
            self.count = 0
        elif pin == 11 and old == 1 and new == 0:
            self.count = (self.count + 1) & 0x3FFF

    def read(self, pin):
        if pin in self.QBITS:
            if self.level[12] == 1:
                return 0
            return (self.count >> self.QBITS[pin]) & 1
        if pin == 9:                         # phi-O follows phi-I
            return self.level[11]
        if pin == 10:                        # /phi-O inverts phi-I
            return 1 - self.level[11]
        return self.level[pin]

    def classification(self):
        return (mask(11, 12), mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 13, 14, 15), 16)


class Seg4511(Model):
    name = "CD4511B"
    PAT = ["1111110", "0110000", "1101101", "1111001", "0110011",
           "1011011", "0011111", "1110000", "1111111", "1110011"]
    SEGP = {13: 0, 12: 1, 11: 2, 10: 3, 9: 4, 15: 5, 14: 6}  # a..g

    def __init__(self):
        super().__init__()
        self.stored = 0

    def reset_state(self):
        self.stored = 0

    def settle(self, pin, old, new):
        if self.level[5] == 0:               # LE low: transparent
            self.stored = (self.level[7] | (self.level[1] << 1)
                           | (self.level[2] << 2) | (self.level[6] << 3))

    def read(self, pin):
        if pin in self.SEGP:
            if self.level[3] == 0:           # /LT: lamp test
                return 1
            if self.level[4] == 0:           # /BL: blanked
                return 0
            pat = self.PAT[self.stored] if self.stored < 10 else "0000000"
            return int(pat[self.SEGP[pin]])
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7), mask(9, 10, 11, 12, 13, 14, 15), 16)


class Seg4543(Model):
    name = "CD4543B"
    PAT = ["1111110", "0110000", "1101101", "1111001", "0110011",
           "1011011", "1011111", "1110000", "1111111", "1111011"]
    SEGP = {9: 0, 10: 1, 11: 2, 12: 3, 13: 4, 15: 5, 14: 6}  # a..g

    def __init__(self):
        super().__init__()
        self.stored = 0

    def reset_state(self):
        self.stored = 0

    def settle(self, pin, old, new):
        if self.level[1] == 1:               # LD high: transparent
            self.stored = (self.level[5] | (self.level[3] << 1)
                           | (self.level[2] << 2) | (self.level[4] << 3))

    def read(self, pin):
        if pin in self.SEGP:
            dec = 0
            if self.stored < 10:
                dec = int(self.PAT[self.stored][self.SEGP[pin]])
            bit = dec if self.level[7] == 0 else 0   # BL active HIGH
            return self.level[6] ^ bit               # PH inverts
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7), mask(9, 10, 11, 12, 13, 14, 15), 16)


# ------------------------------------------------------------------
# Engine — transliteration of the C executor


class DriveViolation(Exception):
    pass


class Engine:
    def __init__(self, model, cls_in, cls_out):
        self.model = model
        self.cls_in = cls_in
        self.cls_out = cls_out
        self.shadow = {p: 0 for p in range(1, 17)}
        self.drive_ok = 0
        self.modulus = 0
        self.driven_audit = set()

    def drive(self, pin, level):
        if not (self.drive_ok >> (pin - 1)) & 1:
            raise DriveViolation(f"engine tried to drive pin {pin}")
        self.driven_audit.add(pin)
        self.shadow[pin] = level
        self.model.drive(pin, level)

    def read(self, pin):
        return self.model.read(pin)

    def read_q(self, qpins):
        v = 0
        for i, p in enumerate(qpins):
            if self.read(p) == 1:
                v |= 1 << i
        return v

    def pulse(self, pin, n):
        for _ in range(n):
            cur = self.shadow[pin]
            self.drive(pin, 1 - cur)
            self.drive(pin, cur)

    def pattern_match(self, entry):
        _, _, span, in_m, out_m, _, tristate, _, _l = entry
        if span != self.model.span:
            return False
        if not tristate:
            return in_m == self.cls_in and out_m == self.cls_out
        if in_m & ~self.cls_in:
            return False
        if out_m & ~(self.cls_in | self.cls_out):
            return False
        if self.cls_out & ~out_m:
            return False
        if self.cls_in & ~(in_m | out_m):
            return False
        return True

    def run_entry(self, entry):
        _, _, _, in_m, _, qpins, _, steps, _label = entry
        self.drive_ok = in_m & self.cls_in
        self.shadow = {p: 0 for p in range(1, 17)}
        self.modulus = 0
        self.driven_audit = set()
        for step in steps:
            if not self.exec_step(entry, step):
                return False
        assert self.driven_audit <= bits_of(in_m), \
            f"audit: drove {self.driven_audit} outside entry inputs"
        return True

    def exec_step(self, entry, step):
        op = step[0]
        if op == "SET":
            _, m, values = step
            for pin in range(1, 17):
                if (m >> (pin - 1)) & 1:
                    self.drive(pin, (values >> (pin - 1)) & 1)
            return True
        if op == "PULSE":
            _, pin, n = step
            self.pulse(pin, n)
            return True
        if op == "EXP":
            _, m, values = step
            for pin in range(1, 17):
                if (m >> (pin - 1)) & 1:
                    if self.read(pin) != ((values >> (pin - 1)) & 1):
                        return False
            return True
        if op == "EXPZ":
            _, m = step
            for pin in range(1, 17):
                if (m >> (pin - 1)) & 1:
                    if self.read(pin) != "Z":
                        return False
            return True
        if op == "CNT":
            _, pin, direction, exp_mod, maxp = step
            mod = exp_mod if exp_mod else 16
            prev = self.read_q(entry[5])
            for _ in range(maxp):
                self.pulse(pin, 1)
                q = self.read_q(entry[5])
                want = (prev + 1) % mod if direction == 0 else (prev + mod - 1) % mod
                if q != want:
                    return False
                if exp_mod and ((direction == 0 and prev == mod - 1 and q == 0) or
                                (direction != 0 and prev == 0 and q == mod - 1)):
                    self.modulus = mod
                    return True
                prev = q
            return not exp_mod
        raise AssertionError(op)


def bits_of(m):
    return {p for p in range(1, 17) if (m >> (p - 1)) & 1}


# Name composition — mirror of s4_compose_name() in main.c. The
# loaded-fight reading is never classified (the ADC reads the MCU
# side of the 330 ohm while driving), so there is no drive
# parameter: a CMOS match is always class-hedged.
LABELS = {e[1]: e for e in LIB}


def compose_name(entry, fam):
    kind, base = entry[0], entry[1]
    label = entry[8]
    if kind == "COUNTER":
        if fam == "LS":
            return f"74LS{base}"
        if fam == "CMOS":
            return f"74HC-class {base} (CMOS; HC not confirmed)"
        return f"74-series {base} (family signature indeterminate)"
    if kind == "NAND_TWIN":
        if fam == "LS":
            return "74LS00 / 74LS132 (Schmitt split not available)"
        if fam == "CMOS":
            return "74HC-class 00 / 132 (NAND; Schmitt split not available)"
        return "quad NAND (family indet.)"
    if kind == "CD":
        if fam == "CMOS":
            return f"CD{base}B ({label})"
        if fam == "LS":
            return f"74LS{base}"
        return f"{label} (family signature indeterminate)"
    if kind == "INV":
        if fam == "LS":
            return "74LS04 / 74LS14 (Schmitt split not available)"
        if fam == "CMOS":
            return "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)"
        return "hex inverter (family signature indeterminate)"
    if fam == "LS":
        return f"74LS{base}"
    if fam == "CMOS":
        return f"74HC-class {base} ({label})"
    return f"{label} (family signature indeterminate)"


# ------------------------------------------------------------------
# Test matrix

NAND = lambda a, b: 1 - (a & b)
AND = lambda a, b: a & b
OR = lambda a, b: a | b
XOR = lambda a, b: a ^ b
NOR = lambda a, b: 1 - (a | b)

QG_PAIRS = [(1, 2, 3), (4, 5, 6), (9, 10, 8), (12, 13, 11)]
N02_PAIRS = [(2, 3, 1), (5, 6, 4), (8, 9, 10), (11, 12, 13)]

class CombGate(Model):
    """Generic multi-gate combinational part (10/20/21/27/30/4075)."""
    span = 14

    def __init__(self, gates, func):
        super().__init__()
        self.gates = gates
        self.func = func
        self.in_pins = {p for ins, _ in gates for p in ins}
        self.out_pins = {o for _, o in gates}

    def classification(self):
        return (mask(*sorted(self.in_pins)), mask(*sorted(self.out_pins)), 14)

    def read(self, pin):
        for ins, outp in self.gates:
            if pin == outp:
                return self.func(tuple(self.level[p] for p in ins))
        return self.level[pin]


class Decoder42(Model):
    def classification(self):
        return (mask(12, 13, 14, 15), mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11), 16)

    in_pins = {12, 13, 14, 15}
    out_pins = {1, 2, 3, 4, 5, 6, 7, 9, 10, 11}
    Y = (1, 2, 3, 4, 5, 6, 7, 9, 10, 11)

    def read(self, pin):
        code = (self.level[15] | self.level[14] << 1 |
                self.level[13] << 2 | self.level[12] << 3)
        if pin in self.Y:
            return 0 if code < 10 and self.Y[code] == pin else 1
        return self.level[pin]


class Comparator85(Model):
    def classification(self):
        return (mask(1, 2, 3, 4, 9, 10, 11, 12, 13, 14, 15), mask(5, 6, 7), 16)

    in_pins = {1, 2, 3, 4, 9, 10, 11, 12, 13, 14, 15}
    out_pins = {5, 6, 7}

    def read(self, pin):
        a = (self.level[10] | self.level[12] << 1 |
             self.level[13] << 2 | self.level[15] << 3)
        b = (self.level[9] | self.level[11] << 1 |
             self.level[14] << 2 | self.level[1] << 3)
        if pin == 5:
            return 1 if a > b else (self.level[4] if a == b else 0)
        if pin == 6:
            return self.level[3] if a == b else 0
        if pin == 7:
            return 1 if a < b else (self.level[2] if a == b else 0)
        return self.level[pin]


class Decoder139(Model):
    def classification(self):
        return (mask(1, 2, 3, 13, 14, 15), mask(4, 5, 6, 7, 9, 10, 11, 12), 16)

    in_pins = {1, 2, 3, 13, 14, 15}
    out_pins = {4, 5, 6, 7, 9, 10, 11, 12}

    def read(self, pin):
        if pin in (4, 5, 6, 7):
            if self.level[1]:
                return 1
            sel = self.level[2] | self.level[3] << 1
            return 0 if (4, 5, 6, 7)[sel] == pin else 1
        if pin in (9, 10, 11, 12):
            if self.level[15]:
                return 1
            sel = self.level[14] | self.level[13] << 1
            return 0 if (12, 11, 10, 9)[sel] == pin else 1
        return self.level[pin]


class Demux155(Model):
    in_pins = {1, 2, 3, 13, 14, 15}
    out_pins = {4, 5, 6, 7, 9, 10, 11, 12}

    def __init__(self, od=False):
        super().__init__()
        self.od = od

    def classification(self):
        return (mask(1, 2, 3, 13, 14, 15), mask(4, 5, 6, 7, 9, 10, 11, 12), 16)

    def read(self, pin):
        sel = self.level[13] | self.level[3] << 1
        y1 = (7, 6, 5, 4)
        y2 = (9, 10, 11, 12)
        if pin in y1:
            active = (not self.level[2]) and bool(self.level[1]) \
                and y1[sel] == pin
        elif pin in y2:
            active = (not self.level[14]) and (not self.level[15]) \
                and y2[sel] == pin
        else:
            return self.level[pin]
        if self.od:
            return 0 if active else "Z"
        return 0 if active else 1


class Latch279(Model):
    in_pins = {1, 2, 3, 5, 6, 10, 11, 12, 14, 15}
    out_pins = {4, 7, 9, 13}
    L = (((2, 3), 1, 4), ((6,), 5, 7), ((11, 12), 10, 9), ((15,), 14, 13))

    def reset_state(self):
        self.q = [0, 0, 0, 0]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 10, 11, 12, 14, 15), mask(4, 7, 9, 13), 16)

    def settle(self, pin, old, new):
        for i, (ss, r, qp) in enumerate(self.L):
            if any(self.level[p] == 0 for p in ss):
                self.q[i] = 1
            elif self.level[r] == 0:
                self.q[i] = 0

    def read(self, pin):
        for i, (ss, r, qp) in enumerate(self.L):
            if pin == qp:
                return self.q[i]
        return self.level[pin]


class Parity280(Model):
    span = 14

    def classification(self):
        return (mask(1, 2, 4, 8, 9, 10, 11, 12, 13), mask(5, 6), 14)

    in_pins = {1, 2, 4, 8, 9, 10, 11, 12, 13}
    out_pins = {5, 6}

    def read(self, pin):
        n = sum(self.level[p] for p in (8, 9, 10, 11, 12, 13, 1, 2, 4))
        if pin == 6:
            return n & 1
        if pin == 5:
            return 1 - (n & 1)
        return self.level[pin]


class SyncCounterSyncClear(Model):
    """74HC162 (mod 10) / 74HC163 (mod 16): synchronous clear."""

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.name = "74HC162" if mod == 10 else "74HC163"
        self.q = 6  # arbitrary: entries must establish state

    def reset_state(self):
        self.q = 6

    def data(self):
        return (self.level[3] | (self.level[4] << 1)
                | (self.level[5] << 2) | (self.level[6] << 3))

    def settle(self, pin, old, new):
        if pin == 2 and old == 0 and new == 1:
            if self.level[1] == 0:           # /CLR sync
                self.q = 0
            elif self.level[9] == 0:         # /LOAD sync
                self.q = self.data()
            elif self.level[7] == 1 and self.level[10] == 1:
                self.q = (self.q + 1) % self.mod

    def read(self, pin):
        if pin == 14:
            return self.q & 1
        if pin == 13:
            return (self.q >> 1) & 1
        if pin == 12:
            return (self.q >> 2) & 1
        if pin == 11:
            return (self.q >> 3) & 1
        if pin == 15:
            return 1 if (self.level[10] == 1 and self.q == self.mod - 1) else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10), mask(11, 12, 13, 14, 15), 16)


class Shift164(Model):
    name = "74HC164"
    span = 14
    OUT = (3, 4, 5, 6, 10, 11, 12, 13)

    def __init__(self):
        super().__init__()
        self.stages = [0] * 8

    def reset_state(self):
        self.stages = [0] * 8

    def settle(self, pin, old, new):
        if self.level[9] == 0:
            self.stages = [0] * 8
        elif pin == 8 and old == 0 and new == 1:
            self.stages = [self.level[1] & self.level[2]] + self.stages[:7]

    def read(self, pin):
        if pin in self.OUT:
            return 0 if self.level[9] == 0 else self.stages[self.OUT.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 8, 9), mask(3, 4, 5, 6, 10, 11, 12, 13), 14)


class PISO166(Model):
    name = "74HC166"
    LOAD = (2, 3, 4, 5, 10, 11, 12, 14)   # stages A..H

    def __init__(self):
        super().__init__()
        self.stages = [0] * 8
        self.eff = 0

    def reset_state(self):
        self.stages = [0] * 8
        self.eff = 0

    def settle(self, pin, old, new):
        if self.level[9] == 0:               # /CLR async
            self.stages = [0] * 8
        eff = 1 if (self.level[7] == 1 or self.level[6] == 1) else 0
        if eff == 1 and self.eff == 0 and self.level[9] == 1:
            if self.level[15] == 0:          # sync parallel load
                self.stages = [self.level[p] for p in self.LOAD]
            else:
                self.stages = [self.level[1]] + self.stages[:7]
        self.eff = eff

    def read(self, pin):
        if pin == 13:
            return 0 if self.level[9] == 0 else self.stages[7]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15), mask(13), 16)


class HexD174(Model):
    name = "74HC174"
    DP = (3, 4, 6, 11, 13, 14)
    QP = (2, 5, 7, 10, 12, 15)

    def __init__(self):
        super().__init__()
        self.qs = [0] * 6

    def reset_state(self):
        self.qs = [0] * 6

    def settle(self, pin, old, new):
        if self.level[1] == 0:
            self.qs = [0] * 6
        elif pin == 9 and old == 0 and new == 1:
            self.qs = [self.level[p] for p in self.DP]

    def read(self, pin):
        if pin in self.QP:
            return 0 if self.level[1] == 0 else self.qs[self.QP.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 3, 4, 6, 9, 11, 13, 14), mask(2, 5, 7, 10, 12, 15), 16)


class Reg173(Model):
    DP = (14, 13, 12, 11)   # 1D..4D
    QP = (3, 4, 5, 6)

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "74HC173"
        self.y_out = y_classified_output
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        if self.level[15] == 1:              # CLR async, active HIGH
            self.qs = [0] * 4
        elif (pin == 7 and old == 0 and new == 1
              and self.level[9] == 0 and self.level[10] == 0):
            self.qs = [self.level[p] for p in self.DP]

    def read(self, pin):
        if pin in self.QP:
            if self.level[15] == 1:
                return 0
            if self.level[1] == 1 or self.level[2] == 1:
                return "Z"
            return self.qs[self.QP.index(pin)]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 7, 9, 10, 11, 12, 13, 14, 15), mask(3, 4, 5, 6), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class Shift194(Model):
    name = "74HC194"
    QP = (15, 14, 13, 12)   # Q0..Q3

    def __init__(self):
        super().__init__()
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        if self.level[1] == 0:
            self.qs = [0] * 4
        elif pin == 11 and old == 0 and new == 1:
            mode = (self.level[10] << 1) | self.level[9]
            if mode == 3:
                self.qs = [self.level[3], self.level[4],
                           self.level[5], self.level[6]]
            elif mode == 1:
                self.qs = [self.level[2], self.qs[0], self.qs[1], self.qs[2]]
            elif mode == 2:
                self.qs = [self.qs[1], self.qs[2], self.qs[3], self.level[7]]

    def read(self, pin):
        if pin in self.QP:
            return 0 if self.level[1] == 0 else self.qs[self.QP.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11), mask(12, 13, 14, 15), 16)


class Shift195(Model):
    name = "74HC195"
    QP = (15, 14, 13, 12)   # Q0..Q3

    def __init__(self):
        super().__init__()
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        if self.level[1] == 0:
            self.qs = [0] * 4
        elif pin == 10 and old == 0 and new == 1:
            if self.level[9] == 0:           # /PE: parallel load
                self.qs = [self.level[4], self.level[5],
                           self.level[6], self.level[7]]
            else:
                q0 = ((self.level[2] & (1 - self.qs[0]))
                      | (self.level[3] & self.qs[0]))
                self.qs = [q0, self.qs[0], self.qs[1], self.qs[2]]

    def read(self, pin):
        if pin == 11:
            return 1 if self.level[1] == 0 else 1 - self.qs[3]
        if pin in self.QP:
            return 0 if self.level[1] == 0 else self.qs[self.QP.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10), mask(11, 12, 13, 14, 15), 16)


class Mux251(Model):
    IP = (4, 3, 2, 1, 15, 14, 13, 12)   # I0..I7

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "74HC251"
        self.y_out = y_classified_output

    def read(self, pin):
        if pin in (5, 6):
            if self.level[7] == 1:
                return "Z"
            sel = ((self.level[9] << 2) | (self.level[10] << 1)
                   | self.level[11])
            v = self.level[self.IP[sel]]
            return v if pin == 5 else 1 - v
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 3, 4, 7, 9, 10, 11, 12, 13, 14, 15), mask(5, 6), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class Mux253(Model):
    I1 = (6, 5, 4, 3)
    I2 = (10, 11, 12, 13)

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "74HC253"
        self.y_out = y_classified_output

    def read(self, pin):
        sel = (self.level[2] << 1) | self.level[14]
        if pin == 7:
            return "Z" if self.level[1] == 1 else self.level[self.I1[sel]]
        if pin == 9:
            return "Z" if self.level[15] == 1 else self.level[self.I2[sel]]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 3, 4, 5, 6, 10, 11, 12, 13, 14, 15), mask(7, 9), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class MuxTri257(Model):
    CH = [(2, 3, 4), (5, 6, 7), (11, 10, 9), (14, 13, 12)]

    def __init__(self, invert, y_classified_output=False):
        super().__init__()
        self.invert = invert
        self.y_out = y_classified_output
        self.name = "74HC258" if invert else "74HC257"

    def read(self, pin):
        for i0, i1, y in self.CH:
            if pin == y:
                if self.level[15] == 1:
                    return "Z"
                v = self.level[i1] if self.level[1] == 1 else self.level[i0]
                return 1 - v if self.invert else v
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 3, 5, 6, 10, 11, 13, 14, 15), mask(4, 7, 9, 12), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class Seg47(Model):
    PAT = {0: (13, 12, 11, 10, 9, 15), 1: (12, 11), 2: (13, 12, 10, 9, 14),
           3: (13, 12, 11, 10, 14), 4: (12, 11, 15, 14),
           5: (13, 11, 10, 15, 14), 6: (11, 10, 9, 15, 14),
           7: (13, 12, 11), 8: (13, 12, 11, 10, 9, 15, 14),
           9: (13, 12, 11, 15, 14)}
    SEG = (9, 10, 11, 12, 13, 14, 15)

    def __init__(self, seg_classified_output=False):
        super().__init__()
        self.name = "74HC47"
        self.seg_out = seg_classified_output

    def bcd(self):
        return (self.level[7] | (self.level[1] << 1)
                | (self.level[2] << 2) | (self.level[6] << 3))

    def read(self, pin):
        if pin in self.SEG:
            if self.level[4] == 0:           # BI: outputs off
                return "Z"
            if self.level[3] == 0:           # lamp test: all sink
                return 0
            code = self.bcd()
            if self.level[5] == 0 and code == 0:
                return "Z"
            if code > 9:
                return "Z"
            return 0 if pin in self.PAT[code] else "Z"
        return self.level[pin]

    def classification(self):
        if self.seg_out:
            return (mask(1, 2, 3, 4, 5, 6, 7), mask(9, 10, 11, 12, 13, 14, 15), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class Seg48(Model):
    PAT = Seg47.PAT
    SEG = (9, 10, 11, 12, 13, 14, 15)
    name = "74HC48"

    def bcd(self):
        return (self.level[7] | (self.level[1] << 1)
                | (self.level[2] << 2) | (self.level[6] << 3))

    def read(self, pin):
        if pin in self.SEG:
            if self.level[4] == 0:
                return 0
            if self.level[3] == 0:
                return 1
            code = self.bcd()
            if self.level[5] == 0 and code == 0:
                return 0
            if code > 9:
                return 0
            return 1 if pin in self.PAT[code] else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7), mask(9, 10, 11, 12, 13, 14, 15), 16)


class HexBuf(Model):
    AP = (2, 4, 6, 10, 12, 14)
    YP = (3, 5, 7, 9, 11, 13)

    def __init__(self, invert, split, y_classified_output=False):
        super().__init__()
        self.invert = invert
        self.split = split
        self.y_out = y_classified_output
        self.name = "HexBuf"

    def read(self, pin):
        if pin in self.YP:
            i = self.YP.index(pin)
            if self.split:
                en = self.level[1] == 0 if i < 4 else self.level[15] == 0
            else:
                en = self.level[1] == 0 and self.level[15] == 0
            if not en:
                return "Z"
            v = self.level[self.AP[i]]
            return 1 - v if self.invert else v
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 4, 6, 10, 12, 14, 15), mask(3, 5, 7, 9, 11, 13), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class DualCounter393(Model):
    name = "74HC393"
    span = 14

    def __init__(self):
        super().__init__()
        self.c1 = 0
        self.c2 = 0

    def reset_state(self):
        self.c1 = 0
        self.c2 = 0

    def settle(self, pin, old, new):
        if self.level[2] == 1:
            self.c1 = 0
        if self.level[12] == 1:
            self.c2 = 0
        if pin == 1 and old == 1 and new == 0 and self.level[2] == 0:
            self.c1 = (self.c1 + 1) % 16
        if pin == 13 and old == 1 and new == 0 and self.level[12] == 0:
            self.c2 = (self.c2 + 1) % 16

    def read(self, pin):
        c1 = 0 if self.level[2] == 1 else self.c1
        c2 = 0 if self.level[12] == 1 else self.c2
        if pin in (3, 4, 5, 6):
            return (c1 >> (pin - 3)) & 1
        if pin in (11, 10, 9, 8):
            return (c2 >> (11 - pin)) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 12, 13), mask(3, 4, 5, 6, 8, 9, 10, 11), 14)


class AOI4085(Model):
    span = 14
    # ((pair1), (pair2), inhibit, out)
    G = (((1, 2), (12, 13), 10, 3), ((5, 6), (8, 9), 11, 4))

    def read(self, pin):
        for (a, b), (c, d), inh, out in self.G:
            if pin == out:
                if self.level[inh] == 1:
                    return 0
                return 0 if ((self.level[a] & self.level[b])
                             | (self.level[c] & self.level[d])) else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 5, 6, 8, 9, 10, 11, 12, 13), mask(3, 4), 14)


class AOI4086(Model):
    span = 14

    def read(self, pin):
        if pin == 3:
            pairs = ((1, 2), (12, 13), (5, 6), (8, 9))
            if self.level[10] == 1 or self.level[11] == 0:
                return 0
            return 0 if any(self.level[a] & self.level[b]
                            for a, b in pairs) else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 5, 6, 8, 9, 10, 11, 12, 13), mask(3), 14)


class TrueComp4041(Model):
    span = 14
    CH = ((3, 1, 2), (4, 6, 5), (10, 8, 9), (11, 13, 12))  # (A, Q, /Q)

    def read(self, pin):
        for a, q, nq in self.CH:
            if pin == q:
                return self.level[a]
            if pin == nq:
                return 1 - self.level[a]
        return self.level[pin]

    def classification(self):
        return (mask(3, 4, 10, 11), mask(1, 2, 5, 6, 8, 9, 12, 13), 14)


class DualD4013(Model):
    span = 14
    # (D, CLK, R, S, Q, /Q)
    FF = ((5, 3, 4, 6, 1, 2), (9, 11, 10, 8, 13, 12))

    def __init__(self):
        super().__init__()
        self.q = [0, 0]

    def reset_state(self):
        self.q = [0, 0]

    def settle(self, pin, old, new):
        for i, (d, clk, r, s_, q, nq) in enumerate(self.FF):
            if self.level[s_] == 1:
                self.q[i] = 1
            elif self.level[r] == 1:
                self.q[i] = 0
            elif pin == clk and old == 0 and new == 1:
                self.q[i] = self.level[d]

    def read(self, pin):
        for i, (d, clk, r, s_, q, nq) in enumerate(self.FF):
            if pin == q or pin == nq:
                if self.level[s_] == 1 and self.level[r] == 1:
                    return 1
                if self.level[s_] == 1:
                    v = 1
                elif self.level[r] == 1:
                    v = 0
                else:
                    v = self.q[i]
                return v if pin == q else 1 - v
        return self.level[pin]

    def classification(self):
        return (mask(3, 4, 5, 6, 8, 9, 10, 11), mask(1, 2, 12, 13), 14)


class Decoder4028(Model):
    Q = (3, 14, 2, 15, 1, 6, 7, 4, 9, 5)   # Q0..Q9 pins

    def read(self, pin):
        code = (self.level[10] | (self.level[13] << 1)
                | (self.level[12] << 2) | (self.level[11] << 3))
        if pin in self.Q:
            return 1 if code < 10 and self.Q[code] == pin else 0
        return self.level[pin]

    def classification(self):
        return (mask(10, 11, 12, 13), mask(1, 2, 3, 4, 5, 6, 7, 9, 14, 15), 16)


class Decoder4555(Model):
    def read(self, pin):
        if pin in (4, 5, 6, 7):
            if self.level[1]:
                return 0
            sel = self.level[2] | (self.level[3] << 1)
            return 1 if (4, 5, 6, 7)[sel] == pin else 0
        if pin in (9, 10, 11, 12):
            if self.level[15]:
                return 0
            sel = self.level[14] | (self.level[13] << 1)
            return 1 if (12, 11, 10, 9)[sel] == pin else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 13, 14, 15), mask(4, 5, 6, 7, 9, 10, 11, 12), 16)


CDG = [((1, 2), 3), ((5, 6), 4), ((8, 9), 10), ((12, 13), 11)]  # CD quad-gate layout

class DualShift4015(Model):
    # (CLK, DATA, RST, (Q1, Q2, Q3, Q4))
    REG = ((9, 7, 6, (5, 4, 3, 10)), (1, 15, 14, (13, 12, 11, 2)))

    def __init__(self):
        super().__init__()
        self.st = [[0] * 4, [0] * 4]

    def reset_state(self):
        self.st = [[0] * 4, [0] * 4]

    def settle(self, pin, old, new):
        for i, (clk, data, rst, qp) in enumerate(self.REG):
            if self.level[rst] == 1:
                self.st[i] = [0] * 4
            elif pin == clk and old == 0 and new == 1:
                self.st[i] = [self.level[data]] + self.st[i][:3]

    def read(self, pin):
        for i, (clk, data, rst, qp) in enumerate(self.REG):
            if pin in qp:
                if self.level[rst] == 1:
                    return 0
                return self.st[i][qp.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 6, 7, 9, 14, 15), mask(2, 3, 4, 5, 10, 11, 12, 13), 16)


class Counter4017(Model):
    QP = (3, 2, 4, 7, 10, 1, 5, 6, 9, 11)   # Q0..Q9 pins

    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[15] == 1:
            self.count = 0
        elif pin == 14 and old == 0 and new == 1 and self.level[13] == 0:
            self.count = (self.count + 1) % 10
        elif pin == 13 and old == 1 and new == 0 and self.level[14] == 1:
            self.count = (self.count + 1) % 10

    def read(self, pin):
        c = 0 if self.level[15] == 1 else self.count
        if pin == 12:
            return 1 if c < 5 else 0
        if pin in self.QP:
            return 1 if self.QP[c] == pin else 0
        return self.level[pin]

    def classification(self):
        return (mask(13, 14, 15), mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12), 16)


class RippleCounter(Model):
    """CD4020B / CD4040B: falling-edge ripple counter, RST HIGH."""

    def __init__(self, qpins):
        super().__init__()
        self.qpins = qpins   # {stage number (1-based): pin}
        self.count = 0
        self.name = "RippleCounter"

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[11] == 1:
            self.count = 0
        elif pin == 10 and old == 1 and new == 0:
            self.count += 1

    def read(self, pin):
        c = 0 if self.level[11] == 1 else self.count
        for stage, p in self.qpins.items():
            if p == pin:
                return (c >> (stage - 1)) & 1
        return self.level[pin]

    def classification(self):
        return (mask(10, 11), mask(1, 2, 3, 4, 5, 6, 7, 9, 12, 13, 14, 15), 16)


class PISO4021(Model):
    LOAD = (7, 6, 5, 4, 13, 14, 15, 1)   # P1..P8

    def __init__(self, sync_load=False):
        super().__init__()
        self.sync_load = sync_load
        self.name = "CD4014B" if sync_load else "CD4021B"
        self.stages = [0] * 8

    def reset_state(self):
        self.stages = [0] * 8

    def settle(self, pin, old, new):
        if not self.sync_load and self.level[9] == 1:
            self.stages = [self.level[p] for p in self.LOAD]
        elif pin == 10 and old == 0 and new == 1:
            if self.sync_load and self.level[9] == 1:
                self.stages = [self.level[p] for p in self.LOAD]
            elif self.level[9] == 0:
                self.stages = [self.level[11]] + self.stages[:7]

    def read(self, pin):
        if pin == 2:
            return self.stages[5]
        if pin == 12:
            return self.stages[6]
        if pin == 3:
            return self.stages[7]
        return self.level[pin]

    def classification(self):
        return (mask(1, 4, 5, 6, 7, 9, 10, 11, 13, 14, 15), mask(2, 3, 12), 16)


SEG7 = {0: (10, 12, 13, 9, 11, 6), 1: (12, 13), 2: (10, 12, 9, 11, 7),
        3: (10, 12, 13, 9, 7), 4: (12, 13, 6, 7), 5: (10, 13, 9, 6, 7),
        6: (10, 13, 9, 11, 6, 7), 7: (10, 12, 13),
        8: (10, 12, 13, 9, 11, 6, 7), 9: (10, 12, 13, 9, 6, 7)}
SEG_PINS = (6, 7, 9, 10, 11, 12, 13)


class SegCounter4026(Model):
    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[15] == 1:
            self.count = 0
        elif pin == 1 and old == 0 and new == 1 and self.level[2] == 0:
            self.count = (self.count + 1) % 10

    def read(self, pin):
        c = 0 if self.level[15] == 1 else self.count
        if pin in SEG_PINS:
            if self.level[3] == 0:
                return 0
            return 1 if pin in SEG7[c] else 0
        if pin == 4:
            return self.level[3]
        if pin == 5:
            return 1 if c < 5 else 0
        if pin == 14:   # ungated c segment
            return 1 if 13 in SEG7[c] else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 15), mask(4, 5, 6, 7, 9, 10, 11, 12, 13, 14), 16)


class SegCounter4033(Model):
    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[15] == 1:
            self.count = 0
        elif pin == 1 and old == 0 and new == 1 and self.level[2] == 0:
            self.count = (self.count + 1) % 10

    def read(self, pin):
        c = 0 if self.level[15] == 1 else self.count
        if pin in SEG_PINS:
            if self.level[14] == 1:
                return 1
            if self.level[3] == 0 and c == 0:
                return 0
            return 1 if pin in SEG7[c] else 0
        if pin == 4:   # RBO
            return 0 if (self.level[3] == 0 and c == 0) else 1
        if pin == 5:
            return 1 if c < 5 else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 14, 15), mask(4, 5, 6, 7, 9, 10, 11, 12, 13), 16)


class Counter4029(Model):
    name = "CD4029B"
    JAM = (4, 12, 13, 3)     # J1..J4
    QP = (6, 11, 14, 2)      # Q1..Q4

    def __init__(self):
        super().__init__()
        self.q = 0

    def reset_state(self):
        self.q = 0

    def jam(self):
        return sum(self.level[p] << i for i, p in enumerate(self.JAM))

    def settle(self, pin, old, new):
        if self.level[1] == 1:
            self.q = self.jam()
        elif pin == 15 and old == 0 and new == 1 and self.level[5] == 0:
            mod = 16 if self.level[9] == 1 else 10
            if self.level[10] == 1:
                self.q = (self.q + 1) % mod
            else:
                self.q = (self.q - 1) % mod

    def read(self, pin):
        q = self.jam() if self.level[1] == 1 else self.q
        if pin in self.QP:
            return (q >> self.QP.index(pin)) & 1
        if pin == 7:   # /CARRY OUT
            mod = 16 if self.level[9] == 1 else 10
            term = (q == mod - 1) if self.level[10] == 1 else (q == 0)
            return 0 if (self.level[5] == 0 and term) else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 3, 4, 5, 9, 10, 12, 13, 15), mask(2, 6, 7, 11, 14), 16)


class PresetCounter4510(Model):
    JAM = (4, 12, 13, 3)
    QP = (6, 11, 14, 2)

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.name = "CD4510B" if mod == 10 else "CD4516B"
        self.q = 0

    def reset_state(self):
        self.q = 0

    def jam(self):
        return sum(self.level[p] << i for i, p in enumerate(self.JAM))

    def settle(self, pin, old, new):
        if self.level[9] == 1:
            self.q = 0
        elif self.level[1] == 1:
            self.q = self.jam()
        elif pin == 15 and old == 0 and new == 1 and self.level[5] == 0:
            if self.level[10] == 1:
                self.q = (self.q + 1) % self.mod
            else:
                self.q = (self.q - 1) % self.mod

    def read(self, pin):
        if self.level[9] == 1:
            q = 0
        elif self.level[1] == 1:
            q = self.jam()
        else:
            q = self.q
        if pin in self.QP:
            return (q >> self.QP.index(pin)) & 1
        if pin == 7:   # CARRY OUT: modelled, never asserted by vectors
            term = (q == self.mod - 1) if self.level[10] == 1 else (q == 0)
            return 1 if term else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 3, 4, 5, 9, 10, 12, 13, 15), mask(2, 6, 7, 11, 14), 16)


class DualCounter4518(Model):
    # (CLK, EN, RST, (Q1..Q4 pins))
    REG = ((1, 2, 3, (4, 5, 6, 7)), (9, 10, 15, (11, 12, 13, 14)))

    def __init__(self, mod):
        super().__init__()
        self.mod = mod
        self.name = "CD4518B" if mod == 10 else "CD4520B"
        self.c = [0, 0]

    def reset_state(self):
        self.c = [0, 0]

    def settle(self, pin, old, new):
        for i, (clk, en, rst, qp) in enumerate(self.REG):
            if self.level[rst] == 1:
                self.c[i] = 0
            elif pin == clk and old == 0 and new == 1 and self.level[en] == 1:
                self.c[i] = (self.c[i] + 1) % self.mod
            elif pin == en and old == 1 and new == 0 and self.level[clk] == 1:
                self.c[i] = (self.c[i] + 1) % self.mod

    def read(self, pin):
        for i, (clk, en, rst, qp) in enumerate(self.REG):
            if pin in qp:
                c = 0 if self.level[rst] == 1 else self.c[i]
                return (c >> qp.index(pin)) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 9, 10, 15), mask(4, 5, 6, 7, 11, 12, 13, 14), 16)


class Latch4042(Model):
    DP = (4, 7, 13, 14)
    QP = (2, 10, 11, 1)
    NQP = (3, 9, 12, 15)

    def __init__(self):
        super().__init__()
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        if self.level[5] == self.level[6]:   # transparent
            self.qs = [self.level[p] for p in self.DP]

    def read(self, pin):
        if self.level[5] == self.level[6]:
            qs = [self.level[p] for p in self.DP]
        else:
            qs = self.qs
        if pin in self.QP:
            return qs[self.QP.index(pin)]
        if pin in self.NQP:
            return 1 - qs[self.NQP.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(4, 5, 6, 7, 13, 14), mask(1, 2, 3, 9, 10, 11, 12, 15), 16)


class Latch4043(Model):
    # (S, R, Q)
    L = ((4, 3, 2), (6, 7, 9), (12, 11, 10), (14, 15, 1))

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "CD4043B"
        self.y_out = y_classified_output
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        for i, (sp, rp, qp) in enumerate(self.L):
            if self.level[rp] == 1:
                self.qs[i] = 0
            elif self.level[sp] == 1:
                self.qs[i] = 1

    def read(self, pin):
        for i, (sp, rp, qp) in enumerate(self.L):
            if pin == qp:
                if self.level[5] == 0:
                    return "Z"
                return self.qs[i]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(3, 4, 5, 6, 7, 11, 12, 14, 15), mask(1, 2, 9, 10), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15), 0, 16)


class Latch4044(Model):
    # (/S, /R, Q)
    L = ((3, 4, 13), (7, 6, 9), (11, 12, 10), (15, 14, 1))

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "CD4044B"
        self.y_out = y_classified_output
        self.qs = [0] * 4

    def reset_state(self):
        self.qs = [0] * 4

    def settle(self, pin, old, new):
        for i, (sp, rp, qp) in enumerate(self.L):
            if self.level[rp] == 0:
                self.qs[i] = 0
            elif self.level[sp] == 0:
                self.qs[i] = 1

    def read(self, pin):
        for i, (sp, rp, qp) in enumerate(self.L):
            if pin == qp:
                if self.level[5] == 0:
                    return "Z"
                return self.qs[i]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(3, 4, 5, 6, 7, 11, 12, 14, 15), mask(1, 9, 10, 13), 16)
        return (mask(1, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


class Shift4094(Model):
    QP = (4, 5, 6, 7, 14, 13, 12, 11)   # Q1..Q8 pins

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "CD4094B"
        self.y_out = y_classified_output
        self.stages = [0] * 8
        self.latch = [0] * 8
        self.qsp = 0

    def reset_state(self):
        self.stages = [0] * 8
        self.latch = [0] * 8
        self.qsp = 0

    def settle(self, pin, old, new):
        if pin == 3 and old == 0 and new == 1:
            self.stages = [self.level[2]] + self.stages[:7]
        if pin == 3 and old == 1 and new == 0:
            self.qsp = self.stages[7]
        if self.level[1] == 1:
            self.latch = list(self.stages)

    def read(self, pin):
        if pin in self.QP:
            if self.level[15] == 0:
                return "Z"
            return self.latch[self.QP.index(pin)]
        if pin == 9:
            return self.stages[7]
        if pin == 10:
            return self.qsp
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 2, 3, 15), mask(4, 5, 6, 7, 9, 10, 11, 12, 13, 14), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 11, 12, 13, 14, 15), mask(9, 10), 16)


class Buf4502(Model):
    CH = ((3, 5), (6, 7), (1, 2), (10, 9), (13, 11), (15, 14))  # (D, Q)

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.name = "CD4502B"
        self.y_out = y_classified_output

    def read(self, pin):
        for d, q in self.CH:
            if pin == q:
                if self.level[4] == 1:
                    return "Z"
                if self.level[12] == 1:
                    return 0
                return 1 - self.level[d]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 3, 4, 6, 10, 12, 13, 15), mask(2, 5, 7, 9, 11, 14), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


MODELS = [
    (Counter192or193(16), "193"),
    (Counter192or193(10), "192"),
    (Counter191(), "191"),
    (NonCounter(), None),
    (QuadGate("74HC00", QG_PAIRS, NAND, QG_IN, QG_OUT), "00"),
    (QuadGate("74HC08", QG_PAIRS, AND, QG_IN, QG_OUT), "08"),
    (QuadGate("74HC32", QG_PAIRS, OR, QG_IN, QG_OUT), "32"),
    (QuadGate("74HC86", QG_PAIRS, XOR, QG_IN, QG_OUT), "86"),
    # A genuine 132 is the same chip to the vectors as a 00:
    # both must land on the single twin entry (base "00").
    (QuadGate("74HC132", QG_PAIRS, NAND, QG_IN, QG_OUT), "00"),
    (QuadGate("74HC02", N02_PAIRS, NOR, N02_IN, N02_OUT), "02"),
    (HexInverter(), "04"),
    (TriBuffer("74HC125", oe_active_high=False), "125"),
    (TriBuffer("74HC126", oe_active_high=True), "126"),
    # Tri-state outputs that happened to classify as OUTPUT at
    # Stage 3 (enables floated active): the rule must still match.
    (TriBuffer("74HC125 (Y=OUTPUT)", oe_active_high=False, y_classified_output=True), "125"),
    (TriBuffer("74HC126 (Y=OUTPUT)", oe_active_high=True, y_classified_output=True), "126"),
    # Batch A (owner's list completion)
    (Decoder138(), "138"),
    (Mux157(False), "157"),
    (Mux157(True), "158"),
    (SyncCounter160(10), "160"),
    (SyncCounter160(16), "161"),
    (PISO165(), "165"),
    (QuadD175(), "175"),
    (SIPO595(), "595"),
    (SIPO595(y_classified_output=True), "595"),
    (DualD74(), "74"),
    (DualJK112(), "112"),
    (Counter4060(), "4060"),
    (Seg4511(), "4511"),
    (Seg4543(), "4543"),
    # Batch B-74 (combinational)
    (CombGate([((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)],
              lambda b: 0 if all(b) else 1), "10"),
    (CombGate([((1, 2, 13), 12), ((3, 4, 5), 6), ((9, 10, 11), 8)],
              lambda b: 0 if any(b) else 1), "27"),
    (CombGate([((3, 4, 5), 6), ((1, 2, 8), 9), ((11, 12, 13), 10)],
              lambda b: 1 if any(b) else 0), "4075"),
    (CombGate([((1, 2, 4, 5), 6), ((9, 10, 12, 13), 8)],
              lambda b: 0 if all(b) else 1), "20"),
    (CombGate([((1, 2, 4, 5), 6), ((9, 10, 12, 13), 8)],
              lambda b: 1 if all(b) else 0), "21"),
    (CombGate([((1, 2, 3, 4, 5, 6, 11, 12), 8)],
              lambda b: 0 if all(b) else 1), "30"),
    (Decoder42(), "42"),
    (Comparator85(), "85"),
    (Decoder139(), "139"),
    (Demux155(), "155"),
    (Demux155(od=True), "156"),
    (Latch279(), "279"),
    (Parity280(), "280"),
    # Batch B-74 (sequential / tri-state / decoders)
    (SyncCounterSyncClear(10), "162"),
    (SyncCounterSyncClear(16), "163"),
    (Shift164(), "164"),
    (PISO166(), "166"),
    (HexD174(), "174"),
    (Reg173(), "173"),
    (Reg173(y_classified_output=True), "173"),
    (Shift194(), "194"),
    (Shift195(), "195"),
    (Mux251(), "251"),
    (Mux251(y_classified_output=True), "251"),
    (Mux253(), "253"),
    (Mux253(y_classified_output=True), "253"),
    (MuxTri257(False), "257"),
    (MuxTri257(False, y_classified_output=True), "257"),
    (MuxTri257(True), "258"),
    (MuxTri257(True, y_classified_output=True), "258"),
    (Seg47(), "47"),
    (Seg47(seg_classified_output=True), "47"),
    (Seg48(), "48"),
    (HexBuf(False, False), "365"),
    (HexBuf(False, False, y_classified_output=True), "365"),
    (HexBuf(True, False), "366"),
    (HexBuf(True, False, y_classified_output=True), "366"),
    (HexBuf(False, True), "367"),
    (HexBuf(False, True, y_classified_output=True), "367"),
    (HexBuf(True, True), "368"),
    (HexBuf(True, True, y_classified_output=True), "368"),
    (DualCounter393(), "393"),
    # Batch B-CD (combinational + latches)
    (CombGate(CDG, lambda b: 0 if all(b) else 1), "4011"),
    (CombGate(CDG, lambda b: 0 if all(b) else 1), "4011"),  # CD4093B twin
    (CombGate([((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
              lambda b: 0 if all(b) else 1), "4012"),
    (CombGate([((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
              lambda b: 0 if all(b) else 1), "4023"),
    (CombGate([((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
              lambda b: 0 if any(b) else 1), "4025"),
    (CombGate(CDG, lambda b: b[0] ^ b[1]), "4030"),
    (CombGate(CDG, lambda b: b[0] ^ b[1]), "4030"),          # CD4070B twin
    (CombGate(CDG, lambda b: 1 if any(b) else 0), "4071"),
    (CombGate(CDG, lambda b: 1 - (b[0] ^ b[1])), "4077"),
    (CombGate(CDG, lambda b: 1 if all(b) else 0), "4081"),
    (CombGate([((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
              lambda b: 1 if all(b) else 0), "4082"),
    (AOI4085(), "4085"),
    (AOI4086(), "4086"),
    (TrueComp4041(), "4041"),
    (DualD4013(), "4013"),
    (Decoder4028(), "4028"),
    (Decoder4555(), "4555"),
    (Decoder139(), "139"),          # CD4556B: vector-identical to 74HC139
    (HexInverter(), "04"),          # CD4069UB: hex-inverter twin layout
    (HexInverter(), "04"),          # CD4584B: same layout and function
    # Batch B-CD (sequential)
    (DualShift4015(), "4015"),
    (Counter4017(), "4017"),
    (RippleCounter({1: 9, 4: 7, 5: 5, 6: 4, 7: 6, 8: 13, 9: 12,
                    10: 14, 11: 15, 12: 1, 13: 2, 14: 3}), "4020"),
    (RippleCounter({1: 9, 2: 7, 3: 6, 4: 5, 5: 3, 6: 2, 7: 4, 8: 13,
                    9: 12, 10: 14, 11: 15, 12: 1}), "4040"),
    (PISO4021(), "4021"),
    (PISO4021(sync_load=True), "4014"),
    (SegCounter4026(), "4026"),
    (SegCounter4033(), "4033"),
    (Counter4029(), "4029"),
    (PresetCounter4510(10), "4510"),
    (PresetCounter4510(16), "4516"),
    (DualCounter4518(10), "4518"),
    (DualCounter4518(16), "4520"),
    (Latch4042(), "4042"),
    (Latch4043(), "4043"),
    (Latch4043(y_classified_output=True), "4043"),
    (Latch4044(), "4044"),
    (Latch4044(y_classified_output=True), "4044"),
    (Shift4094(), "4094"),
    (Shift4094(y_classified_output=True), "4094"),
    (Buf4502(), "4502"),
    (Buf4502(y_classified_output=True), "4502"),
]

EXPECTED_NAMES_CMOS = {
    "193": "74HC-class 193 (CMOS; HC not confirmed)",
    "192": "74HC-class 192 (CMOS; HC not confirmed)",
    "191": "74HC-class 191 (CMOS; HC not confirmed)",
    "00": "74HC-class 00 / 132 (NAND; Schmitt split not available)",
    "08": "74HC-class 08 (AND)",
    "32": "74HC-class 32 (OR)",
    "86": "74HC-class 86 (XOR)",
    "02": "74HC-class 02 (NOR)",
    "04": "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)",
    "125": "74HC-class 125 (tri-state buffer, OE low)",
    "126": "74HC-class 126 (tri-state buffer, OE high)",
    "138": "74HC-class 138 (3-to-8 decoder)",
    "157": "74HC-class 157 (quad 2-to-1 mux)",
    "160": "74HC-class 160 (BCD counter)",
    "161": "74HC-class 161 (binary counter)",
    "165": "74HC-class 165 (PISO shift register)",
    "175": "74HC-class 175 (quad D flip-flop)",
    "595": "74HC-class 595 (SIPO shift register)",
    "74": "74HC-class 74 (dual D flip-flop)",
    "112": "74HC-class 112 (dual JK flip-flop)",
    "4060": "CD4060B (14-stage counter)",
    "4511": "CD4511B (BCD-7seg decoder)",
    "4543": "CD4543B (BCD-7seg LCD decoder)",
    "10": "74HC-class 10 (triple 3-in NAND)",
    "27": "74HC-class 27 (triple 3-in NOR)",
    "4075": "74HC-class 4075 (triple 3-in OR)",
    "20": "74HC-class 20 (dual 4-in NAND)",
    "21": "74HC-class 21 (dual 4-in AND)",
    "30": "74HC-class 30 (8-in NAND)",
    "42": "74HC-class 42 (BCD-decimal decoder)",
    "85": "74HC-class 85 (4-bit comparator)",
    "139": "74HC-class 139 (dual 2-to-4 decoder /4556)",
    "155": "74HC-class 155 (dual 2-to-4 demux)",
    "156": "74HC-class 156 (dual demux, open-drain)",
    "158": "74HC-class 158 (quad 2-to-1 mux, inv)",
    "279": "74HC-class 279 (quad SR latch)",
    "280": "74HC-class 280 (9-bit parity gen)",
    "162": "74HC-class 162 (BCD counter, sync clear)",
    "163": "74HC-class 163 (binary counter, sync clear)",
    "164": "74HC-class 164 (8-bit SIPO shift reg)",
    "166": "74HC-class 166 (8-bit PISO shift reg)",
    "174": "74HC-class 174 (hex D flip-flop)",
    "173": "74HC-class 173 (quad D register, tri)",
    "194": "74HC-class 194 (4-bit universal shift)",
    "195": "74HC-class 195 (4-bit shift reg, J/K)",
    "251": "74HC-class 251 (8-to-1 mux, tri)",
    "253": "74HC-class 253 (dual 4-to-1 mux, tri)",
    "257": "74HC-class 257 (quad 2-to-1 mux, tri)",
    "258": "74HC-class 258 (quad mux tri, inv)",
    "47": "74HC-class 47 (BCD-7seg dec, act-L)",
    "48": "74HC-class 48 (BCD-7seg decoder)",
    "365": "74HC-class 365 (hex buffer, tri)",
    "366": "74HC-class 366 (hex buffer inv, tri)",
    "367": "74HC-class 367 (hex buffer tri split)",
    "368": "74HC-class 368 (hex buf inv tri spl)",
    "393": "74HC-class 393 (dual 4-bit counter)",
    "4011": "CD4011B (quad NAND (4011/4093))",
    "4012": "CD4012B (dual 4-in NAND)",
    "4023": "CD4023B (triple 3-in NAND)",
    "4025": "CD4025B (triple 3-in NOR)",
    "4030": "CD4030B (quad XOR (4030/4070))",
    "4071": "CD4071B (quad OR)",
    "4077": "CD4077B (quad XNOR)",
    "4081": "CD4081B (quad AND)",
    "4082": "CD4082B (dual 4-in AND)",
    "4085": "CD4085B (dual AOI + inhibit)",
    "4086": "CD4086B (4-wide AOI, expandable)",
    "4041": "CD4041B (quad true/comp buffer)",
    "4013": "CD4013B (dual D flip-flop)",
    "4028": "CD4028B (BCD-decimal decoder)",
    "4555": "CD4555B (dual 1-of-4 decoder)",
    "4015": "CD4015B (dual 4-bit shift reg)",
    "4017": "CD4017B (decade counter)",
    "4020": "CD4020B (14-stage counter)",
    "4040": "CD4040B (12-stage counter)",
    "4021": "CD4021B (8-bit PISO shift reg)",
    "4014": "CD4014B (8-bit PISO, sync load)",
    "4026": "CD4026B (counter + 7seg dec)",
    "4033": "CD4033B (counter 7seg + RBI)",
    "4029": "CD4029B (preset up/down counter)",
    "4510": "CD4510B (preset BCD up/down)",
    "4516": "CD4516B (preset binary up/down)",
    "4518": "CD4518B (dual BCD counter)",
    "4520": "CD4520B (dual binary counter)",
    "4042": "CD4042B (quad D latch)",
    "4043": "CD4043B (quad SR latch, tri)",
    "4044": "CD4044B (quad SR latch tri, AL)",
    "4094": "CD4094B (shift + latch, tri)",
    "4502": "CD4502B (hex inverter, strobed)",
}
EXPECTED_MODULUS = {"193": 16, "192": 10, "191": 16}


def main():
    failures = 0

    def check(ok, label, detail=""):
        nonlocal failures
        failures += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail and not ok else ""))

    for entry in LIB:
        base = entry[1]
        check(list(entry[7]) == list(GOLDEN[base]),
              f"packed C stream for {base} decodes to the golden stream",
              f"decoded {entry[7]} != golden {GOLDEN[base]}")

    for model, expected in MODELS:
        cls_in, cls_out, _ = model.classification()
        passed = []
        modulus_seen = {}
        for entry in LIB:
            fresh = model.__class__.__new__(model.__class__)
            # rebuild a pristine model of the same kind for each entry
            fresh.__dict__.update(model.__dict__)
            fresh.level = {p: 0 for p in range(1, 17)}
            if hasattr(fresh, "reset_state"):
                fresh.reset_state()
            if isinstance(fresh, (Counter192or193, Counter191)):
                fresh.q = 13
            e2 = Engine(fresh, cls_in, cls_out)
            if not e2.pattern_match(entry):
                continue
            if e2.run_entry(entry):
                passed.append(entry[1])
                modulus_seen[entry[1]] = e2.modulus
        want = [expected] if expected else []
        check(passed == want,
              f"{model.name}: identified as {expected or 'nothing'}",
              f"passed entries: {passed}")
        if expected in EXPECTED_NAMES_CMOS:
            got = compose_name(LABELS[expected], "CMOS")
            check(got == EXPECTED_NAMES_CMOS[expected],
                  f"{model.name}: composed name '{EXPECTED_NAMES_CMOS[expected]}'",
                  f"got '{got}'")
        if expected in EXPECTED_MODULUS:
            check(modulus_seen.get(expected) == EXPECTED_MODULUS[expected],
                  f"{model.name}: COUNT modulus {EXPECTED_MODULUS[expected]} recorded",
                  f"got {modulus_seen.get(expected)}")

    # Name-composition spot checks beyond the CMOS case.
    check(compose_name(LABELS["193"], "LS") == "74LS193",
          "naming: LS counter composes as 74LS193")
    check(compose_name(LABELS["193"], "CMOS").startswith("74HC-class 193"),
          "naming: CMOS counter composes as hedged 74HC-class 193")
    check(compose_name(LABELS["04"], "CMOS") == "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)",
          "naming: CMOS inverter composes as the full union")
    check(compose_name(LABELS["04"], "LS") ==
          "74LS04 / 74LS14 (Schmitt split not available)",
          "naming: LS inverter keeps the twin caveat")
    check(compose_name(LABELS["00"], "LS") ==
          "74LS00 / 74LS132 (Schmitt split not available)",
          "naming: LS quad NAND composes as the 00/132 twin")
    check(compose_name(LABELS["00"], "CMOS") ==
          "74HC-class 00 / 132 (NAND; Schmitt split not available)",
          "naming: CMOS quad NAND composes as the hedged 00/132 twin")

    total = "ALL PASS" if failures == 0 else f"{failures} FAILURES"
    print(f"\nsim_stage4: {total}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
