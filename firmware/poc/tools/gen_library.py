#!/usr/bin/env python3
"""gen_library.py — pack tools/library_def.py into C tables.

Run from firmware/poc:  python3 tools/gen_library.py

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
  share one blob offset.

Residency (Phase 2b): the 16 K master cannot hold the whole
library, so whole entries may live in the SLAVE's flash. The
master keeps only a packed index (10 B/entry, no pointers):

  S4_LIB — uint16 words, 5 per entry:
    [in_mask][out_mask][qpack_lo][qpack_hi | kind<<4 | map<<9 |
     tri<<11 | slave<<12][stream offset in S4_BLOB (master rows)]
    qpack packs the four COUNT Q pins at 5 bits each (0 = none).

  Master-resident entries: their pairs join the shared S4_DICT,
  their streams join S4_BLOB, and their base/label strings join
  S4_STRS (in entry order; lib_get walks it). Residency policy:
  MASTER_KEEP entries (and any entry too big to fetch) are always
  resident; logic gates then join in GATE_PRIORITY order while
  the master data growth over that forced baseline stays within
  MASTER_DATA_GROWTH_BUDGET bytes — the basic gates are the most
  tested parts, and a resident entry never touches the fetch
  path.

  Slave-resident entries: a self-contained image in the slave's
  library_slave.h — [total u16][npairs u8][pairs u32 x n]
  [base, NUL][label, NUL][stream] — the stream encoded against
  the image's own local dictionary. At identification time the
  master fetches the image ONCE over CMD_FETCH into RAM and
  executes it locally (step timing never crosses the bus). An
  entry whose image would exceed FETCH_IMG_MAX bytes or
  FETCH_MAX_PAIRS pairs is forced master-resident.

tools/sim_stage4.py parses everything emitted here (index,
dictionary, blob, strings and slave images) and decodes every
entry from exactly the bytes its executor will see.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from library_def import ENTRIES  # noqa: E402

MASTER_KEEP = {"193", "00", "32"}  # bench re-test entries stay local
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
# Calibrated on the compiled object totals (.text + .rodata +
# .rodata.str1.1 + .rodata.cst8, clang proxy): at the baseline the
# console (DEBUG) object is 16,378 B and the product (OLED) object
# is 15,635 B, and object growth tracks data growth 1:1 (measured
# +93 B data -> +92 B object; +129 B data -> +128 B object). The
# console cap of 16,500 B leaves 122 B, so data growth is capped
# at 123 B; the product cap of 16,200 B (566 B) is not binding.
MASTER_DATA_GROWTH_BUDGET = 123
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
    poc = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    main_c = os.path.join(poc, "master", "main.c")
    slave_h = os.path.join(poc, "common", "library_slave.h")

    # ---- residency -----------------------------------------------
    # Pass 1 (forced): MASTER_KEEP, plus any entry that cannot be
    # fetched at all (image over the RAM fetch limits).
    residency = []          # True = master-resident
    for kind, base, label, mp, in_m, out_m, q, tri, steps in ENTRIES:
        pairs = order_pairs(steps)
        stream_len = len(encode_stream(steps, pairs))
        img_len = 3 + 4 * len(pairs) + len(base) + 1 + len(label) + 1 \
            + stream_len
        slave_ok = len(pairs) <= FETCH_MAX_PAIRS and img_len <= FETCH_IMG_MAX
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
    master_pair_set = set()
    for (kind, base, label, mp, in_m, out_m, q, tri, steps), res \
            in zip(ENTRIES, residency):
        if res:
            master_pair_set.update(order_pairs(steps))
    # final master dictionary order: by global use across master entries
    counts = {}
    first = {}
    seq = 0
    for (kind, base, label, mp, in_m, out_m, q, tri, steps), res \
            in zip(ENTRIES, residency):
        if not res:
            continue
        for p in entry_pairs(steps):
            counts[p] = counts.get(p, 0) + 1
            if p not in first:
                first[p] = seq
                seq += 1
    master_dict = sorted(master_pair_set, key=lambda p: (-counts[p], first[p]))

    # ---- master blob (identical streams share one offset) -------
    blob = bytearray()
    stream_offsets = {}
    entry_stream_off = []
    for (kind, base, label, mp, in_m, out_m, q, tri, steps), res \
            in zip(ENTRIES, residency):
        if not res:
            entry_stream_off.append(0)
            continue
        stream = encode_stream(steps, master_dict)
        if stream not in stream_offsets:
            stream_offsets[stream] = len(blob)
            blob += stream
        entry_stream_off.append(stream_offsets[stream])

    # ---- slave images --------------------------------------------
    images = bytearray()
    slave_off = []
    for (kind, base, label, mp, in_m, out_m, q, tri, steps), res \
            in zip(ENTRIES, residency):
        if res:
            slave_off.append(0xFFFF)
            continue
        pairs = order_pairs(steps)
        stream = encode_stream(steps, pairs)
        img = bytearray()
        total = 3 + 4 * len(pairs) + len(base) + 1 + len(label) + 1 \
            + len(stream)
        img += bytes((total & 0xFF, total >> 8, len(pairs)))
        for m, v in pairs:
            pv = (m << 16) | v
            img += bytes((pv & 0xFF, (pv >> 8) & 0xFF,
                          (pv >> 16) & 0xFF, (pv >> 24) & 0xFF))
        img += base.encode() + b"\0" + label.encode() + b"\0" + stream
        assert len(img) == total
        slave_off.append(len(images))
        images += img

    # ---- master strings (master-resident entries, in order) -----
    strs = bytearray()
    for (kind, base, label, mp, in_m, out_m, q, tri, steps), res \
            in zip(ENTRIES, residency):
        if res:
            strs += base.encode() + b"\0" + label.encode() + b"\0"

    # ---- emit main.c block ---------------------------------------
    kind_val = {name: i for i, name in enumerate(EK_ORDER)}
    rows = []
    moff = []
    for i, ((kind, base, label, mp, in_m, out_m, q, tri, steps), res) \
            in enumerate(zip(ENTRIES, residency)):
        qp = 0
        if q:
            for j, pin in enumerate(q):
                qp |= pin << (5 * j)
        # flags word: qpack_hi(4) | kind<<4 | map<<9 | tri<<11 | slave<<12
        w3 = ((qp >> 16) & 0xF) | (kind_val[KIND_C[kind]] << 4) \
            | (mp << 9) | (int(tri) << 11) | (int(not res) << 12)
        rows.append((in_m, out_m, qp & 0xFFFF, w3, base, res))
        if res:
            moff.append(entry_stream_off[i])
    L = []
    L.append("/* ==== GENERATED LIBRARY DATA — do not edit by hand.")
    L.append(" * Source: tools/library_def.py, packed by tools/gen_library.py")
    L.append(" * (format PK1 + packed index + slave residency: see")
    L.append(" * gen_library.py). Regenerate with:")
    L.append(" *   (cd firmware/poc && python3 tools/gen_library.py) */")
    L.append(f"#define NLIB {len(ENTRIES)}")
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
    L.append("/* Packed index: 4 uint16 per entry — in_mask, out_mask,")
    L.append(" * qpack_lo, qpack_hi|kind<<4|map<<9|tri<<11|slave<<12.")
    L.append(" * S4_MOFF holds the S4_BLOB stream offsets of the")
    L.append(" * master-resident rows only, in row order. lib_get(). */")
    L.append("static const uint16_t S4_LIB[] = {")
    for in_m, out_m, qlo, w3, base, res in rows:
        L.append(f"\t0x{in_m:04X}, 0x{out_m:04X}, 0x{qlo:04X}, "
                 f"0x{w3:04X}, /* {base}"
                 f"{'' if res else ' (slave)'} */")
    L.append("};")
    L.append("static const uint16_t S4_MOFF[] = {")
    for i in range(0, len(moff), 8):
        L.append("\t" + " ".join(f"0x{x:04X}," for x in moff[i:i + 8]))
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
    H.append(" * images (Phase 2b): per entry [total u16][npairs u8]")
    H.append(" * [pairs u32 x n][base NUL][label NUL][PK1 stream].")
    H.append(" * S4S_OFF[i] is entry i's image offset, 0xFFFF when the")
    H.append(" * entry is master-resident. Served via CMD_FETCH. */")
    H.append("#ifndef LIBRARY_SLAVE_H")
    H.append("#define LIBRARY_SLAVE_H")
    H.append("#include <stdint.h>")
    H.append(f"#define S4_NLIB {len(ENTRIES)}")
    H.append("static const uint16_t S4S_OFF[S4_NLIB] = {")
    for i in range(0, len(slave_off), 8):
        H.append("\t" + " ".join(f"0x{x:04X}," for x in slave_off[i:i + 8]))
    H.append("};")
    H.append("static const uint8_t S4S_IMAGE[] = {")
    H.append(hexs(bytes(images) if images else b"\0"))
    H.append("};")
    H.append("#endif")
    open(slave_h, "w").write("\n".join(H) + "\n")

    n_master = sum(residency)
    print(f"entries: {len(ENTRIES)} ({n_master} master-resident, "
          f"{len(ENTRIES) - n_master} slave-resident)")
    print(f"master: dict {len(master_dict)} pairs = {4 * len(master_dict)} B, "
          f"streams {len(blob)} B, strings {len(strs)} B, "
          f"index {8 * len(ENTRIES)} B + moff {2 * sum(residency)} B")
    print(f"slave: images {len(images)} B")
    for (kind, base, *_), res in zip(ENTRIES, residency):
        print(f"  {base}: {'master' if res else 'slave'}")
    print(f"rewrote library block in {main_c}")
    print(f"wrote {slave_h}")


if __name__ == "__main__":
    raise SystemExit(main())
