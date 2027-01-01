#!/usr/bin/env python3
"""
sim_stage4.py — host-side mirror of the POC master's Stage 4
(firmware/poc/master/main.c): the pattern matcher, the step engine
(SET / PULSE_N / EXPECT / EXPECT_Z / COUNT) and the name composer,
run against faithful pin-level models of the parts.

The step tables below are transliterations of the C tables (same
masks, same values, same order). The MODELS are written from the
datasheets independently of the tables, so a table error that
breaks the true part, or admits a wrong one, fails here:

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
  - Gates: 74HC00/08/32/86 (7400 layout), 74HC132 (its OWN
    layout: gate 2 on pins 4/5 -> 6), 74HC02 (mirrored NOR
    layout), a hex inverter (74HC04/14/CD40106 layout), and the
    tri-state buffers 74HC125 (OE̅ active LOW) / 74HC126 (OE
    active HIGH) with real Z states.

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

QG_IN = mask(1, 2, 5, 6, 9, 10, 12, 13)
QG_OUT = mask(3, 4, 8, 11)
QG_R1 = mask(6, 9, 12, 13)
QG_R2 = mask(2, 5, 9, 10)
QG_R3 = mask(1, 5, 6, 13)
QG_R4 = mask(1, 2, 10, 12)


def quad(exp1, exp2, exp3, exp4):
    return [
        SET(QG_IN, QG_R1), EXP(QG_OUT, exp1),
        SET(QG_IN, QG_R2), EXP(QG_OUT, exp2),
        SET(QG_IN, QG_R3), EXP(QG_OUT, exp3),
        SET(QG_IN, QG_R4), EXP(QG_OUT, exp4),
    ]


STEPS_NAND00 = quad(mask(3, 4, 8), mask(3, 4, 11), mask(3, 8, 11), mask(4, 8, 11))
STEPS_AND08 = quad(mask(11), mask(8), mask(4), mask(3))
STEPS_OR32 = quad(mask(4, 8, 11), mask(3, 4, 8), mask(3, 4, 11), mask(3, 8, 11))
STEPS_XOR86 = quad(mask(4, 8), mask(3, 4), mask(3, 11), mask(8, 11))

N132_IN = mask(1, 2, 4, 5, 9, 10, 12, 13)
N132_OUT = mask(3, 6, 8, 11)
STEPS_NAND132 = [
    SET(N132_IN, mask(5, 9, 12, 13)),  EXP(N132_OUT, mask(3, 6, 8)),
    SET(N132_IN, mask(2, 4, 9, 10)),   EXP(N132_OUT, mask(3, 6, 11)),
    SET(N132_IN, mask(1, 4, 5, 13)),   EXP(N132_OUT, mask(3, 8, 11)),
    SET(N132_IN, mask(1, 2, 10, 12)),  EXP(N132_OUT, mask(6, 8, 11)),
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

# (kind, base, map span, in_mask, out_mask, q pins, tristate, steps)
LIB = [
    ("COUNTER", "193", 16, CTR_IN, CTR_OUT, (3, 2, 6, 7), False, STEPS_193),
    ("COUNTER", "192", 16, CTR_IN, CTR_OUT, (3, 2, 6, 7), False, STEPS_192),
    ("COUNTER", "191", 16, CTR_IN, CTR_OUT, (3, 2, 6, 7), False, STEPS_191),
    ("NAND00",  "00",  14, QG_IN,   QG_OUT,   None, False, STEPS_NAND00),
    ("AND08",   "08",  14, QG_IN,   QG_OUT,   None, False, STEPS_AND08),
    ("OR32",    "32",  14, QG_IN,   QG_OUT,   None, False, STEPS_OR32),
    ("XOR86",   "86",  14, QG_IN,   QG_OUT,   None, False, STEPS_XOR86),
    ("NAND132", "132", 14, N132_IN, N132_OUT, None, False, STEPS_NAND132),
    ("NOR02",   "02",  14, N02_IN,  N02_OUT,  None, False, STEPS_NOR02),
    ("INV",     "04",  14, INV_IN,  INV_OUT,  None, False, STEPS_INV),
    ("BUF125",  "125", 14, BUF_IN,  BUF_OUT,  None, True,  STEPS_BUF125),
    ("BUF126",  "126", 14, BUF_IN,  BUF_OUT,  None, True,  STEPS_BUF126),
]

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
        _, _, span, in_m, out_m, _, tristate, _ = entry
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
        _, _, _, in_m, _, qpins, _, steps = entry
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
    label = {
        "00": "quad 2-input NAND (7400 layout)",
        "08": "quad 2-input AND (7400 layout)",
        "32": "quad 2-input OR (7400 layout)",
        "86": "quad 2-input XOR (7400 layout)",
        "132": "quad 2-input NAND Schmitt (132 layout)",
        "02": "quad 2-input NOR (02 layout)",
        "125": "quad tri-state buffer, OE active LOW",
        "126": "quad tri-state buffer, OE active HIGH",
    }.get(base, base)
    if kind == "COUNTER":
        if fam == "LS":
            return f"74LS{base}"
        if fam == "CMOS":
            return f"74HC-class {base} (CMOS family; drive signature does not confirm HC — CD4000 has no such part)"
        return f"74-series {base} (family signature indeterminate)"
    if kind == "INV":
        if fam == "LS":
            return "74LS04 / 74LS14 (Schmitt split not available)"
        if fam == "CMOS":
            return "hex inverter, CMOS (74HC04 / 74HC14 / CD40106)"
        return "hex inverter (family signature indeterminate)"
    if fam == "LS":
        return f"74LS{base}"
    if fam == "CMOS":
        return f"74HC-class {label} (drive signature indeterminate)"
    return f"{label} (family signature indeterminate)"


# ------------------------------------------------------------------
# Test matrix

NAND = lambda a, b: 1 - (a & b)
AND = lambda a, b: a & b
OR = lambda a, b: a | b
XOR = lambda a, b: a ^ b
NOR = lambda a, b: 1 - (a | b)

QG_PAIRS = [(1, 2, 3), (5, 6, 4), (9, 10, 8), (12, 13, 11)]
N132_PAIRS = [(1, 2, 3), (4, 5, 6), (9, 10, 8), (12, 13, 11)]
N02_PAIRS = [(2, 3, 1), (5, 6, 4), (8, 9, 10), (11, 12, 13)]

MODELS = [
    (Counter192or193(16), "193"),
    (Counter192or193(10), "192"),
    (Counter191(), "191"),
    (NonCounter(), None),
    (QuadGate("74HC00", QG_PAIRS, NAND, QG_IN, QG_OUT), "00"),
    (QuadGate("74HC08", QG_PAIRS, AND, QG_IN, QG_OUT), "08"),
    (QuadGate("74HC32", QG_PAIRS, OR, QG_IN, QG_OUT), "32"),
    (QuadGate("74HC86", QG_PAIRS, XOR, QG_IN, QG_OUT), "86"),
    (QuadGate("74HC132", N132_PAIRS, NAND, N132_IN, N132_OUT), "132"),
    (QuadGate("74HC02", N02_PAIRS, NOR, N02_IN, N02_OUT), "02"),
    (HexInverter(), "04"),
    (TriBuffer("74HC125", oe_active_high=False), "125"),
    (TriBuffer("74HC126", oe_active_high=True), "126"),
    # Tri-state outputs that happened to classify as OUTPUT at
    # Stage 3 (enables floated active): the rule must still match.
    (TriBuffer("74HC125 (Y=OUTPUT)", oe_active_high=False, y_classified_output=True), "125"),
    (TriBuffer("74HC126 (Y=OUTPUT)", oe_active_high=True, y_classified_output=True), "126"),
]

EXPECTED_NAMES_CMOS = {
    "193": "74HC-class 193 (CMOS family; drive signature does not confirm HC — CD4000 has no such part)",
    "192": "74HC-class 192 (CMOS family; drive signature does not confirm HC — CD4000 has no such part)",
    "191": "74HC-class 191 (CMOS family; drive signature does not confirm HC — CD4000 has no such part)",
    "00": "74HC-class quad 2-input NAND (7400 layout) (drive signature indeterminate)",
    "08": "74HC-class quad 2-input AND (7400 layout) (drive signature indeterminate)",
    "32": "74HC-class quad 2-input OR (7400 layout) (drive signature indeterminate)",
    "86": "74HC-class quad 2-input XOR (7400 layout) (drive signature indeterminate)",
    "132": "74HC-class quad 2-input NAND Schmitt (132 layout) (drive signature indeterminate)",
    "02": "74HC-class quad 2-input NOR (02 layout) (drive signature indeterminate)",
    "04": "hex inverter, CMOS (74HC04 / 74HC14 / CD40106)",
    "125": "74HC-class quad tri-state buffer, OE active LOW (drive signature indeterminate)",
    "126": "74HC-class quad tri-state buffer, OE active HIGH (drive signature indeterminate)",
}
EXPECTED_MODULUS = {"193": 16, "192": 10, "191": 16}


def main():
    failures = 0

    def check(ok, label, detail=""):
        nonlocal failures
        failures += 0 if ok else 1
        print(f"[{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail and not ok else ""))

    for model, expected in MODELS:
        cls_in, cls_out, _ = model.classification()
        passed = []
        modulus_seen = {}
        for entry in LIB:
            fresh = model.__class__.__new__(model.__class__)
            # rebuild a pristine model of the same kind for each entry
            fresh.__dict__.update(model.__dict__)
            fresh.level = {p: 0 for p in range(1, 17)}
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
    check(compose_name(LABELS["04"], "CMOS") == "hex inverter, CMOS (74HC04 / 74HC14 / CD40106)",
          "naming: CMOS inverter composes as the full union")
    check(compose_name(LABELS["04"], "LS") ==
          "74LS04 / 74LS14 (Schmitt split not available)",
          "naming: LS inverter keeps the twin caveat")

    total = "ALL PASS" if failures == 0 else f"{failures} FAILURES"
    print(f"\nsim_stage4: {total}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
