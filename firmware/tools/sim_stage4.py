#!/usr/bin/env python3
"""
sim_stage4.py — host-side mirror of the master's Stage 4
(firmware/master/main.c): the pattern matcher, the step engine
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
# C library parser — reads the packed data out of master/main.c
# (and, for slave-resident entries, common/library_slave.h) and
# decodes every entry from exactly the bytes its executor will
# see. Slave entries arrive as PK3 records; expand_record()
# below mirrors the slave's C expansion (slave.c img_expand)
# into the master's fetch image, which is then parsed field by
# field. The expansion here is a second implementation of the
# record format (the packer's own mirror is a third), so a
# format bug has to agree with itself twice to pass.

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


def _u8s(body):
    return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{2}),", body)]


def _u32s(body):
    return [int(x, 16) for x in re.findall(r"0x([0-9A-Fa-f]{8})u,", body)]


def _cstr(data, off):
    end = data.index(0, off)
    return bytes(data[off:end]).decode(), end + 1


# --- PK3 record expansion (mirror of slave.c img_expand) -----------

def _unpack_values(mask, packed):
    v = 0
    k = 0
    for pin in range(16):
        if (mask >> pin) & 1:
            if (packed >> k) & 1:
                v |= 1 << pin
            k += 1
    return v


def _expand_s(rec, end):
    npairs = rec[1]
    qpack = int.from_bytes(rec[2:6], "little")
    p = 6
    pairs = []
    for _ in range(npairs):
        mask = int.from_bytes(rec[p:p + 2], "little")
        p += 2
        nbytes = (bin(mask).count("1") + 7) // 8
        packed = int.from_bytes(rec[p:p + nbytes], "little")
        p += nbytes
        pairs.append((mask, _unpack_values(mask, packed)))
    rest = bytes(rec[p:end])
    total = 7 + 4 * npairs + len(rest)
    img = bytearray()
    img += bytes((total & 0xFF, total >> 8, npairs))
    img += qpack.to_bytes(4, "little")
    for m, v in pairs:
        img += ((m << 16) | v).to_bytes(4, "little")
    img += rest
    assert len(img) == total
    return bytes(img)


def _expand_p(rec, end, pool):
    npairs = rec[1]
    qpack = int.from_bytes(rec[2:6], "little")
    nbitmap = (npairs + 7) // 8
    bitmap = rec[6:6 + nbitmap]
    p = 6 + nbitmap
    pairs = []
    for i in range(npairs):
        if (bitmap[i >> 3] >> (i & 7)) & 1:
            pairs.append(pool[rec[p]])
            p += 1
        else:
            mask = int.from_bytes(rec[p:p + 2], "little")
            p += 2
            nbytes = (bin(mask).count("1") + 7) // 8
            packed = int.from_bytes(rec[p:p + nbytes], "little")
            p += nbytes
            pairs.append((mask, _unpack_values(mask, packed)))
    rest = bytes(rec[p:end])
    total = 7 + 4 * npairs + len(rest)
    img = bytearray()
    img += bytes((total & 0xFF, total >> 8, npairs))
    img += qpack.to_bytes(4, "little")
    for m, v in pairs:
        img += ((m << 16) | v).to_bytes(4, "little")
    img += rest
    assert len(img) == total
    return bytes(img)


def _parse_pool(blob):
    pool = []
    p = 0
    while p < len(blob):
        mask = int.from_bytes(blob[p:p + 2], "little")
        p += 2
        nbytes = (bin(mask).count("1") + 7) // 8
        packed = int.from_bytes(blob[p:p + nbytes], "little")
        p += nbytes
        pool.append((mask, _unpack_values(mask, packed)))
    return pool


class _Bits:
    def __init__(self, data, byte_off):
        self.data = data
        self.pos = byte_off * 8

    def get(self, n):
        v = 0
        for k in range(n):
            v |= ((self.data[self.pos >> 3] >> (self.pos & 7)) & 1) << k
            self.pos += 1
        return v


def _expand_t(rec):
    setm = int.from_bytes(rec[1:3], "little")
    expm = int.from_bytes(rec[3:5], "little")
    nsteps = int.from_bytes(rec[5:7], "little")
    base, p = _cstr(rec, 7)
    label, p = _cstr(rec, p)

    def walk():
        r = _Bits(rec, p)
        out = []
        for _ in range(nsteps):
            op = r.get(2)
            if op == 0:
                v = _unpack_values(setm, r.get(bin(setm).count("1")))
                out.append((1, (setm, v)))
            elif op == 1:
                v = _unpack_values(expm, r.get(bin(expm).count("1")))
                out.append((2, (expm, v)))
            elif op == 2:
                out.append((3, (expm, 0)))
            else:
                raise AssertionError("bad form-T opcode")
        return out

    steps = walk()
    # dictionary: use count desc, first reference asc (order_pairs)
    counts = {}
    first = {}
    for i, (_, pair) in enumerate(steps):
        counts[pair] = counts.get(pair, 0) + 1
        first.setdefault(pair, i)
    dictionary = sorted(counts, key=lambda pr: (-counts[pr], first[pr]))
    index = {pr: i for i, pr in enumerate(dictionary)}
    stream = bytearray()
    for op, pair in steps:
        idx = index[pair]
        if idx < 31:
            stream.append((op << 5) | idx)
        else:
            stream.append((op << 5) | 31)
            stream.append(idx - 31)
    stream.append(0)
    total = 7 + 4 * len(dictionary) + len(base) + 1 + len(label) + 1 \
        + len(stream)
    img = bytearray()
    img += bytes((total & 0xFF, total >> 8, len(dictionary)))
    img += (0).to_bytes(4, "little")  # form T: no COUNT pins
    for m, v in dictionary:
        img += ((m << 16) | v).to_bytes(4, "little")
    img += base.encode() + b"\0" + label.encode() + b"\0" + stream
    assert len(img) == total
    return bytes(img)


def expand_record(rec, end, pool=()):
    if rec[0] == 0x53:
        return _expand_s(rec, end)
    if rec[0] == 0x50:
        return _expand_p(rec, end, pool)
    if rec[0] == 0x54:
        return _expand_t(rec)
    raise AssertionError(f"bad record tag 0x{rec[0]:02X}")


def _q_tuple(qp):
    q = tuple((qp >> (5 * j)) & 0x1F for j in range(4))
    return None if q == (0, 0, 0, 0) else q


def parse_c_library():
    """Parse the tuple index + dictionaries out of the C sources
    and decode every entry from exactly the bytes its executor
    will see: master-resident entries from S4_DICT/S4_BLOB,
    slave-resident entries from their PK3 record in
    library_slave.h, expanded (as the slave expands it) into
    the CMD_FETCH image and parsed from there — the fetch path
    is modelled by construction."""
    src = open(MAIN_C).read()
    dictionary = [(v >> 16, v & 0xFFFF) for v in
                  _u32s(_array_body(src, "S4_DICT"))]
    blob = _u8s(_array_body(src, "S4_BLOB"))
    strs = _u8s(_array_body(src, "S4_STRS"))
    tup = _u16s(_array_body(src, "S4_TUP"))
    tidx = _u8s(_array_body(src, "S4_TIDX"))
    flags = _u8s(_array_body(src, "S4_FLAGS"))
    moff = _u16s(_array_body(src, "S4_MOFF"))
    qpacks = _u32s(_array_body(src, "S4_QPACK"))
    nres = int(re.search(r"#define S4_NRES (\d+)", src).group(1))
    n = len(tidx)
    assert len(flags) == n and len(moff) == nres and len(qpacks) == nres
    maps_body = _array_body(src, "MAPS")
    spans = [int(m.group(3)) for m in re.finditer(
        r'\{\s*"[^"]+",\s*(\d+),\s*(\d+),\s*(\d+),'
        r'\s*(?:0x[0-9A-Fa-f]+|0)\s*,\s*\w+\s*\}', maps_body)]
    hsrc = open(SLAVE_H).read()
    slave_len = _u8s(_array_body(hsrc, "S4S_LEN"))
    slave_img = _u8s(_array_body(hsrc, "S4S_IMAGE"))
    pool = _parse_pool(_u8s(_array_body(hsrc, "S4S_POOL")))
    assert len(slave_len) == n
    assert sum(slave_len) == len(slave_img)
    slave_off = []
    _acc = 0
    for ln in slave_len:
        slave_off.append(_acc)
        _acc += ln
    entries = []
    str_off = 0
    for i in range(n):
        fl = flags[i]
        kind = EK_TO_KIND[EK_BY_VALUE[fl & 0xF]]
        mp = (fl >> 4) & 7
        tri = ((fl >> 7) & 1) == 1
        in_m = tup[2 * tidx[i]]
        out_m = tup[2 * tidx[i] + 1]
        if i < nres:
            assert slave_len[i] == 0
            base, str_off = _cstr(strs, str_off)
            label, str_off = _cstr(strs, str_off)
            stream = _decode_stream(blob, moff[i], dictionary)
            q = _q_tuple(qpacks[i])
        else:
            off = slave_off[i]
            end = off + slave_len[i]
            img = expand_record(slave_img[off:end], end - off, pool)
            total = img[0] | (img[1] << 8)
            assert total == len(img)
            npairs = img[2]
            q = _q_tuple(int.from_bytes(img[3:7], "little"))
            pairs = []
            p = 7
            for _ in range(npairs):
                v = int.from_bytes(img[p:p + 4], "little")
                pairs.append((v >> 16, v & 0xFFFF))
                p += 4
            base, p = _cstr(img, p)
            label, p = _cstr(img, p)
            stream = _decode_stream(img, p, pairs)
        entries.append((kind, base, spans[mp], in_m, out_m, q, tri,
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
    def __init__(self, modulus=16):
        super().__init__()
        self.mod = modulus
        self.name = "74190" if modulus == 10 else "74191"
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
                self.q = (self.q + 1) % self.mod
            else:
                self.q = (self.q - 1) % self.mod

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
            up_term = self.level[5] == 0 and self.q == self.mod - 1
            dn_term = self.level[5] == 1 and self.q == 0
            return 1 if (up_term or dn_term) else 0
        if pin == 13:  # RCO̅ (approximation; no entry reads it)
            term = (self.level[5] == 0 and self.q == self.mod - 1) or \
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
    def __init__(self, name, pairs, func, in_m, out_m, od=False, span=14):
        super().__init__()
        self.name = name
        self.pairs = pairs
        self.func = func
        self.in_m = in_m
        self.out_m = out_m
        self.od = od
        self.span = span

    def read(self, pin):
        for a, b, y in self.pairs:
            if pin == y:
                v = self.func(self.level[a], self.level[b])
                if self.od:
                    return 0 if v == 0 else "Z"
                return v
        return self.level[pin]

    def classification(self):
        return (self.in_m, self.out_m, self.span)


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


class HexInverterOD(HexInverter):
    """74HC05: hex inverter with open-drain outputs — released
    (Z) when the input is LOW, pulled LOW when it is HIGH."""

    name = "74HC05"

    def read(self, pin):
        for a, y in self.PAIRS.items():
            if pin == y:
                return 0 if self.level[a] else "Z"
        return self.level[pin]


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
            if self.level[13] != 0:          # /OE high (or floating): Hi-Z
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


# Name composition — mirror of s4_compose_name() in main.c, with
# this file's own indeterminate tail ("family signature
# indeterminate"; main.c prints "(family indet.)"). Names are
# GENERATED from the audited facts in library_def.py (LS_EXISTS,
# LS_ONLY, TWIN_X, TWIN_S) plus the family verdict — the same
# generator the firmware runs (PROPOSED-CHANGES sections 2-5,
# on the section-8 vehicle). The loaded-fight reading is never
# classified (the ADC reads the MCU side of the 330 ohm while
# driving), so there is no drive parameter: a CMOS match is
# always class-hedged unless the candidate set names both
# series.
LABELS = {e[1]: e for e in LIB}

try:
    import library_def as _name_ld
    _FACTS = {
        e[1]: {
            "ls": e[1] in _name_ld.LS_EXISTS,
            "cmos": e[1] not in _name_ld.LS_ONLY,
            "tx": _name_ld.TWIN_X.get(e[1]),
            "ts": _name_ld.TWIN_S.get(e[1]),
        }
        for e in _name_ld.ENTRIES
    }
except ImportError:
    _FACTS = {}


def _name_core(entry, fam):
    kind, base = entry[0], entry[1]
    f = _FACTS[base]
    if fam == "LS":
        if not f["ls"]:
            return f"{base} (TTL-TYPE?)"
        if f["ts"]:
            return f"74LS{base}/{f['ts']}"
        return f"74LS{base}"
    if fam == "CMOS":
        if not f["cmos"]:
            return f"{base} (CMOS?)"
        if kind == "CD":
            if f["ts"]:
                return f"CD{base}/{f['ts']}"
            if f["tx"]:
                return f"74HC{base}/CD{base}"
            return f"CD{base}B"
        if f["tx"]:
            return f"74HC{base}/CD{f['tx']}"
        if f["ts"]:
            return f"74HC-class {base}/{f['ts']}"
        return f"74HC-class {base}"
    if kind == "CD":
        if f["ts"]:
            return f"CD{base}/{f['ts']}"
        if f["tx"]:
            return f"74X{base}/CD{base}"
        return f"CD{base}"
    if f["tx"]:
        return f"74X{base}/CD{f['tx']}"
    if f["ts"]:
        return f"74X{base}/{f['ts']}"
    return f"74X{base}"


def compose_name(entry, fam):
    kind, base = entry[0], entry[1]
    label = entry[8]
    if kind == "NAND_TWIN":
        if fam == "LS":
            return "74LS00 / 74LS132 (Schmitt split not available)"
        if fam == "CMOS":
            return "74HC-class 00 / 132 (NAND; Schmitt split not available)"
        return "74X00 / 74X132 (Schmitt split not available)"
    if kind == "INV":
        if fam == "LS":
            return "74LS04 / 74LS14 (Schmitt split not available)"
        if fam == "CMOS":
            return "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)"
        return ("hex inverter, 74X04 / 74X14 / CD40106 / CD4069 / "
                "CD4584 (family signature indeterminate)")
    core = _name_core(entry, fam)
    if fam == "LS":
        return core
    if fam == "CMOS":
        f = _FACTS[base]
        if not f["cmos"]:
            return core
        if kind == "COUNTER" and f["tx"]:
            return core
        if kind == "COUNTER":
            return f"{core} (CMOS; HC not confirmed)"
        return f"{core} ({label})"
    return f"{core} (family signature indeterminate)"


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
            if self.level[1] != 0 or self.level[2] != 0:
                return "Z"   # /OE HIGH — or floating (None)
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
            if self.level[7] != 0:
                return "Z"   # /OE HIGH — or floating (None)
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
            return "Z" if self.level[1] != 0 else self.level[self.I1[sel]]
        if pin == 9:
            return "Z" if self.level[15] != 0 else self.level[self.I2[sel]]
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
                if self.level[15] != 0:
                    return "Z"   # /OE HIGH — or floating (None)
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
                if self.level[5] != 1:
                    return "Z"   # OE LOW — or floating (None)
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
                if self.level[5] != 1:
                    return "Z"   # OE LOW — or floating (None)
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
            if self.level[15] != 1:
                return "Z"   # OE LOW — or floating (None)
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
                if self.level[4] != 0:
                    return "Z"   # STROBE HIGH — or floating (None)
                if self.level[12] == 1:
                    return 0
                return 1 - self.level[d]
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(1, 3, 4, 6, 10, 12, 13, 15), mask(2, 5, 7, 9, 11, 14), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15), 0, 16)


# ------------------------------------------------------------------
# Batch B-74 models (catalogue completion; datasheets as cited
# in library_def.py)


class Decoder137(Model):
    name = "74HC137"
    Y = {0: 15, 1: 14, 2: 13, 3: 12, 4: 11, 5: 10, 6: 9, 7: 7}

    def __init__(self):
        super().__init__()
        self.latched = 0

    def reset_state(self):
        self.latched = 0

    def settle(self, pin, old, new):
        if pin == 4 and old == 0 and new == 1:   # LE rising: store A
            self.latched = (self.level[1] | (self.level[2] << 1)
                            | (self.level[3] << 2))

    def read(self, pin):
        for n, y in self.Y.items():
            if pin == y:
                if not (self.level[5] == 0 and self.level[6] == 1):
                    return 1
                if self.level[4] == 1:
                    sel = self.latched
                else:
                    sel = (self.level[1] | (self.level[2] << 1)
                           | (self.level[3] << 2))
                return 0 if sel == n else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6),
                mask(7, 9, 10, 11, 12, 13, 14, 15), 16)


class Priority147(Model):
    name = "74HC147"
    PIN_OF = {1: 11, 2: 12, 3: 13, 4: 1, 5: 2, 6: 3, 7: 4, 8: 5, 9: 10}
    Y = (9, 7, 6, 14)   # Y0..Y3

    def read(self, pin):
        if pin in self.Y:
            v = 0
            for val, p in self.PIN_OF.items():
                if self.level[p] == 0:
                    v = max(v, val)
            return 1 - ((v >> self.Y.index(pin)) & 1)
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 10, 11, 12, 13), mask(6, 7, 9, 14), 16)


class Priority148(Model):
    name = "74HC148"
    PIN_OF = {0: 10, 1: 11, 2: 12, 3: 13, 4: 1, 5: 2, 6: 3, 7: 4}
    A = (9, 7, 6)       # A0..A2

    def read(self, pin):
        if pin in (6, 7, 9, 14, 15) and self.level[5] == 1:
            return 1                    # /EI high: all outputs HIGH
        act = [v for v, p in self.PIN_OF.items() if self.level[p] == 0]
        if pin in self.A:
            if not act:
                return 1
            return 1 - ((max(act) >> self.A.index(pin)) & 1)
        if pin == 14:                   # /GS
            return 0 if act else 1
        if pin == 15:                   # /EO
            return 1 if act else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 10, 11, 12, 13),
                mask(6, 7, 9, 14, 15), 16)


class Carry182(Model):
    name = "74HC182"
    GP = (3, 1, 14, 5)  # /G0../G3 pins
    PP = (4, 2, 15, 6)  # /P0../P3 pins

    def read(self, pin):
        g = [1 - self.level[p] for p in self.GP]
        p = [1 - self.level[p] for p in self.PP]
        cn = self.level[13]
        cx = g[0] | (p[0] & cn)
        cy = g[1] | (p[1] & g[0]) | (p[1] & p[0] & cn)
        cz = g[2] | (p[2] & g[1]) | (p[2] & p[1] & g[0]) \
            | (p[2] & p[1] & p[0] & cn)
        gout = 1 - (g[3] | (p[3] & g[2]) | (p[3] & p[2] & g[1])
                    | (p[3] & p[2] & p[1] & g[0]))
        pout = 1 - (p[3] & p[2] & p[1] & p[0])
        return {12: cx, 11: cy, 9: cz, 10: gout, 7: pout}.get(
            pin, self.level[pin])

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 13, 14, 15),
                mask(7, 9, 10, 11, 12), 16)


class Decoder238(Model):
    name = "74HC238"
    Y = {0: 15, 1: 14, 2: 13, 3: 12, 4: 11, 5: 10, 6: 9, 7: 7}

    def read(self, pin):
        for n, y in self.Y.items():
            if pin == y:
                en = (self.level[4] == 0 and self.level[5] == 0
                      and self.level[6] == 1)
                sel = (self.level[1] | (self.level[2] << 1)
                       | (self.level[3] << 2))
                return 1 if (en and sel == n) else 0
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6),
                mask(7, 9, 10, 11, 12, 13, 14, 15), 16)


class Latch259(Model):
    name = "74HC259"
    Q = (4, 5, 6, 7, 9, 10, 11, 12)     # Q0..Q7

    def __init__(self):
        super().__init__()
        self.q = [0] * 8

    def reset_state(self):
        self.q = [0] * 8

    def _apply(self):
        addr = (self.level[1] | (self.level[2] << 1)
                | (self.level[3] << 2))
        if self.level[15] == 0 and self.level[14] == 1:
            self.q = [0] * 8                    # reset mode
        elif self.level[15] == 0:
            self.q = [0] * 8                    # demux: others LOW
            self.q[addr] = self.level[13]
        elif self.level[14] == 0:
            self.q[addr] = self.level[13]       # write addressed

    def settle(self, pin, old, new):
        self._apply()

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 13, 14, 15),
                mask(4, 5, 6, 7, 9, 10, 11, 12), 16)


class Latch375(Model):
    name = "74HC375"
    D = (1, 7, 9, 15)
    Q = (3, 5, 11, 13)
    QB = (2, 6, 10, 14)
    G = (4, 4, 12, 12)      # per-bit enable pin

    def __init__(self):
        super().__init__()
        self.q = [0] * 4

    def reset_state(self):
        self.q = [0] * 4

    def settle(self, pin, old, new):
        for i in range(4):
            if self.level[self.G[i]] == 1:
                self.q[i] = self.level[self.D[i]]

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        if pin in self.QB:
            return 1 - self.q[self.QB.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 4, 7, 9, 12, 15),
                mask(2, 3, 5, 6, 10, 11, 13, 14), 16)


class Reg378(Model):
    name = "74HC378"
    D = (3, 4, 6, 11, 13, 14)
    Q = (2, 5, 7, 10, 12, 15)

    def __init__(self):
        super().__init__()
        self.q = [0] * 6

    def reset_state(self):
        self.q = [0] * 6

    def settle(self, pin, old, new):
        if pin == 9 and old == 0 and new == 1 and self.level[1] == 0:
            self.q = [self.level[p] for p in self.D]

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 3, 4, 6, 9, 11, 13, 14),
                mask(2, 5, 7, 10, 12, 15), 16)


class Reg379(Model):
    name = "74HC379"
    D = (4, 5, 12, 13)
    Q = (2, 7, 10, 15)
    QB = (3, 6, 11, 14)

    def __init__(self):
        super().__init__()
        self.q = [0] * 4

    def reset_state(self):
        self.q = [0] * 4

    def settle(self, pin, old, new):
        if pin == 9 and old == 0 and new == 1 and self.level[1] == 0:
            self.q = [self.level[p] for p in self.D]

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        if pin in self.QB:
            return 1 - self.q[self.QB.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 4, 5, 9, 12, 13),
                mask(2, 3, 6, 7, 10, 11, 14, 15), 16)


class MuxReg399(Model):
    name = "74LS399"
    S1 = (3, 6, 11, 14)     # source 1 pins (A..D)
    S2 = (4, 5, 12, 13)     # source 2 pins
    Q = (2, 7, 10, 15)

    def __init__(self):
        super().__init__()
        self.q = [0] * 4

    def reset_state(self):
        self.q = [0] * 4

    def settle(self, pin, old, new):
        if pin == 9 and old == 0 and new == 1:
            src = self.S2 if self.level[1] == 1 else self.S1
            self.q = [self.level[p] for p in src]

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 3, 4, 5, 6, 9, 11, 12, 13, 14),
                mask(2, 7, 10, 15), 16)


class DualJK107(Model):
    name = "74HC107"
    span = 14
    FF = ((1, 4, 12, 13, 3, 2), (8, 11, 9, 10, 5, 6))  # J,K,CP,/R,Q,/Q

    def __init__(self):
        super().__init__()
        self.q = [0, 0]

    def reset_state(self):
        self.q = [0, 0]

    def settle(self, pin, old, new):
        for i, (j, k, cp, r, _q, _qb) in enumerate(self.FF):
            if self.level[r] == 0:
                self.q[i] = 0
            elif pin == cp and old == 1 and new == 0:
                jv, kv = self.level[j], self.level[k]
                if jv and kv:
                    self.q[i] ^= 1
                elif jv:
                    self.q[i] = 1
                elif kv:
                    self.q[i] = 0

    def read(self, pin):
        for i, (_j, _k, _cp, _r, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return 1 - self.q[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 4, 8, 9, 10, 11, 12, 13), mask(2, 3, 5, 6), 14)


class DualJK109(Model):
    name = "74HC109"
    # (/RD, J, /K, CP, /SD, Q, /Q) per flip-flop
    FF = ((1, 2, 3, 4, 5, 6, 7), (15, 14, 13, 12, 11, 10, 9))

    def __init__(self):
        super().__init__()
        self.q = [0, 0]
        self.qb = [1, 1]

    def reset_state(self):
        self.q = [0, 0]
        self.qb = [1, 1]

    def settle(self, pin, old, new):
        for i, (rd, j, kb, cp, sd, _q, _qb) in enumerate(self.FF):
            if self.level[sd] == 0 and self.level[rd] == 0:
                self.q[i], self.qb[i] = 1, 1
            elif self.level[sd] == 0:
                self.q[i], self.qb[i] = 1, 0
            elif self.level[rd] == 0:
                self.q[i], self.qb[i] = 0, 1
            elif pin == cp and old == 0 and new == 1:
                jv, kbv = self.level[j], self.level[kb]
                if jv and kbv:
                    self.q[i] = 1
                elif jv and not kbv:
                    self.q[i] ^= 1
                elif not jv and not kbv:
                    self.q[i] = 0
                self.qb[i] = 1 - self.q[i]

    def read(self, pin):
        for i, (_rd, _j, _kb, _cp, _sd, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return self.qb[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 11, 12, 13, 14, 15),
                mask(6, 7, 9, 10), 16)


class DualJK113(Model):
    name = "74HC113"
    span = 14
    FF = ((1, 2, 3, 4, 5, 6), (13, 12, 11, 10, 9, 8))  # CK,K,J,/PR,Q,/Q

    def __init__(self):
        super().__init__()
        self.q = [0, 0]

    def reset_state(self):
        self.q = [0, 0]

    def settle(self, pin, old, new):
        for i, (ck, k, j, pr, _q, _qb) in enumerate(self.FF):
            if self.level[pr] == 0:
                self.q[i] = 1
            elif pin == ck and old == 1 and new == 0:
                jv, kv = self.level[j], self.level[k]
                if jv and kv:
                    self.q[i] ^= 1
                elif jv:
                    self.q[i] = 1
                elif kv:
                    self.q[i] = 0

    def read(self, pin):
        for i, (_ck, _k, _j, _pr, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return 1 - self.q[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 10, 11, 12, 13), mask(5, 6, 8, 9), 14)


class Divider294(Model):
    name = "74HC294"

    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def n(self):
        return (self.level[14] << 3) | (self.level[15] << 2) \
            | (self.level[1] << 1) | self.level[2]

    def settle(self, pin, old, new):
        if self.level[11] == 0:
            self.count = 0
        elif pin == 4 and old == 0 and new == 1 and self.level[5] == 1:
            n = self.n()
            if n >= 2:
                self.count = (self.count + 1) % (1 << n)

    def read(self, pin):
        if pin == 7:
            n = self.n()
            if n < 2 or self.level[11] == 0:
                return 0
            return (self.count >> (n - 1)) & 1
        if pin == 3:    # TP: open-drain mirror of Q
            return 0 if self.read(7) == 0 else "Z"
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 4, 5, 11, 14, 15), mask(3, 7), 16)


class DualDecade390(Model):
    name = "74HC390"
    H = ((1, 2, 3, 4, 5, 6, 7), (15, 14, 13, 12, 11, 10, 9))

    def __init__(self):
        super().__init__()
        self.qa = [0, 0]
        self.d5 = [0, 0]

    def reset_state(self):
        self.qa = [0, 0]
        self.d5 = [0, 0]

    def settle(self, pin, old, new):
        for i, (cka, clr, _qa, ckb, _qb, _qc, _qd) in enumerate(self.H):
            if self.level[clr] == 1:
                self.qa[i] = 0
                self.d5[i] = 0
            elif pin == cka and old == 1 and new == 0:
                self.qa[i] ^= 1
            elif pin == ckb and old == 1 and new == 0:
                self.d5[i] = (self.d5[i] + 1) % 5

    def read(self, pin):
        for i, (_cka, _clr, qa, _ckb, qb, qc, qd) in enumerate(self.H):
            if pin == qa:
                return self.qa[i]
            if pin == qb:
                return self.d5[i] & 1
            if pin == qc:
                return (self.d5[i] >> 1) & 1
            if pin == qd:
                return (self.d5[i] >> 2) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 4, 12, 14, 15),
                mask(3, 5, 6, 7, 9, 10, 11, 13), 16)


class Counter590(Model):
    name = "74HC590"
    QP = (1, 2, 3, 4, 5, 6, 7, 9)     # QA..QH

    def __init__(self, y_classified_output=False):
        super().__init__()
        self.count = 0
        self.storage = 0
        self.y_out = y_classified_output

    def reset_state(self):
        self.count = 0
        self.storage = 0

    def settle(self, pin, old, new):
        if self.level[10] == 0:
            self.count = 0
        elif pin == 11 and old == 0 and new == 1 \
                and self.level[12] == 0:
            self.count = (self.count + 1) & 0xFF
        elif pin == 13 and old == 0 and new == 1:
            self.storage = self.count

    def read(self, pin):
        if pin in self.QP:
            if self.level[14] != 0:
                return "Z"   # /OE HIGH — or floating (None)
            return (self.storage >> self.QP.index(pin)) & 1
        if pin == 15:   # /RCO
            return 0 if (self.count == 255
                         and self.level[12] == 0) else 1
        return self.level[pin]

    def classification(self):
        if self.y_out:
            return (mask(10, 11, 12, 13, 14),
                    mask(1, 2, 3, 4, 5, 6, 7, 9, 15), 16)
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14),
                mask(15), 16)


class Shift594(Model):
    name = "74HC594"
    QP = (15, 1, 2, 3, 4, 5, 6, 7)     # QA..QH (storage outputs)

    def __init__(self):
        super().__init__()
        self.shift = [0] * 8
        self.storage = [0] * 8

    def reset_state(self):
        self.shift = [0] * 8
        self.storage = [0] * 8

    def settle(self, pin, old, new):
        if self.level[10] == 0:
            self.shift = [0] * 8
        if self.level[13] == 0:
            self.storage = [0] * 8
        if pin == 11 and old == 0 and new == 1 and self.level[10] == 1:
            self.shift = [self.level[14]] + self.shift[:7]
        elif pin == 12 and old == 0 and new == 1 \
                and self.level[13] == 1:
            self.storage = list(self.shift)

    def read(self, pin):
        if pin in self.QP:
            return self.storage[self.QP.index(pin)]
        if pin == 9:
            return self.shift[7]
        return self.level[pin]

    def classification(self):
        return (mask(10, 11, 12, 13, 14),
                mask(1, 2, 3, 4, 5, 6, 7, 9, 15), 16)


class PISO597(Model):
    name = "74HC597"
    DP = (15, 1, 2, 3, 4, 5, 6, 7)      # A..H

    def __init__(self):
        super().__init__()
        self.storage = [0] * 8
        self.shift = [0] * 8

    def reset_state(self):
        self.storage = [0] * 8
        self.shift = [0] * 8

    def settle(self, pin, old, new):
        if pin == 12 and old == 0 and new == 1:
            self.storage = [self.level[p] for p in self.DP]
        if self.level[13] == 0:
            self.shift = list(self.storage)
        elif self.level[10] == 0:
            self.shift = [0] * 8
        elif pin == 11 and old == 0 and new == 1:
            self.shift = [self.level[14]] + self.shift[:7]

    def read(self, pin):
        if pin == 9:
            if self.level[13] == 0:
                return self.storage[7]
            if self.level[10] == 0:
                return 0
            return self.shift[7]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 10, 11, 12, 13, 14, 15),
                mask(9), 16)


class DownCounter(Model):
    """CD40102B (BCD) / CD40103B (binary) presettable down
    counter. Jam pins P0..P7 = 4,5,6,7,10,11,12,13."""

    def __init__(self, bcd):
        super().__init__()
        self.bcd = bcd
        self.name = "CD40102B" if bcd else "CD40103B"
        self.count = 0

    def reset_state(self):
        self.count = 0

    @property
    def maxv(self):
        return 99 if self.bcd else 255

    def jam(self):
        b = [self.level[p] for p in (4, 5, 6, 7, 10, 11, 12, 13)]
        if self.bcd:
            return (b[4] | b[5] << 1 | b[6] << 2 | b[7] << 3) * 10 \
                + (b[0] | b[1] << 1 | b[2] << 2 | b[3] << 3)
        return sum(bit << i for i, bit in enumerate(b))

    def settle(self, pin, old, new):
        if self.level[2] == 0:          # /MR: async set to MAX
            self.count = self.maxv
        elif self.level[9] == 0:        # /PL: async jam load
            self.count = self.jam()
        elif pin == 1 and old == 0 and new == 1:
            if self.level[15] == 0:     # /PE: sync preset
                self.count = self.jam()
            elif self.level[3] == 0:    # /TE: count down
                self.count = (self.count - 1) % (self.maxv + 1)

    def read(self, pin):
        if pin == 14:                   # /TC
            return 0 if self.count == 0 else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 15),
                mask(14), 16)


# ------------------------------------------------------------------
# Batch B-CD models (catalogue completion)


class NorOr4078(Model):
    name = "CD4078B"
    span = 14
    INP = (2, 3, 4, 5, 9, 10, 11, 12)

    def read(self, pin):
        any1 = any(self.level[p] for p in self.INP)
        if pin == 1:                    # NOR output
            return 0 if any1 else 1
        if pin == 13:                   # OR output
            return 1 if any1 else 0
        return self.level[pin]

    def classification(self):
        return (mask(2, 3, 4, 5, 9, 10, 11, 12), mask(1, 13), 14)


class Adder4008(Model):
    name = "CD4008B"
    AP = (7, 5, 3, 1)
    BP = (6, 4, 2, 15)
    SP = (10, 11, 12, 13)

    def read(self, pin):
        a = sum(self.level[p] << i for i, p in enumerate(self.AP))
        b = sum(self.level[p] << i for i, p in enumerate(self.BP))
        t = a + b + self.level[9]
        if pin in self.SP:
            return (t >> self.SP.index(pin)) & 1
        if pin == 14:
            return (t >> 4) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 15),
                mask(10, 11, 12, 13, 14), 16)


class Select4019(Model):
    name = "CD4019B"
    AP = (6, 4, 2, 15)
    BP = (7, 5, 3, 1)
    DP = (10, 11, 12, 13)

    def read(self, pin):
        if pin in self.DP:
            i = self.DP.index(pin)
            return (self.level[self.AP[i]] & self.level[9]) \
                | (self.level[self.BP[i]] & self.level[14])
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 14, 15),
                mask(10, 11, 12, 13), 16)


class Counter4022(Model):
    name = "CD4022B"
    QP = (2, 1, 3, 7, 11, 4, 5, 10)     # Q0..Q7

    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[15] == 1:
            self.count = 0
        elif pin == 14 and old == 0 and new == 1 \
                and self.level[13] == 0:
            self.count = (self.count + 1) % 8

    def read(self, pin):
        if self.level[15] == 1:
            c = 0
        else:
            c = self.count
        if pin in self.QP:
            return 1 if self.QP.index(pin) == c else 0
        if pin == 12:                   # CO
            return 1 if c < 4 else 0
        return self.level[pin]

    def classification(self):
        return (mask(13, 14, 15),
                mask(1, 2, 3, 4, 5, 7, 10, 11, 12), 16)


class Ripple4024(Model):
    name = "CD4024B"
    span = 14
    QP = (12, 11, 9, 6, 5, 3, 13)      # Q1..Q7

    def __init__(self):
        super().__init__()
        self.count = 0

    def reset_state(self):
        self.count = 0

    def settle(self, pin, old, new):
        if self.level[2] == 1:
            self.count = 0
        elif pin == 1 and old == 1 and new == 0:
            self.count += 1

    def read(self, pin):
        c = 0 if self.level[2] == 1 else self.count
        if pin in self.QP:
            return (c >> self.QP.index(pin)) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2), mask(3, 5, 6, 9, 11, 12, 13), 14)


class DualJK4027(Model):
    name = "CD4027B"
    # (S, R, J, K, CLK, Q, /Q) per flip-flop, S/R active HIGH
    FF = ((9, 12, 10, 11, 13, 15, 14), (7, 4, 6, 5, 3, 1, 2))

    def __init__(self):
        super().__init__()
        self.q = [0, 0]
        self.qb = [1, 1]

    def reset_state(self):
        self.q = [0, 0]
        self.qb = [1, 1]

    def settle(self, pin, old, new):
        for i, (s, r, j, k, clk, _q, _qb) in enumerate(self.FF):
            if self.level[s] == 1 and self.level[r] == 1:
                self.q[i], self.qb[i] = 1, 1
            elif self.level[s] == 1:
                self.q[i], self.qb[i] = 1, 0
            elif self.level[r] == 1:
                self.q[i], self.qb[i] = 0, 1
            elif pin == clk and old == 0 and new == 1:
                jv, kv = self.level[j], self.level[k]
                if jv and kv:
                    self.q[i] ^= 1
                elif jv:
                    self.q[i] = 1
                elif kv:
                    self.q[i] = 0
                self.qb[i] = 1 - self.q[i]

    def read(self, pin):
        for i, (_s, _r, _j, _k, _c, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return self.qb[i]
        return self.level[pin]

    def classification(self):
        return (mask(3, 4, 5, 6, 7, 9, 10, 11, 12, 13),
                mask(1, 2, 14, 15), 16)


class Gate4048(Model):
    name = "CD4048B"
    A = (14, 13, 12, 11)
    E = (6, 5, 4, 3)

    def read(self, pin):
        if pin == 1:
            if self.level[2] == 0:      # Kd LOW: Hi-Z
                return "Z"
            lv = self.level

            def x(p):
                return (1 - lv[p]) ^ lv[10]
            g1 = (0 if all(x(p) for p in self.A) else 1) ^ (1 - lv[7])
            g2 = (0 if all(x(p) for p in self.E) else 1) ^ (1 - lv[7])
            inner = 0 if (g1 and g2 and not lv[15]) else 1
            return inner ^ (1 - lv[9])
        return self.level[pin]

    def classification(self):
        return (mask(2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15),
                mask(1), 16)


class Latch4099(Model):
    name = "CD4099B"
    Q = (9, 10, 11, 12, 13, 14, 15, 1)  # Q0..Q7

    def __init__(self):
        super().__init__()
        self.q = [0] * 8

    def reset_state(self):
        self.q = [0] * 8

    def _apply(self):
        addr = (self.level[5] | (self.level[6] << 1)
                | (self.level[7] << 2))
        rst, wd, data = self.level[2], self.level[4], self.level[3]
        if rst == 1 and wd == 1:
            self.q = [0] * 8
        elif rst == 1:
            self.q = [0] * 8
            self.q[addr] = data
        elif wd == 0:
            self.q[addr] = data

    def settle(self, pin, old, new):
        self._apply()

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(2, 3, 4, 5, 6, 7),
                mask(1, 9, 10, 11, 12, 13, 14, 15), 16)


class Selector4512(Model):
    name = "CD4512B"
    X = (1, 2, 3, 4, 5, 6, 7, 9)

    def read(self, pin):
        if pin == 14:
            if self.level[15] == 1:     # DIS
                return "Z"
            if self.level[10] == 1:     # INH
                return 0
            addr = (self.level[11] | (self.level[12] << 1)
                    | (self.level[13] << 2))
            return self.level[self.X[addr]]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 15),
                mask(14), 16)


class Down4522(Model):
    """CD4522B (BCD) / CD4526B (binary) presettable down
    counter. PP holds the preset pins in bit order (P0 first)."""
    QP = (7, 9, 15, 1)                  # Q0..Q3
    PP = (5, 11, 14, 2)                 # P0..P3

    def __init__(self, bcd):
        super().__init__()
        self.bcd = bcd
        self.name = "CD4522B" if bcd else "CD4526B"
        self.count = 0

    def reset_state(self):
        self.count = 0

    @property
    def mod(self):
        return 10 if self.bcd else 16

    def settle(self, pin, old, new):
        if self.level[10] == 1:         # RES
            self.count = 0
        elif self.level[3] == 1:        # PE: level preset
            self.count = sum(self.level[p] << i
                             for i, p in enumerate(self.PP)) % self.mod
        elif pin == 6 and old == 0 and new == 1 \
                and self.level[4] == 0:
            self.count = (self.count - 1) % self.mod

    def read(self, pin):
        if pin in self.QP:
            return (self.count >> self.QP.index(pin)) & 1
        if pin == 12:                   # "0" output
            return 1 if (self.count == 0
                         and self.level[13] == 1) else 0
        return self.level[pin]

    def classification(self):
        return (mask(2, 3, 4, 5, 6, 10, 11, 13, 14),
                mask(1, 7, 9, 12, 15), 16)


class Priority4532(Model):
    name = "CD4532B"
    DP = (10, 11, 12, 13, 1, 2, 3, 4)   # D0..D7
    QP = (9, 7, 6)                      # Q0..Q2

    def read(self, pin):
        if pin in (6, 7, 9, 14, 15):
            if self.level[5] == 0:      # EI LOW: all outputs 0
                return 0
            act = [i for i, p in enumerate(self.DP)
                   if self.level[p] == 1]
            if pin in self.QP:
                return (max(act) >> self.QP.index(pin)) & 1 if act else 0
            if pin == 14:               # GS
                return 1 if act else 0
            if pin == 15:               # EO
                return 0 if act else 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 10, 11, 12, 13),
                mask(6, 7, 9, 14, 15), 16)


class Adder4560(Model):
    name = "CD4560B"
    AP = (15, 1, 3, 5)
    BP = (14, 2, 4, 6)
    SP = (13, 12, 11, 10)

    def read(self, pin):
        a = sum(self.level[p] << i for i, p in enumerate(self.AP))
        b = sum(self.level[p] << i for i, p in enumerate(self.BP))
        t = a + b + self.level[7]
        co = 1 if t > 9 else 0
        if co:
            t -= 10
        if pin in self.SP:
            return (t >> self.SP.index(pin)) & 1
        if pin == 9:
            return co
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 7, 14, 15),
                mask(9, 10, 11, 12, 13), 16)


class Mux40257(Model):
    name = "CD40257B"
    AP = (2, 5, 11, 14)
    BP = (3, 6, 10, 13)
    DP = (4, 7, 9, 12)

    def read(self, pin):
        if pin in self.DP:
            if self.level[15] == 1:     # OD: outputs released
                return "Z"
            i = self.DP.index(pin)
            src = self.BP if self.level[1] == 1 else self.AP
            return self.level[src[i]]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 10, 11, 13, 14, 15),
                mask(4, 7, 9, 12), 16)


# ------------------------------------------------------------------
# Batch C models (irregular power maps)


class DualJK73(Model):
    name = "74HC73"
    span = 14
    # (CP, /R, K, J, Q, /Q) per flip-flop
    FF = ((1, 2, 3, 14, 12, 13), (5, 6, 10, 7, 9, 8))

    def __init__(self):
        super().__init__()
        self.q = [0, 0]

    def reset_state(self):
        self.q = [0, 0]

    def settle(self, pin, old, new):
        for i, (cp, r, k, j, _q, _qb) in enumerate(self.FF):
            if self.level[r] == 0:
                self.q[i] = 0
            elif pin == cp and old == 1 and new == 0:
                jv, kv = self.level[j], self.level[k]
                if jv and kv:
                    self.q[i] ^= 1
                elif jv:
                    self.q[i] = 1
                elif kv:
                    self.q[i] = 0

    def read(self, pin):
        for i, (_cp, _r, _k, _j, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return 1 - self.q[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 7, 10, 14), mask(8, 9, 12, 13), 14)


class Latch77(Model):
    name = "74HC77"
    span = 14
    D = (1, 2, 5, 6)
    Q = (14, 13, 9, 8)
    G = (12, 12, 3, 3)

    def __init__(self):
        super().__init__()
        self.q = [0] * 4

    def reset_state(self):
        self.q = [0] * 4

    def settle(self, pin, old, new):
        for i in range(4):
            if self.level[self.G[i]] == 1:
                self.q[i] = self.level[self.D[i]]

    def read(self, pin):
        if pin in self.Q:
            return self.q[self.Q.index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 12), mask(8, 9, 13, 14), 14)


class DualJK78(Model):
    name = "74HC78"
    span = 14
    # (/PR, J, K, Q, /Q) per flip-flop; CK = 1, /CLR = 5 common
    FF = ((2, 3, 14, 13, 12), (6, 10, 7, 8, 9))

    def __init__(self):
        super().__init__()
        self.q = [0, 0]
        self.qb = [1, 1]

    def reset_state(self):
        self.q = [0, 0]
        self.qb = [1, 1]

    def settle(self, pin, old, new):
        for i, (pr, j, k, _q, _qb) in enumerate(self.FF):
            if self.level[5] == 0 and self.level[pr] == 0:
                self.q[i], self.qb[i] = 1, 1
            elif self.level[5] == 0:
                self.q[i], self.qb[i] = 0, 1
            elif self.level[pr] == 0:
                self.q[i], self.qb[i] = 1, 0
            elif pin == 1 and old == 1 and new == 0:
                jv, kv = self.level[j], self.level[k]
                if jv and kv:
                    self.q[i] ^= 1
                elif jv:
                    self.q[i] = 1
                elif kv:
                    self.q[i] = 0
                self.qb[i] = 1 - self.q[i]

    def read(self, pin):
        for i, (_pr, _j, _k, q, qb) in enumerate(self.FF):
            if pin == q:
                return self.q[i]
            if pin == qb:
                return self.qb[i]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 5, 6, 7, 10, 14), mask(8, 9, 12, 13), 14)


class Counter90(Model):
    name = "74HC90"
    span = 14

    def __init__(self):
        super().__init__()
        self.qa = 0
        self.d5 = 0

    def reset_state(self):
        self.qa = 0
        self.d5 = 0

    def settle(self, pin, old, new):
        if self.level[2] == 1 and self.level[3] == 1:
            self.qa = 0
            self.d5 = 0
        elif self.level[6] == 1 and self.level[7] == 1:
            self.qa = 1
            self.d5 = 4
        elif pin == 14 and old == 1 and new == 0:
            self.qa ^= 1
        elif pin == 1 and old == 1 and new == 0:
            self.d5 = (self.d5 + 1) % 5

    def read(self, pin):
        if pin == 12:
            return self.qa
        if pin == 9:
            return self.d5 & 1
        if pin == 8:
            return (self.d5 >> 1) & 1
        if pin == 11:
            return (self.d5 >> 2) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 6, 7, 14), mask(8, 9, 11, 12), 14)


class Counter92(Model):
    name = "74LS92"
    span = 14

    def __init__(self):
        super().__init__()
        self.qa = 0
        self.d6 = 0

    def reset_state(self):
        self.qa = 0
        self.d6 = 0

    def settle(self, pin, old, new):
        if self.level[6] == 1 and self.level[7] == 1:
            self.qa = 0
            self.d6 = 0
        elif pin == 14 and old == 1 and new == 0:
            self.qa ^= 1
        elif pin == 1 and old == 1 and new == 0:
            self.d6 = (self.d6 + 1) % 6

    def read(self, pin):
        if pin == 12:
            return self.qa
        if pin == 11:
            return self.d6 & 1
        if pin == 9:
            return (self.d6 >> 1) & 1
        if pin == 8:
            return (self.d6 >> 2) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 6, 7, 14), mask(8, 9, 11, 12), 14)


class Counter93(Model):
    name = "74HC93"
    span = 14

    def __init__(self):
        super().__init__()
        self.qa = 0
        self.d8 = 0

    def reset_state(self):
        self.qa = 0
        self.d8 = 0

    def settle(self, pin, old, new):
        if self.level[2] == 1 and self.level[3] == 1:
            self.qa = 0
            self.d8 = 0
        elif pin == 14 and old == 1 and new == 0:
            self.qa ^= 1
        elif pin == 1 and old == 1 and new == 0:
            self.d8 = (self.d8 + 1) % 8

    def read(self, pin):
        if pin == 12:
            return self.qa
        if pin == 9:
            return self.d8 & 1
        if pin == 8:
            return (self.d8 >> 1) & 1
        if pin == 11:
            return (self.d8 >> 2) & 1
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 14), mask(8, 9, 11, 12), 14)


class Shift95(Model):
    name = "74HC95"
    span = 14

    def __init__(self):
        super().__init__()
        self.q = [0] * 4          # QA..QD

    def reset_state(self):
        self.q = [0] * 4

    def settle(self, pin, old, new):
        if pin == 8 and old == 1 and new == 0 and self.level[6] == 1:
            self.q = [self.level[p] for p in (2, 3, 4, 5)]
        elif pin == 9 and old == 1 and new == 0 \
                and self.level[6] == 0:
            self.q = [self.level[1]] + self.q[:3]

    def read(self, pin):
        if pin in (13, 12, 11, 10):
            return self.q[(13, 12, 11, 10).index(pin)]
        return self.level[pin]

    def classification(self):
        return (mask(1, 2, 3, 4, 5, 6, 8, 9),
                mask(10, 11, 12, 13), 14)


class Buffer4049(Model):
    """CD4049B / 74HC4049 (inv) and CD4050B / 74HC4050."""
    INP = (3, 5, 7, 9, 11, 14)
    OUT = (2, 4, 6, 10, 12, 15)

    def __init__(self, inv):
        super().__init__()
        self.inv = inv
        self.name = "CD4049B" if inv else "CD4050B"

    def read(self, pin):
        if pin in self.OUT:
            v = self.level[self.INP[self.OUT.index(pin)]]
            return 1 - v if self.inv else v
        return self.level[pin]

    def classification(self):
        return (mask(3, 5, 7, 9, 11, 14),
                mask(2, 4, 6, 10, 12, 15), 16)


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
    # Batch B-74 (catalogue completion, combinational + latches)
    (QuadGate("74HC03", QG_PAIRS, NAND, QG_IN, QG_OUT, od=True), "03"),
    (HexInverterOD(), "05"),
    (QuadGate("74HC09", QG_PAIRS, AND, QG_IN, QG_OUT, od=True), "09"),
    (QuadGate("74HC33", N02_PAIRS, NOR, N02_IN, N02_OUT, od=True), "33"),
    (QuadGate("74HC266", [(1, 2, 3), (5, 6, 4), (8, 9, 10), (12, 13, 11)],
              lambda a, b: 1 - (a ^ b), mask(1, 2, 5, 6, 8, 9, 12, 13),
              mask(3, 4, 10, 11), od=True), "266"),
    (CombGate([((1, 2, 3, 12, 13), 5), ((4, 8, 9, 10, 11), 6)],
              lambda b: 0 if any(b) else 1), "260"),
    (Decoder137(), "137"),
    (Priority147(), "147"),
    (Priority148(), "148"),
    (Carry182(), "182"),
    (Decoder238(), "238"),
    (Latch259(), "259"),
    (Latch375(), "375"),
    (Reg378(), "378"),
    (Reg379(), "379"),
    (MuxReg399(), "399"),
    # Batch B-74 (catalogue completion, sequential)
    (DualJK107(), "107"),
    (DualJK109(), "109"),
    (DualJK113(), "113"),
    (Counter191(10), "190"),
    (Divider294(), "294"),
    (DualDecade390(), "390"),
    (Counter590(), "590"),
    (Counter590(y_classified_output=True), "590"),
    (Shift594(), "594"),
    (PISO597(), "597"),
    (DownCounter(True), "40102"),
    (DownCounter(False), "40103"),
    # Batch B-CD (catalogue completion)
    (CombGate(CDG, lambda b: 0 if any(b) else 1), "4001"),
    (CombGate([((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
              lambda b: 0 if any(b) else 1), "4002"),
    (CombGate([((2, 3, 4, 5), 1), ((9, 10, 11, 12), 13)],
              lambda b: 1 if any(b) else 0), "4072"),
    (CombGate([((1, 2, 8), 9), ((3, 4, 5), 6), ((11, 12, 13), 10)],
              lambda b: 1 if all(b) else 0), "4073"),
    (NorOr4078(), "4078"),
    (Adder4008(), "4008"),
    (Select4019(), "4019"),
    (Counter4022(), "4022"),
    (Ripple4024(), "4024"),
    (DualJK4027(), "4027"),
    (Gate4048(), "4048"),
    (Latch4099(), "4099"),
    (Selector4512(), "4512"),
    (Down4522(True), "4522"),
    (Down4522(False), "4526"),
    (Priority4532(), "4532"),
    (Adder4560(), "4560"),
    (Mux40257(), "257"),  # CD40257B: folded twin
    # Batch C (irregular power maps)
    (DualJK73(), "73"),
    (Latch77(), "77"),
    (DualJK78(), "78"),
    (Counter90(), "90"),
    (Counter92(), "92"),
    (Counter93(), "93"),
    (Shift95(), "95"),
    (Buffer4049(True), "4049"),
    (Buffer4049(False), "4050"),
    # CD40107B: dual 2-input NAND, open-drain outputs, DIP-8
    # (TI SCHS098: 1A=1, 1B=2, 1Y=3, VSS=4, 2Y=5, 2B=6, 2A=7,
    # VDD=8) — the library's only span-8 entry.
    (QuadGate("CD40107B", [(1, 2, 3), (7, 6, 5)], NAND,
              mask(1, 2, 6, 7), mask(3, 5), od=True, span=8), "40107"),
]

EXPECTED_NAMES_CMOS = {
    "193": "74HC193/CD40193",
    "192": "74HC192/CD40192",
    "191": "74HC-class 191 (CMOS; HC not confirmed)",
    "00": "74HC-class 00 / 132 (NAND; Schmitt split not available)",
    "08": "74HC-class 08 (4X AND gates)",
    "32": "74HC-class 32 (4X OR gates)",
    "86": "74HC-class 86 (4X XOR gates)",
    "02": "74HC-class 02 (4X NOR gates)",
    "04": "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)",
    "125": "74HC-class 125 (tri-state buffer, OE low)",
    "126": "74HC-class 126 (tri-state buffer, OE high)",
    "138": "74HC-class 138 (3-to-8 dec, act-L)",
    "157": "74HC-class 157 (4X 2-to-1 mux)",
    "160": "74HC160/CD40160 (BCD counter)",
    "161": "74HC161/CD40161 (binary counter)",
    "165": "74HC-class 165 (PISO shift register)",
    "175": "74HC175/CD40175 (4X D flip-flop)",
    "595": "74HC-class 595 (SIPO shift register)",
    "74": "74HC-class 74 (2X D flip-flop)",
    "112": "74HC-class 112 (2X JK flip-flop)",
    "4060": "74HC4060/CD4060 (14-stage counter + osc)",
    "4511": "74HC4511/CD4511 (BCD-7seg decoder)",
    "4543": "74HC4543/CD4543 (BCD-7seg LCD decoder)",
    "10": "74HC-class 10 (3X 3-in NAND gates)",
    "27": "74HC-class 27 (3X 3-in NOR gates)",
    "4075": "74HC4075/CD4075 (3X 3-in OR gates)",
    "20": "74HC-class 20 (2X 4-in NAND gates)",
    "21": "74HC-class 21 (2X 4-in AND gates)",
    "30": "74HC-class 30 (8-in NAND gate)",
    "42": "74HC-class 42 (BCD-decimal, act-L)",
    "85": "74HC85/CD4063 (4-bit comparator)",
    "139": "74HC139/CD4556 (2X 2-to-4 decoder)",
    "155": "74HC-class 155 (2X 2-to-4 demux)",
    "156": "74HC-class 156 (2X demux, open-drain)",
    "158": "74HC-class 158 (4X 2-to-1 mux, inv)",
    "279": "74HC-class 279 (4X SR latch)",
    "280": "74HC-class 280 (9-bit parity gen)",
    "162": "74HC162/CD40162 (BCD counter, sync clear)",
    "163": "74HC163/CD40163 (binary counter, sync clear)",
    "164": "74HC-class 164 (8-bit SIPO shift reg)",
    "166": "74HC-class 166 (8-bit PISO shift reg)",
    "174": "74HC174/CD40174 (6X D flip-flop)",
    "173": "74HC173/CD4076 (4X D register tri)",
    "194": "74HC194/CD40194 (4-bit universal shift)",
    "195": "74HC-class 195 (4-bit shift reg, J/K)",
    "251": "74HC-class 251 (8-to-1 mux, tri)",
    "253": "74HC-class 253 (2X 4-to-1 mux, tri)",
    "257": "74HC257/CD40257 (4X mux tri)",
    "258": "74HC-class 258 (4X mux tri, inv)",
    "47": "74HC-class 47 (BCD-7seg dec, act-L)",
    "48": "74HC-class 48 (BCD-7seg dec, act-H)",
    "365": "74HC-class 365 (6X buffer, tri)",
    "366": "74HC-class 366 (6X buffer inv, tri)",
    "367": "74HC-class 367 (6X buffer tri 4+2)",
    "368": "74HC-class 368 (6X inv buf tri 4+2)",
    "393": "74HC-class 393 (2X 4-bit counter)",
    "4011": "CD4011/4093 (4X NAND gates)",
    "4012": "CD4012B (2X 4-in NAND gates)",
    "4023": "CD4023B (3X 3-in NAND gates)",
    "4025": "CD4025B (3X 3-in NOR gates)",
    "4030": "CD4030/4070 (4X XOR gates)",
    "4071": "CD4071B (4X OR gates)",
    "4077": "CD4077B (4X XNOR gates)",
    "4081": "CD4081B (4X AND gates)",
    "4082": "CD4082B (2X 4-in AND gates)",
    "4085": "CD4085B (2X AOI + inhibit)",
    "4086": "CD4086B (4-wide AOI, expand)",
    "4041": "CD4041B (4X true/comp buffer)",
    "4013": "CD4013B (2X D flip-flop)",
    "4028": "74HC4028/CD4028 (BCD-decimal, act-H)",
    "4555": "CD4555B (2X 1-of-4 decoder)",
    "4015": "74HC4015/CD4015 (2X 4-bit shift reg)",
    "4017": "74HC4017/CD4017 (decade counter)",
    "4020": "74HC4020/CD4020 (14-stage counter)",
    "4040": "74HC4040/CD4040 (12-stage counter)",
    "4021": "CD4021B (8-bit PISO shift reg)",
    "4014": "CD4014B (8-bit PISO, sync load)",
    "4026": "CD4026B (counter + 7seg dec)",
    "4033": "CD4033B (counter 7seg + RBI)",
    "4029": "CD4029B (preset up/down counter)",
    "4510": "74HC4510/CD4510 (preset BCD up/down)",
    "4516": "74HC4516/CD4516 (preset binary up/down)",
    "4518": "74HC4518/CD4518 (2X BCD counter)",
    "4520": "74HC4520/CD4520 (2X binary counter)",
    "4042": "CD4042B (4X D latch)",
    "4043": "CD4043B (4X SR latch tri act-H)",
    "4044": "CD4044B (4X SR latch tri act-L)",
    "4094": "74HC4094/CD4094 (shift + latch, tri)",
    "4502": "CD4502B (6X inverter, strobed)",
    "03": "74HC-class 03/38 (4X NAND, open-drain)",
    "05": "74HC-class 05 (6X inverter, open-drain)",
    "09": "74HC-class 09 (4X AND gates, open-drain)",
    "33": "74HC-class 33 (4X NOR gates, open-drain)",
    "266": "74HC-class 266 (4X XNOR gates, open-drain)",
    "260": "260 (CMOS?)",
    "137": "74HC-class 137 (3-to-8 dec + latch)",
    "147": "74HC-class 147 (priority encoder)",
    "148": "74HC-class 148 (priority encoder EI)",
    "182": "74HC182/CD40182 (look-ahead carry)",
    "238": "74HC-class 238 (3-to-8 dec, act-H)",
    "259": "74HC-class 259 (8-bit addressable latch)",
    "375": "74HC-class 375 (4X D latch, dual out)",
    "378": "74HC-class 378 (6X D FF, enable)",
    "379": "74HC-class 379 (4X D FF, dual out)",
    "399": "399 (CMOS?)",
    "107": "74HC-class 107 (2X JK flip-flop)",
    "109": "74HC-class 109 (2X J-/K flip-flop)",
    "113": "74HC-class 113 (2X JK, preset)",
    "190": "74HC-class 190 (CMOS; HC not confirmed)",
    "294": "74HC-class 294 (prog divider)",
    "390": "74HC-class 390 (2X decade counter)",
    "590": "74HC-class 590 (8-bit counter + reg)",
    "594": "74HC-class 594 (SIPO shift + storage)",
    "597": "74HC-class 597 (PISO shift + storage)",
    "40102": "74HC40102/CD40102 (down counter, BCD)",
    "40103": "74HC40103/CD40103 (down counter, bin)",
    "4001": "CD4001B (4X NOR gates)",
    "4002": "74HC4002/CD4002 (2X 4-in NOR gates)",
    "4072": "74HC4072/CD4072 (2X 4-in OR gates)",
    "4073": "CD4073B (3X 3-in AND gates)",
    "4078": "74HC4078/CD4078 (8-in NOR/OR gate)",
    "4008": "CD4008B (4-bit full adder)",
    "4019": "CD4019B (4X AND-OR select)",
    "4022": "74HC4022/CD4022 (octal counter)",
    "4024": "74HC4024/CD4024 (7-stage ripple ctr)",
    "4027": "CD4027B (2X JK flip-flop)",
    "4048": "CD4048B (multifunction gate)",
    "4099": "CD4099B (8-bit latch /4724)",
    "4512": "CD4512B (8-ch data selector)",
    "4522": "CD4522B (down counter, BCD)",
    "4526": "CD4526B (down counter, bin)",
    "4532": "CD4532B (priority encoder)",
    "4560": "CD4560B (BCD adder)",
    "73": "74HC-class 73 (2X JK flip-flop)",
    "77": "74HC-class 77 (4X D latch)",
    "78": "74HC-class 78 (2X JK, preset)",
    "90": "74HC-class 90 (decade counter)",
    "92": "92 (CMOS?)",
    "93": "74HC-class 93 (binary counter)",
    "95": "74HC-class 95 (4-bit shift register)",
    "4049": "74HC4049/CD4049 (6X inverter buffer)",
    "4050": "74HC4050/CD4050 (6X buffer)",
    "40107": "CD40107B (2X NAND gates, open-drain)",
}
EXPECTED_MODULUS = {"193": 16, "192": 10, "191": 16, "190": 10}


# ------------------------------------------------------------------
# Honest Stage-3 classification (the 74HC125 bench hole, 2027-01-01)
#
# The matrix above classifies each model by its classification()
# shortcut, which hands back the declared pin functions — for the
# tri-state parts it simply ASSUMES whether the outputs were seen
# as outputs (the y_classified_output variants). The bench showed
# what the real procedure does instead: fight_probe_mv touches
# only the probed contact and returns it to Hi-Z, so during every
# probe every other pin FLOATS — including a tri-state part's
# enable pins. A floating enable never enabled the bench 125: its
# outputs stayed Hi-Z, followed the pulls, and classified INPUT
# (or NC where the census saw no diode structure — the pattern
# gate rejects both for a declared output it cannot see).
#
# honest_classify() runs the firmware's actual procedure against
# a model at pin level: pass 1 with every non-probed pin floating,
# then — the fix — two group re-probes with the INPUT-classified
# pins driven LOW as a group, then HIGH as a group; a pin that
# fights in either pass is an output. Floating ENABLE pins are
# modelled as level None, which every gated model's read() treats
# as DISABLED (the == / != tests in those models were adjusted so
# None lands on the disabled side; for concrete 0/1 levels they
# are unchanged). Floating DATA pins take a substitution level:
# a push-pull output drives regardless of its inputs' exact
# values, so the verdict must not depend on the substitution —
# every check below runs both substitutions and requires
# agreement.

def _contact_to_pin(m, contact):
    """Seat-aware contact -> DUT pin (the C contact_to_pin_m,
    mirrored from sim_detection.py). MAPS stores power in
    CONTACT numbers; the models speak DUT pins."""
    _name, _v, _g, span, seat = m
    if seat == "T7":
        return contact + 7 if contact <= 7 else contact - 9
    if seat == "T8":
        return contact + 6 if contact <= 8 else contact - 8
    if span == 16:
        return contact
    if span == 14:
        return contact if contact <= 7 else contact - 2
    return contact if contact <= 4 else contact - 8  # span 8


def _power_by_base():
    src = open(MAIN_C).read()
    maps = []
    for m in re.finditer(
            r'\{\s*"([^"]+)",\s*(\d+),\s*(\d+),\s*(\d+),'
            r'\s*(?:0x[0-9A-Fa-f]+|0)\s*,\s*(\w+)\s*\}',
            _array_body(src, "MAPS")):
        seat = ("T7" if m.group(5).endswith("T7")
                else "T8" if m.group(5).endswith("T8") else "STD")
        maps.append((m.group(1), int(m.group(2)), int(m.group(3)),
                     int(m.group(4)), seat))
    flags = _u8s(_array_body(src, "S4_FLAGS"))
    out = {}
    for e, fl in zip(LIB, flags):
        mp = maps[(fl >> 4) & 7]
        out[e[1]] = (_contact_to_pin(mp, mp[1]),
                     _contact_to_pin(mp, mp[2]))
    return out


POWER_BY_BASE = _power_by_base()


def float_off_pins(model):
    """Pins whose floating state must read as 'output disabled':
    the enable / OE / strobe pins of the tri-state models."""
    if isinstance(model, TriBuffer):
        return {oe for oe, _a, _y in TriBuffer.CHANS}
    if isinstance(model, HexBuf):
        return {1, 15}
    if isinstance(model, Buf4502):
        return {4, 12}
    if isinstance(model, SIPO595):
        return {13}
    if isinstance(model, Reg173):
        return {1, 2}
    if isinstance(model, Mux251):
        return {7}
    if isinstance(model, Mux253):
        return {1, 15}
    if isinstance(model, MuxTri257):
        return {15}
    if isinstance(model, (Latch4043, Latch4044)):
        return {5}
    if isinstance(model, Shift4094):
        return {15}
    if isinstance(model, Counter590):
        return {14}
    return set()


def _fresh(model):
    fresh = model.__class__.__new__(model.__class__)
    fresh.__dict__.update(model.__dict__)
    fresh.level = {p: 0 for p in range(1, 17)}
    if hasattr(fresh, "reset_state"):
        fresh.reset_state()
    if isinstance(fresh, (Counter192or193, Counter191)):
        fresh.q = 13
    return fresh


def honest_classify(model, expected, group_passes, subst):
    """The firmware's Stage-3 procedure, pin for pin. Returns
    (in_mask, out_mask) over DUT pins. group_passes=False is the
    pre-fix firmware (pass 1 only); True adds the enable-aware
    group re-probes."""
    din, dout, span = model.classification()
    if expected is not None:
        vcc, gnd = POWER_BY_BASE[expected]
    else:
        vcc, gnd = {16: (16, 8), 14: (14, 7), 8: (8, 4)}[span]
    off = float_off_pins(model)
    # The probe set is the bonded pins — the model's declared
    # inputs and outputs. On the bench the Stage-0 census plays
    # this role: a bonded pin populates, an NC pin does not and
    # classifies NC, landing in neither mask exactly as here.
    pins = [p for p in range(1, span + 1)
            if p != vcc and p != gnd and (din | dout) >> (p - 1) & 1]

    def setup(driven):
        for p in range(1, span + 1):
            if p in driven:
                model.level[p] = driven[p]
            elif p in off:
                model.level[p] = None
            else:
                model.level[p] = subst

    def fights(pin):
        saved = model.level[pin]
        model.level[pin] = 0          # pull-down probe
        r0 = model.read(pin)
        model.level[pin] = 1          # pull-up probe
        r1 = model.read(pin)
        model.level[pin] = saved      # Hi-Z again (fight_probe_mv
        return r0 == 1 or r1 == 0     # restores the pin likewise)

    cls = {}
    setup({})
    for p in pins:
        cls[p] = "OUT" if fights(p) else "IN"
    if group_passes:
        for lvl in (0, 1):
            for target in [p for p in pins if cls[p] == "IN"]:
                setup({p: lvl for p in pins if cls[p] == "IN"})
                if fights(target):
                    cls[target] = "OUT"
    return (mask(*[p for p in pins if cls[p] == "IN"]),
            mask(*[p for p in pins if cls[p] == "OUT"]))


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

    # Honest classification: run the REAL Stage-3 procedure (see
    # honest_classify) instead of the classification() shortcut.
    # (1) Pass 1 alone must reproduce the floating-enable
    # fingerprint the y_classified_output=False variants assume —
    # for the 125 that is the bench report exactly: every
    # non-power pin an input, no outputs.
    # (2) With the group re-probes, every model must classify as
    # its declared pin functions (the y_out=True variant where
    # one exists) under both data substitutions, and must be
    # identified as exactly its own entry by the engine running
    # on the honest masks — the same verdict the idealised
    # matrix reaches, now earned at pin level.
    declared = {}
    for model, expected in MODELS:
        if expected is not None and getattr(model, "y_out", None):
            declared[expected] = model.classification()
    for model, expected in MODELS:
        tag = f"honest: {model.name}"
        p1 = honest_classify(_fresh(model), expected, False, 0)
        if getattr(model, "y_out", None) is False:
            want1 = model.classification()
            check(p1 == (want1[0], want1[1]),
                  f"{tag}: pass 1 alone reproduces the floating-"
                  f"enable fingerprint",
                  f"got in={p1[0]:#x} out={p1[1]:#x}, want "
                  f"in={want1[0]:#x} out={want1[1]:#x}")
        h0 = honest_classify(_fresh(model), expected, True, 0)
        h1 = honest_classify(_fresh(model), expected, True, 1)
        check(h0 == h1, f"{tag}: group-pass verdict is "
              f"substitution-independent",
              f"subst0 in={h0[0]:#x} out={h0[1]:#x}, subst1 "
              f"in={h1[0]:#x} out={h1[1]:#x}")
        want_masks = declared.get(expected, model.classification())
        if expected in ("156", "266", "47"):
            # Scoped exception — open-drain/collector parts
            # whose outputs pull only under MIXED per-pin
            # levels, which no single group level can present:
            # the 156 (one select word per pass reaches one
            # channel), the 266 (XNOR releases on the equal
            # inputs a group pass forces), the 47 (group LOW
            # blanks via /BI; group HIGH selects digit 15,
            # which is blank). Their unreached outputs stay
            # INPUT-classified, which their tri-flagged entries
            # admit, and their vectors verify each output
            # individually. Identification below is the
            # assertion that carries these parts.
            pass
        else:
            check(h0 == (want_masks[0], want_masks[1]),
                  f"{tag}: group passes recover the declared "
                  f"pin functions",
                  f"got in={h0[0]:#x} out={h0[1]:#x}, want "
                  f"in={want_masks[0]:#x} out={want_masks[1]:#x}")
        passed = []
        for entry in LIB:
            fresh = _fresh(model)
            e2 = Engine(fresh, h0[0], h0[1])
            if not e2.pattern_match(entry):
                continue
            if e2.run_entry(entry):
                passed.append(entry[1])
        want = [expected] if expected else []
        check(passed == want,
              f"{tag}: identified as {expected or 'nothing'} "
              f"from the honest classification",
              f"passed entries: {passed}")

    # Name-composition spot checks beyond the CMOS case.
    check(compose_name(LABELS["193"], "LS") == "74LS193",
          "naming: LS counter composes as 74LS193")
    check(compose_name(LABELS["193"], "CMOS") == "74HC193/CD40193",
          "naming: CMOS counter with CD twin composes as the pair")
    check(compose_name(LABELS["4017"], "CMOS") ==
          "74HC4017/CD4017 (decade counter)",
          "naming: CMOS CD4017 composes as the 74HC/CD pair")
    check(compose_name(LABELS["4017"], "LS") == "4017 (TTL-TYPE?)",
          "naming: TTL-type verdict on a CD-only part is a conflict")
    check(compose_name(LABELS["92"], "CMOS") == "92 (CMOS?)",
          "naming: CMOS verdict on the LS-only 92 is a conflict")
    check(compose_name(LABELS["32"], "INDET") ==
          "74X32 (family signature indeterminate)",
          "naming: indeterminate 32 composes in the 74X scheme")
    check(compose_name(LABELS["4001"], "INDET") ==
          "CD4001 (family signature indeterminate)",
          "naming: indeterminate CD4001 drops the B, keeps CD")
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

    # ---- CD4046B possible-match guard (mirrors main.c) ----
    # The firmware offers "Possible: CD4046B" on the
    # classification the hardware actually produces for a
    # real 4046 (owner's bench part, 2027-01-01): pins
    # 1/2/4 classify OUTPUT, pins 3/5/9/10/14 INPUT, and
    # pin 13 — a tri-state output sitting Hi-Z while its
    # inputs sit equal — classifies INPUT in the fight
    # probe but is flagged output-like by the release test
    # (rel_out_mask). The predicate accepts pin 13 as a
    # fight-verified OUTPUT or as an INPUT carrying that
    # flag; a plain INPUT there rejects. The R/C timing
    # pins 6/7/11/12 and the Zener pin 15 are don't-care.
    # The offer is sound only while no library entry's
    # declared masks satisfy the same signature — guard
    # that here as the library grows (an entry declaring
    # pin 13 as an input is tested with the flag set, the
    # weakest case), and verify the predicate mirror.
    SIG_OUT = (1, 2, 4)
    SIG_IN = (3, 5, 9, 10, 14)

    def sig4046(in_m, out_m, rel_out_m):
        if not (all(out_m >> (p - 1) & 1 for p in SIG_OUT)
                and all(in_m >> (p - 1) & 1 for p in SIG_IN)):
            return False
        return bool(out_m >> 12 & 1) or (bool(in_m >> 12 & 1)
                                         and bool(rel_out_m >> 12 & 1))

    for e in LIB:
        if e[2] == 16:
            rel = (1 << 12) if (e[3] >> 12) & 1 else 0
            check(not sig4046(e[3], e[4], rel),
                  f"4046 signature collides with entry {e[1]}")
    fp_in = sum(1 << (p - 1) for p in SIG_IN) | (1 << 12)
    fp_out = sum(1 << (p - 1) for p in SIG_OUT)
    fp_rel = 1 << 12
    check(sig4046(fp_in, fp_out, fp_rel),
          "4046 predicate accepts the hardware fingerprint "
          "(pin 13 INPUT + release flag)")
    check(sig4046(fp_in & ~(1 << 12), fp_out | (1 << 12), 0),
          "4046 predicate accepts pin 13 as a fight-verified OUTPUT")
    check(not sig4046(fp_in, fp_out, 0),
          "4046 predicate rejects pin 13 as a plain INPUT "
          "(no release flag)")
    check(not sig4046(fp_in & ~(1 << 12), fp_out, fp_rel),
          "4046 predicate rejects pin 13 absent (NC)")
    for p in SIG_OUT:
        check(not sig4046(fp_in, fp_out & ~(1 << (p - 1)), fp_rel),
              f"4046 predicate rejects missing output pin {p}")
    for p in SIG_IN:
        check(not sig4046(fp_in & ~(1 << (p - 1)), fp_out, fp_rel),
              f"4046 predicate rejects missing input pin {p}")
    # Tonight's bench classification (2027-01-02): the R/C and
    # Zener pins classified as real I/O — inputs {11,15} extra,
    # outputs {6,7,12} extra, pin 13 a fight-verified OUTPUT.
    # Its full masks match no library entry exactly, so the
    # old `eligible` gate in stage4_identify — which required
    # some entry to pattern-match the FULL masks, don't-care
    # pins included — vetoed the offer before the signature
    # was ever tested ("Stage 4: no candidates."). The gate
    # is removed; the signature alone decides. Guard both
    # halves of that here.
    t_in = sum(1 << (p - 1) for p in (3, 5, 9, 10, 11, 14, 15))
    t_out = sum(1 << (p - 1) for p in (1, 2, 4, 6, 7, 12, 13))
    check(sig4046(t_in, t_out, 0),
          "4046 predicate accepts tonight's classification "
          "(don't-care pins classified, pin 13 OUTPUT)")
    check(all(e[3] != t_in or e[4] != t_out for e in LIB
              if e[2] == 16),
          "tonight's masks match no entry exactly "
          "(the removed eligible gate would have vetoed it)")
    check(not sig4046(t_in & ~(1 << 13), t_out, 0),
          "4046 predicate rejects tonight's classification "
          "without input pin 14")
    check(not sig4046(t_in, t_out & ~(1 << 1), 0),
          "4046 predicate rejects tonight's classification "
          "without output pin 2")

    total = "ALL PASS" if failures == 0 else f"{failures} FAILURES"
    print(f"\nsim_stage4: {total}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
