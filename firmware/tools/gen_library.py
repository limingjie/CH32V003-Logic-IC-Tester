#!/usr/bin/env python3
"""gen_library.py — pack tools/library_def.py into C tables.

Run from firmware:  python3 tools/gen_library.py

Step encoding "PK1" (unchanged since Phase 1):

  Every SET / EXPECT step references a (mask, values) payload pair.
  All pairs an entry needs live in a dictionary (uint32 array,
  (mask << 16) | values); a step stream is a byte sequence:

    0x00                          END of stream
    tag T, (T >> 5) == 1          SET,    dict index in low 5 bits
    tag T, (T >> 5) == 2          EXPECT, dict index in low 5 bits
    tag T, (T >> 5) == 3          EXPECT_Z, dict index (values ignored)
    index 31 is an escape: the real index is 31 + the next byte
    0x80 | (pin - 1)              PULSE_N, next byte = pulse count
    0xA0 | (dir << 4) | (pin - 1) COUNT, next bytes = exp_mod, max

  EXPECT_Z dictionary keys use values = 0. Identical whole streams
  share one blob offset. PK1 is the format the MASTER executes;
  nothing below changes it.

Residency (Phase 2b): the 16 K master cannot hold the whole
library, so whole entries may live in the SLAVE's flash. The
master keeps only a packed index with no pointers:

  S4_TUP  — the unique (in_mask, out_mask) pairs, uint16 x 2 each.
  S4_TIDX — uint8 per entry: index into S4_TUP.
  S4_FLAGS— uint8 per entry: kind (bits 0-3) | map (bits 4-6) |
            tristate (bit 7). The map field is 3 bits: the map
            table outgrew 2 bits when the CD4049/CD4050 map
            (VCC on contact 1) joined it.
  Entries are emitted RESIDENTS FIRST (authoring order inside
  each group): an entry is master-resident iff its index is
  < S4_NRES, so no per-entry slave bit is stored. S4_MOFF and
  S4_QPACK are indexed directly by the entry index for the
  resident rows (stream offset into S4_BLOB, packed COUNT Q
  pins); resident base/label strings live in S4_STRS in index
  order. Master-resident entries' step pairs join the shared
  S4_DICT. Residency policy: MASTER_KEEP entries (and any entry
  too big to fetch) are always resident; logic gates then join
  in GATE_PRIORITY order while the master data growth over that
  forced baseline stays within MASTER_DATA_GROWTH_BUDGET bytes.

Slave store "PK3" (the catalogue completion): the audit's first
closure idea — one global dictionary across all slave images —
was measured and rejected: the 89-entry library has 681 distinct
pairs in 1,363 local slots (half the pairs are used by exactly
one entry), so a global dictionary costs more than it saves, and
its indices overflow the PK1 escape (286) besides. PK3 instead
keeps per-entry data but packs it, in one of two record forms
(gen picks the smaller per entry):

  Form S (stream): [0x53][npairs u8][qpack u32]
    [packed pairs][base NUL][label NUL][PK1 stream]
    A packed pair is the mask (u16) followed by the values
    packed into ceil(popcount(mask)/8) bytes — a pair's values
    only ever set bits inside its mask (bit k of the packed
    integer is the value of the mask's k-th set bit), so the
    values field costs ~1 byte instead of 2.
  Form T (truth-table): [0x54][set_mask u16][exp_mask u16]
    [nsteps u16][base NUL][label NUL][bitstream]
    For fixed-mask combinational entries (every step is
    SET/EXP/EXPZ, all SETs on one mask, all EXPs on one mask):
    per step, 2 bits of opcode (0=SET, 1=EXP, 2=EXPZ) plus the
    step's values packed onto its mask's set bits (EXPZ carries
    no values). The exhaustive gate vectors collapse to their
    truth tables.
  Form P (pool): [0x50][npairs u8][qpack u32][bitmap]
    [items][base NUL][label NUL][PK1 stream]
    Like form S, but the pairs most shared across slave
    entries live once in a global pool (S4S_POOL, itself a
    run of packed pairs): the bitmap marks which of the
    entry's pairs (in dictionary order) are pool references
    (one index byte each in the item sequence) and which are
    literals (packed pairs as in form S). Note the layer
    distinction from the rejected idea above: a global
    dictionary for the PK1 STREAMS does not pay, but a pool
    for the PAIR TABLES does — measured on the 116-entry
    library, the top pairs net ~1 KB (a pair used by k
    entries costs its bytes once instead of k times, at
    1 byte per reference). Gen admits a pair to the pool
    only when its measured net saving is positive.

  S4S_LEN[i] is entry i's record length in bytes (0 when the
  entry is master-resident); records lie in index order, so a
  record's start is the sum of the lengths before it. The slave EXPANDS a record on first
  fetch into the image the master has always consumed —
  [total u16][npairs u8][qpack u32][pairs u32 x n][base NUL]
  [label NUL][PK1 stream] — in its RAM, and serves chunks from
  there. The master fetches the image ONCE over CMD_FETCH and
  executes it locally (step timing never crosses the bus), so
  the expansion is invisible to it. (The qpack field in the
  image header is new: the COUNT Q pins travel with the entry
  now, not in the master index.) An entry whose expanded image
  would exceed FETCH_IMG_MAX bytes or FETCH_MAX_PAIRS pairs is
  forced master-resident.

tools/sim_stage4.py parses everything emitted here, performs
the same expansion the slave C code performs, and decodes every
entry from exactly the bytes its executor will see.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from library_def import ENTRIES  # noqa: E402
from library_def import (LS_EXISTS, LS_ONLY, TWIN_X, TWIN_S,  # noqa: E402
                         SCHMITT_SPLIT, COUNTER_CLOCKS)

# Residency policy (fit pass, 2027-01-01): NOTHING is master-
# resident. The gate-residency squeeze (MASTER_KEEP + the pass-2
# gate budget below) saved the master ~470 B of proxy while the
# console (DEBUG) build still fit; the 6-gate session grew the
# console build to 17,940 B of 16,384 on the owner's GCC build,
# and the console build is the bench instrument — a build that
# cannot flash cannot test anything. CMD_FETCH is bench-proven
# (the 11-run session), so every entry is fetched from the
# slave like the other 138 always were. Cost on the slave,
# measured at the change: records 10,581 -> 10,739 B (+158;
# the form-P pool absorbs most of the five entries' pairs).
# To re-squeeze, restore MASTER_KEEP / the budget and
# regenerate — and re-check the console build's FLASH line.
MASTER_KEEP = set()  # fit pass: no forced residents (see above)
# Logic gates, in the order they earn master residency (pass 2):
# the quad/hex basics first, then the rest of the gate class —
# AND/OR/NAND/NOR/XOR/XNOR/AOI/inverter/buffer parts. Decoders,
# muxes, latches and everything sequential stay slave-resident.
GATE_PRIORITY = [
    "04", "08", "86", "02",
    "10", "27", "4075", "20", "21", "30",
    "4011", "4012", "4023", "4025", "4030", "4071", "4077",
    "4081", "4082", "4085", "4086", "4041", "4502",
    "125", "126", "365", "366", "367", "368",
]
# Master data growth budget for pass 2, in bytes of (dictionary +
# streams + strings + moff) over the forced-resident baseline.
# Zero since the 2027-01-01 fit pass (see MASTER_KEEP above):
# no gate earns residency while the console build is the tight
# one. The calibration history is kept for the day this is
# revisited: object growth tracks data growth 1:1 (measured
# +93 B data -> +92 B object; +129 B data -> +128 B object).
MASTER_DATA_GROWTH_BUDGET = 0
FETCH_IMG_MAX = 320                # master RAM fetch buffer (main.c)
FETCH_MAX_PAIRS = 56               # master RAM pair table (main.c)

KIND_C = {
    "COUNTER": "EK_COUNTER", "NAND_TWIN": "EK_NAND_TWIN",
    "AND08": "EK_AND08", "OR32": "EK_OR32", "XOR86": "EK_XOR86",
    "NOR02": "EK_NOR02", "INV": "EK_INV", "BUF125": "EK_BUF125",
    "BUF126": "EK_BUF126", "PART": "EK_PART", "CD": "EK_CD",
}
EK_ORDER = ["EK_COUNTER", "EK_NAND_TWIN", "EK_AND08", "EK_OR32",
            "EK_XOR86", "EK_NOR02", "EK_INV", "EK_BUF125",
            "EK_BUF126", "EK_PART", "EK_CD"]

OP_TAG = {"SET": 1, "EXP": 2, "EXPZ": 3}

REC_S = 0x53  # 'S'
REC_T = 0x54  # 'T'
REC_P = 0x50  # 'P'
POOL_MAX = 255  # pool references are one byte

# The form-P shared pair pool: a list of (mask, values) in
# pool-index order, computed in main() from the slave-bound
# entries. expand_record() consults it for form-P records.
POOL = []


def entry_pairs(steps):
    """(mask, values) pairs an entry references, EXPZ keyed at v=0."""
    pairs = []
    for st in steps:
        if st[0] in ("SET", "EXP"):
            pairs.append((st[1], st[2]))
        elif st[0] == "EXPZ":
            pairs.append((st[1], 0))
    return pairs


def order_pairs(steps):
    """Dictionary order: use count desc, ties by first reference."""
    counts = {}
    first = {}
    for i, p in enumerate(entry_pairs(steps)):
        counts[p] = counts.get(p, 0) + 1
        first.setdefault(p, i)
    return sorted(counts, key=lambda p: (-counts[p], first[p]))


def encode_stream(steps, dictionary):
    """Encode steps against dictionary (list of (mask, values))."""
    index = {p: i for i, p in enumerate(dictionary)}
    out = bytearray()
    for st in steps:
        op = st[0]
        if op in OP_TAG:
            key = (st[1], st[2]) if op != "EXPZ" else (st[1], 0)
            idx = index[key]
            if idx < 31:
                out.append((OP_TAG[op] << 5) | idx)
            else:
                out.append((OP_TAG[op] << 5) | 31)
                out.append(idx - 31)
        elif op == "PULSE":
            out.append(0x80 | (st[1] - 1))
            out.append(st[2])
        elif op == "CNT":
            out.append(0xA0 | (st[2] << 4) | (st[1] - 1))
            out.append(st[3])
            out.append(st[4])
        else:
            raise AssertionError(op)
    out.append(0)
    return bytes(out)


def qpack_of(q):
    qp = 0
    if q:
        for j, pin in enumerate(q):
            qp |= pin << (5 * j)
    return qp


def reference_image(base, label, q, steps):
    """The expanded image the master consumes, built directly
    from the authoring steps (the slave's expansion must
    reproduce exactly these bytes)."""
    pairs = order_pairs(steps)
    stream = encode_stream(steps, pairs)
    total = 3 + 4 + 4 * len(pairs) + len(base) + 1 + len(label) + 1 \
        + len(stream)
    img = bytearray()
    img += bytes((total & 0xFF, total >> 8, len(pairs)))
    img += qpack_of(q).to_bytes(4, "little")
    for m, v in pairs:
        img += ((m << 16) | v).to_bytes(4, "little")
    img += base.encode() + b"\0" + label.encode() + b"\0" + stream
    assert len(img) == total
    return bytes(img)


def pack_values(mask, values):
    """Values onto the mask's set bits, ascending: bit k of the
    result is the value of the mask's k-th set bit."""
    out = 0
    k = 0
    for pin in range(16):
        if (mask >> pin) & 1:
            if (values >> pin) & 1:
                out |= 1 << k
            k += 1
    return out


def unpack_values(mask, packed):
    v = 0
    k = 0
    for pin in range(16):
        if (mask >> pin) & 1:
            if (packed >> k) & 1:
                v |= 1 << pin
            k += 1
    return v


def packed_pair(mask, values):
    """Form S pair encoding: mask u16 LE, then the packed values
    in ceil(popcount(mask)/8) bytes LE."""
    nbytes = (bin(mask).count("1") + 7) // 8
    return mask.to_bytes(2, "little") \
        + pack_values(mask, values).to_bytes(nbytes, "little")


def pair_nbytes(mask):
    """Bytes one literal packed pair costs (mask + values)."""
    return 2 + (bin(mask).count("1") + 7) // 8


class BitWriter:
    """LSB-first bit packer (the slave reads with the mirror)."""

    def __init__(self):
        self.bytes = bytearray()
        self.acc = 0
        self.nbits = 0

    def put(self, val, n):
        self.acc |= (val & ((1 << n) - 1)) << self.nbits
        self.nbits += n
        while self.nbits >= 8:
            self.bytes.append(self.acc & 0xFF)
            self.acc >>= 8
            self.nbits -= 8

    def finish(self):
        if self.nbits:
            self.bytes.append(self.acc & 0xFF)
            self.acc = 0
            self.nbits = 0
        return bytes(self.bytes)


def fixed_masks(steps):
    """(set_mask, exp_mask) if the entry is form-T eligible —
    every step SET/EXP/EXPZ, all SETs on one mask, all EXP/EXPZ
    on one mask — else None."""
    sms = {st[1] for st in steps if st[0] == "SET"}
    ems = {st[1] for st in steps if st[0] in ("EXP", "EXPZ")}
    ops = {st[0] for st in steps}
    if ops <= {"SET", "EXP", "EXPZ"} and len(sms) == 1 and len(ems) == 1:
        return (sms.pop(), ems.pop())
    return None


def record_form_s(base, label, q, steps):
    pairs = order_pairs(steps)
    stream = encode_stream(steps, pairs)
    rec = bytearray()
    rec.append(REC_S)
    rec.append(len(pairs))
    rec += qpack_of(q).to_bytes(4, "little")
    for m, v in pairs:
        rec += packed_pair(m, v)
    rec += base.encode() + b"\0" + label.encode() + b"\0" + stream
    return bytes(rec)


def record_form_p(base, label, q, steps, pool_index):
    """Form P: like form S, but pairs present in the global pool
    are stored as one index byte; a bitmap (bit i = pair i, in
    dictionary order) says which items are pool references."""
    pairs = order_pairs(steps)
    stream = encode_stream(steps, pairs)
    nbitmap = (len(pairs) + 7) // 8
    bitmap = bytearray(nbitmap)
    items = bytearray()
    for i, pr in enumerate(pairs):
        if pr in pool_index:
            bitmap[i >> 3] |= 1 << (i & 7)
            items.append(pool_index[pr])
        else:
            items += packed_pair(*pr)
    rec = bytearray()
    rec.append(REC_P)
    rec.append(len(pairs))
    rec += qpack_of(q).to_bytes(4, "little")
    rec += bitmap
    rec += items
    rec += base.encode() + b"\0" + label.encode() + b"\0" + stream
    return bytes(rec)


def record_form_t(base, label, steps, set_mask, exp_mask):
    w = BitWriter()
    for st in steps:
        if st[0] == "SET":
            w.put(0, 2)
            w.put(pack_values(set_mask, st[2]),
                  bin(set_mask).count("1"))
        elif st[0] == "EXP":
            w.put(1, 2)
            w.put(pack_values(exp_mask, st[2]),
                  bin(exp_mask).count("1"))
        else:  # EXPZ carries no values
            w.put(2, 2)
    bits = w.finish()
    rec = bytearray()
    rec.append(REC_T)
    rec += set_mask.to_bytes(2, "little")
    rec += exp_mask.to_bytes(2, "little")
    rec += len(steps).to_bytes(2, "little")
    rec += base.encode() + b"\0" + label.encode() + b"\0" + bits
    return bytes(rec)


def expand_record(rec, end):
    """Mirror of the slave's expansion (slave.c img_expand):
    record bytes -> the image the master consumes. Used here to
    prove every record round-trips to its reference image."""
    tag = rec[0]
    if tag == REC_S:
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
            pairs.append((mask, unpack_values(mask, packed)))
        base, p = _rec_cstr(rec, p)
        label, p = _rec_cstr(rec, p)
        stream = bytes(rec[p:end])
        total = 3 + 4 + 4 * npairs + len(base) + 1 + len(label) + 1 \
            + len(stream)
        img = bytearray()
        img += bytes((total & 0xFF, total >> 8, npairs))
        img += qpack.to_bytes(4, "little")
        for m, v in pairs:
            img += ((m << 16) | v).to_bytes(4, "little")
        img += base + b"\0" + label + b"\0" + stream
        return bytes(img)
    if tag == REC_P:
        npairs = rec[1]
        qpack = int.from_bytes(rec[2:6], "little")
        nbitmap = (npairs + 7) // 8
        bitmap = rec[6:6 + nbitmap]
        p = 6 + nbitmap
        pairs = []
        for i in range(npairs):
            if (bitmap[i >> 3] >> (i & 7)) & 1:
                pairs.append(POOL[rec[p]])
                p += 1
            else:
                mask = int.from_bytes(rec[p:p + 2], "little")
                p += 2
                nbytes = (bin(mask).count("1") + 7) // 8
                packed = int.from_bytes(rec[p:p + nbytes], "little")
                p += nbytes
                pairs.append((mask, unpack_values(mask, packed)))
        base, p = _rec_cstr(rec, p)
        label, p = _rec_cstr(rec, p)
        stream = bytes(rec[p:end])
        total = 3 + 4 + 4 * npairs + len(base) + 1 + len(label) + 1 \
            + len(stream)
        img = bytearray()
        img += bytes((total & 0xFF, total >> 8, npairs))
        img += qpack.to_bytes(4, "little")
        for m, v in pairs:
            img += ((m << 16) | v).to_bytes(4, "little")
        img += base + b"\0" + label + b"\0" + stream
        return bytes(img)
    if tag == REC_T:
        set_mask = int.from_bytes(rec[1:3], "little")
        exp_mask = int.from_bytes(rec[3:5], "little")
        nsteps = int.from_bytes(rec[5:7], "little")
        base, p = _rec_cstr(rec, 7)
        label, p = _rec_cstr(rec, p)
        steps = _decode_form_t(rec, p, set_mask, exp_mask, nsteps)
        return reference_image(base.decode(), label.decode(), None,
                               steps)
    raise AssertionError(f"bad record tag 0x{tag:02X}")


def _rec_cstr(rec, p):
    end = rec.index(0, p)
    return bytes(rec[p:end]), end + 1


class _BitReader:
    def __init__(self, data, byte_off):
        self.data = data
        self.pos = byte_off * 8

    def get(self, n):
        v = 0
        for k in range(n):
            byte = self.data[self.pos >> 3]
            v |= ((byte >> (self.pos & 7)) & 1) << k
            self.pos += 1
        return v


def _decode_form_t(rec, byte_off, set_mask, exp_mask, nsteps):
    r = _BitReader(rec, byte_off)
    steps = []
    for _ in range(nsteps):
        op = r.get(2)
        if op == 0:
            v = unpack_values(set_mask,
                              r.get(bin(set_mask).count("1")))
            steps.append(("SET", set_mask, v))
        elif op == 1:
            v = unpack_values(exp_mask,
                              r.get(bin(exp_mask).count("1")))
            steps.append(("EXP", exp_mask, v))
        elif op == 2:
            steps.append(("EXPZ", exp_mask))
        else:
            raise AssertionError("bad form-T opcode")
    return steps


def hexs(data, per=12):
    lines = []
    for i in range(0, len(data), per):
        lines.append("\t" + " ".join(f"0x{b:02X}," for b in data[i:i + per]))
    return "\n".join(lines)


def master_data_size(residency):
    """Exact master library data bytes (dictionary + streams +
    strings + moff) for a residency vector parallel to ENTRIES —
    the same packing the emitter in main() performs. Used to price
    tentative residents in the pass-2 greedy, where dictionary
    order and stream encodings shift as entries join."""
    pair_set = set()
    for e, res in zip(ENTRIES, residency):
        if res:
            pair_set.update(order_pairs(e[8]))
    counts = {}
    first = {}
    seq = 0
    for e, res in zip(ENTRIES, residency):
        if not res:
            continue
        for p in entry_pairs(e[8]):
            counts[p] = counts.get(p, 0) + 1
            if p not in first:
                first[p] = seq
                seq += 1
    mdict = sorted(pair_set, key=lambda p: (-counts[p], first[p]))
    blob_len = 0
    seen = set()
    strs_len = 0
    n_res = 0
    for e, res in zip(ENTRIES, residency):
        if not res:
            continue
        stream = encode_stream(e[8], mdict)
        if stream not in seen:
            seen.add(stream)
            blob_len += len(stream)
        strs_len += len(e[1]) + 1 + len(e[2]) + 1
        n_res += 1
    return 4 * len(mdict) + blob_len + strs_len + 2 * n_res


def main():
    fw = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    main_c = os.path.join(fw, "master", "main.c")
    slave_h = os.path.join(fw, "common", "library_slave.h")

    # ---- residency -----------------------------------------------
    # Pass 1 (forced): MASTER_KEEP, plus any entry that cannot be
    # fetched at all (expanded image over the RAM fetch limits).
    residency = []          # True = master-resident, parallel to ENTRIES
    for kind, base, label, mp, in_m, out_m, q, tri, steps in ENTRIES:
        img = reference_image(base, label, q, steps)
        pairs = order_pairs(steps)
        slave_ok = len(pairs) <= FETCH_MAX_PAIRS \
            and len(img) <= FETCH_IMG_MAX
        if not slave_ok and base not in MASTER_KEEP:
            print(f"WARNING: {base} exceeds the fetch limits; "
                  f"forced master-resident")
        residency.append(base in MASTER_KEEP or not slave_ok)
    # Pass 2 (gates): logic gates join the master in GATE_PRIORITY
    # order while the exact data growth over the pass-1 baseline
    # stays within MASTER_DATA_GROWTH_BUDGET. A gate that does not
    # fit stays slave-resident; later, cheaper gates still get
    # their turn.
    base_size = master_data_size(residency)
    by_base = {e[1]: i for i, e in enumerate(ENTRIES)}
    for base in GATE_PRIORITY:
        i = by_base[base]
        if residency[i]:
            continue
        trial = list(residency)
        trial[i] = True
        if master_data_size(trial) - base_size \
                <= MASTER_DATA_GROWTH_BUDGET:
            residency = trial
    n_res = sum(residency)

    # ---- emission order: residents first, then slave entries,
    # authoring order inside each group. Every emitted table is
    # indexed by this permuted position.
    perm = [i for i, r in enumerate(residency) if r] \
        + [i for i, r in enumerate(residency) if not r]
    P = [ENTRIES[i] for i in perm]          # entries in emitted order
    PRES = [residency[i] for i in perm]

    master_pair_set = set()
    for e, res in zip(P, PRES):
        if res:
            master_pair_set.update(order_pairs(e[8]))
    # final master dictionary order: by global use across master entries
    counts = {}
    first = {}
    seq = 0
    for e, res in zip(P, PRES):
        if not res:
            continue
        for p in entry_pairs(e[8]):
            counts[p] = counts.get(p, 0) + 1
            if p not in first:
                first[p] = seq
                seq += 1
    master_dict = sorted(master_pair_set, key=lambda p: (-counts[p], first[p]))

    # ---- master blob (identical streams share one offset) -------
    blob = bytearray()
    stream_offsets = {}
    entry_stream_off = []
    for e, res in zip(P, PRES):
        if not res:
            entry_stream_off.append(0)
            continue
        stream = encode_stream(e[8], master_dict)
        if stream not in stream_offsets:
            stream_offsets[stream] = len(blob)
            blob += stream
        entry_stream_off.append(stream_offsets[stream])

    # ---- form-P shared pair pool ----------------------------------
    # A pair used by k slave entries costs pair_nbytes once in
    # the pool plus 1 byte per reference, instead of k literals:
    # admit pairs whose measured net saving is positive, best
    # first, up to the one-byte index limit.
    global POOL
    freq = {}
    for e, res in zip(P, PRES):
        if not res:
            for pr in order_pairs(e[8]):
                freq[pr] = freq.get(pr, 0) + 1
    scored = []
    for pr, k in freq.items():
        nb = pair_nbytes(pr[0])
        net = k * (nb - 1) - nb
        if net > 0:
            scored.append((-net, pr))
    scored.sort()
    POOL = [pr for _neg, pr in scored[:POOL_MAX]]
    pool_index = {pr: i for i, pr in enumerate(POOL)}
    pool_blob = b"".join(packed_pair(m, v) for m, v in POOL)

    # ---- slave records (PK3) --------------------------------------
    records = bytearray()
    slave_len = []
    n_form_t = 0
    n_form_p = 0
    for e, res in zip(P, PRES):
        if res:
            slave_len.append(0)
            continue
        kind, base, label, mp, in_m, out_m, q, tri, steps = e
        rec_s = record_form_s(base, label, q, steps)
        rec_p = record_form_p(base, label, q, steps, pool_index)
        rec, form = (rec_p, "P") if len(rec_p) < len(rec_s) \
            else (rec_s, "S")
        fm = fixed_masks(steps)
        if fm is not None:
            rec_t = record_form_t(base, label, steps, fm[0], fm[1])
            if len(rec_t) < len(rec):
                rec, form = rec_t, "T"
        if form == "T":
            n_form_t += 1
        elif form == "P":
            n_form_p += 1
        # proof: the record expands to the reference image
        img = expand_record(rec, len(rec))
        assert img == reference_image(base, label, q, steps), \
            f"record for {base} does not expand to the reference image"
        assert len(rec) <= 255, \
            f"record for {base} exceeds the uint8 length field"
        slave_len.append(len(rec))
        records += rec

    # ---- master strings (master-resident entries, in order) -----
    strs = bytearray()
    for e, res in zip(P, PRES):
        if res:
            strs += e[1].encode() + b"\0" + e[2].encode() + b"\0"

    # ---- tuple index ----------------------------------------------
    tups = []
    tup_index = {}
    tidx = []
    for e in P:
        key = (e[4], e[5])
        if key not in tup_index:
            tup_index[key] = len(tups)
            tups.append(key)
        tidx.append(tup_index[key])
    assert len(tups) <= 256, "tuple table overflows the uint8 index"
    kind_val = {name: i for i, name in enumerate(EK_ORDER)}
    flags = []
    for e in P:
        assert e[3] <= 7, f"map index {e[3]} overflows the 3-bit field"
        flags.append(kind_val[KIND_C[e[0]]] | (e[3] << 4)
                     | (int(e[7]) << 7))
    qpacks = [qpack_of(e[6]) for e, res in zip(P, PRES) if res]
    moff = [entry_stream_off[i] for i, res in enumerate(PRES) if res]

    # ---- name facts (PROPOSED-CHANGES sections 2-8) ------------
    # Per emitted row, parallel to S4_FLAGS: S4_NFLG packs the
    # audited name facts from library_def.py (bit0 LS version
    # exists, bit1 CMOS version exists, bit2 cross-series twin,
    # bit3 same-series twin, bit4 Schmitt-split twin, bits 5-6
    # counter clock count). S4_TSTRS is sparse: in index order
    # it holds only the twin strings a composer cannot derive —
    # twin_x for 74-numbered entries (a CD entry's cross-series
    # twin is its own number in 74HC, so the composer uses the
    # base) and twin_s where one exists; each row's NFLG bits
    # say how many strings it contributed. lib_get() unpacks
    # both into the working entry; the name composers generate
    # every name from these facts, never from hand-edited rows.
    nflg = []
    tstrs = bytearray()
    for e in P:
        base = e[1]
        tx = TWIN_X.get(base, "")
        ts = TWIN_S.get(base, "")
        nflg.append((1 if base in LS_EXISTS else 0)
                    | (0 if base in LS_ONLY else 2)
                    | (4 if tx else 0)
                    | (8 if ts else 0)
                    | (16 if base in SCHMITT_SPLIT else 0)
                    | (COUNTER_CLOCKS.get(base, 0) << 5))
        if tx and e[0] != "CD":
            tstrs += tx.encode() + b"\0"
        if ts:
            tstrs += ts.encode() + b"\0"

    # ---- emit main.c block ---------------------------------------
    L = []
    L.append("/* ==== GENERATED LIBRARY DATA — do not edit by hand.")
    L.append(" * Source: tools/library_def.py, packed by tools/gen_library.py")
    L.append(" * (format PK1 + tuple index + PK3 slave store: see")
    L.append(" * gen_library.py). Regenerate with:")
    L.append(" *   (cd firmware && python3 tools/gen_library.py) */")
    L.append(f"#define NLIB {len(P)}")
    L.append(f"#define S4_NRES {n_res}")
    L.append("static const uint32_t S4_DICT[] = {")
    for i in range(0, len(master_dict), 4):
        chunk = master_dict[i:i + 4]
        L.append("\t" + " ".join(f"0x{(m << 16) | v:08X}u," for m, v in chunk))
    L.append("};")
    L.append("static const uint8_t S4_BLOB[] = {")
    L.append(hexs(bytes(blob)))
    L.append("};")
    L.append("static const uint8_t S4_STRS[] = {")
    L.append(hexs(bytes(strs)))
    L.append("};")
    L.append("/* Packed index: S4_TUP holds the unique (in_mask,")
    L.append(" * out_mask) pairs; S4_TIDX[i] selects entry i's pair;")
    L.append(" * S4_FLAGS[i] = kind | map<<4 | tristate<<7. Entries")
    L.append(" * are emitted residents-first: entry i is master-")
    L.append(" * resident iff i < S4_NRES, and S4_MOFF / S4_QPACK")
    L.append(" * are indexed directly by i for those rows (stream")
    L.append(" * offset into S4_BLOB; packed COUNT Q pins). */")
    L.append("static const uint16_t S4_TUP[] = {")
    for i in range(0, len(tups), 4):
        chunk = tups[i:i + 4]
        L.append("\t" + " ".join(f"0x{a:04X}, 0x{b:04X}," for a, b in chunk))
    L.append("};")
    L.append("static const uint8_t S4_TIDX[] = {")
    L.append(hexs(bytes(tidx)))
    L.append("};")
    L.append("static const uint8_t S4_FLAGS[] = {")
    L.append(hexs(bytes(flags)))
    L.append("};")
    L.append("/* Name facts: S4_NFLG[i] = ls_exists | cmos_exists<<1")
    L.append(" * | twin_x<<2 | twin_s<<3 | schmitt_split<<4 |")
    L.append(" * clocks<<5, from the audited tables in")
    L.append(" * tools/library_def.py. S4_TSTRS is sparse: in")
    L.append(" * index order, one string per stored twin (twin_x")
    L.append(" * for 74-numbered entries only — a CD entry's")
    L.append(" * twin_x is its own base — then twin_s); a row's")
    L.append(" * NFLG bits say how many strings it contributed. */")
    L.append("static const uint8_t S4_NFLG[] = {")
    L.append(hexs(bytes(nflg)))
    L.append("};")
    L.append("static const uint8_t S4_TSTRS[] = {")
    L.append(hexs(bytes(tstrs)))
    L.append("};")
    L.append("static const uint16_t S4_MOFF[] = {")
    for i in range(0, len(moff), 8):
        L.append("\t" + " ".join(f"0x{x:04X}," for x in moff[i:i + 8]))
    L.append("};")
    L.append("static const uint32_t S4_QPACK[] = {")
    for i in range(0, len(qpacks), 4):
        L.append("\t" + " ".join(f"0x{x:08X}u," for x in qpacks[i:i + 4]))
    L.append("};")
    L.append("/* ==== END GENERATED LIBRARY DATA ==== */")
    block = "\n".join(L) + "\n"

    src = open(main_c).read()
    a = src.index("/* ==== GENERATED LIBRARY DATA")
    b = src.index("/* ==== END GENERATED LIBRARY DATA ==== */")
    b = src.index("\n", b) + 1
    open(main_c, "w").write(src[:a] + block + src[b:])

    # ---- emit library_slave.h ------------------------------------
    H = []
    H.append("/* library_slave.h — GENERATED by tools/gen_library.py;")
    H.append(" * do not edit by hand. Slave-resident Stage 4 library")
    H.append(" * records (PK3 store): per entry a form-S record")
    H.append(" * [0x53][npairs][qpack][packed pairs][base][label]")
    H.append(" * [PK1 stream], a form-T record [0x54][set_mask]")
    H.append(" * [exp_mask][nsteps][base][label][bitstream], or a")
    H.append(" * form-P record [0x50][npairs][qpack][bitmap][items]")
    H.append(" * [base][label][stream] whose pairs are pool")
    H.append(" * references (bitmap bit set, one index byte) or")
    H.append(" * literals, the pool being S4S_POOL below (a run of")
    H.append(" * packed pairs, self-delimiting by popcount). The")
    H.append(" * slave expands a record into the master's fetch image")
    H.append(" * on first CMD_FETCH and serves chunks from RAM.")
    H.append(" * S4S_LEN[i] is entry i's record length in bytes,")
    H.append(" * 0 when the entry is master-resident; records lie")
    H.append(" * in index order in S4S_IMAGE. */")
    H.append("#ifndef LIBRARY_SLAVE_H")
    H.append("#define LIBRARY_SLAVE_H")
    H.append("#include <stdint.h>")
    H.append(f"#define S4_NLIB {len(P)}")
    H.append(f"#define S4S_NPOOL {len(POOL)}")
    H.append("static const uint8_t S4S_POOL[] = {")
    H.append(hexs(pool_blob if pool_blob else b"\0"))
    H.append("};")
    H.append("static const uint8_t S4S_LEN[S4_NLIB] = {")
    H.append(hexs(bytes(slave_len)))
    H.append("};")
    H.append("static const uint8_t S4S_IMAGE[] = {")
    H.append(hexs(bytes(records) if records else b"\0"))
    H.append("};")
    H.append("#endif")
    open(slave_h, "w").write("\n".join(H) + "\n")

    print(f"entries: {len(P)} ({n_res} master-resident, "
          f"{len(P) - n_res} slave-resident, {n_form_t} form-T "
          f"records, {n_form_p} form-P records, pool {len(POOL)} "
          f"pairs = {len(pool_blob)} B)")
    print(f"master: dict {len(master_dict)} pairs = {4 * len(master_dict)} B, "
          f"streams {len(blob)} B, strings {len(strs)} B, "
          f"tuples {len(tups)} = {4 * len(tups)} B + tidx {len(tidx)} B "
          f"+ flags {len(flags)} B + moff {2 * len(moff)} B "
          f"+ qpack {4 * len(qpacks)} B + name facts {len(nflg)} B "
          f"+ twin strings {len(tstrs)} B")
    print(f"slave: records {len(records)} B + lengths "
          f"{len(slave_len)} B")
    print(f"rewrote library block in {main_c}")
    print(f"wrote {slave_h}")


if __name__ == "__main__":
    raise SystemExit(main())
