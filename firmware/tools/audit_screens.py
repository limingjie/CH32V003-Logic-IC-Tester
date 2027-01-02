#!/usr/bin/env python3
"""
audit_screens.py — content audit of the OLED result screens.

The wrap audit this replaces checked LENGTH only: that a name
wraps losslessly and a function row fits 21 chars. It could
not see CONTENT — the hole a bench report fell through when a
74HC125's function row showed "??" (the font folds any byte
outside 0x20..0x5F to a '?' glyph, so a single out-of-range
byte in a composed row is invisible to a length check).

This audit compiles the REAL composer (master/oled.h with
UI_HOST_TEST, the same path mock_result.c uses) into a host
harness generated from library_def.py — so the table cannot
drift from the authoring source — and asserts, for every one
of the 143 entries x every family verdict (LS / CMOS /
indeterminate; counters also x modulus 0/10/16):

  * the function row is non-empty, <= 21 chars, and every
    byte of every rendered row is inside the font range
    0x20..0x5F (no '?' folding, no "??" anywhere);
  * the name wraps losslessly into at most 2 rows;
  * the Schmitt note row is present exactly for the
    Schmitt-split set (00/132 twin in all verdicts, the
    CD4011/4093 twin, the hex-inverter union under LS) and
    reads "SCHMITT NOT TESTABLE";
  * the package/power row is the package at the left and
    "VCC:<pin> GND:<pin>" right-aligned, exactly composed;
  * the counts row matches "<n>X INPUT(S) <m> OUTPUT(S)" for
    the entry's declared masks, and the format itself is
    brute-forced over every (in, out) pair with in+out <= 14
    (16 contacts minus VCC and GND) to prove the <= 21 bound;
  * no text reaches the drawing pages (rows 5..7 stay blank,
    the drawing flag is on): every result is one screen.

It also checks the fingerprint screens for every map x
family word, the possible-CD4046B screen on the hardware
classification (pin 13 INPUT + release flag), and the
no-power screen.

Two tiers: the ASSERTIONS above brute-force the composer's
full input space, including combinations the identifier can
never emit (a 193 at MOD10, a counter with no modulus) —
that coverage proves no combination overflows or prints
garbage and must not shrink. The LISTING (the screen
renders and the name/function summary at the end) is the
owner's eyeball copy, so it shows only REACHABLE
combinations: assertion renders are swallowed at the fd
level, and a counter appears only at the modulus its own
CNT step declares in library_def.py (a matched counter
always confirms its modulus), never in the no-modulus form.
The listing pass byte-checks its own renders, since two of
its combinations (LS x MOD16, INDET x MOD10) sit outside
the assertion loop's staggered counter sampling.

Run:  python3 audit_screens.py        (exit 0 = clean)
"""

import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import library_def  # noqa: E402

EK = {"COUNTER": 0, "NAND_TWIN": 1, "AND08": 2, "OR32": 3,
      "XOR86": 4, "NOR02": 5, "INV": 6, "BUF125": 7, "BUF126": 8,
      "PART": 9, "CD": 10}

# Per-map screen data: (span, vcc DUT pin, gnd DUT pin, pkg).
# Mirrors main.c's MAPS[] + contact_to_pin_m() (the mock
# screens bench-verified the rotated seat: VCC pin 4, GND
# pin 11 for the 73 seat). The spans are cross-checked
# against MAPS[] in main.c below so the table cannot drift.
MAP_SCREEN = [
    (16, 16, 8, "DIP-16"),   # 0 Standard DIP-16
    (14, 14, 7, "DIP-14"),   # 1 Standard DIP-14
    (8, 8, 4, "DIP-8"),      # 2 DIP-8 CD40107
    (14, 4, 11, "DIP-14"),   # 3 Rotated 73/77/78
    (14, 5, 10, "DIP-14"),   # 4 Rotated 90/92/93
    (16, 1, 8, "DIP-16"),    # 5 CD4049 / CD4050
]

HARNESS = r"""
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <fcntl.h>
#include <unistd.h>

#define UI_HOST_TEST 1
#include "oled.h"
#undef printf

/* ui_result() prints every screen it composes (the host
 * mock-up path in oled.h). The assertion loops render the
 * full brute-force space, including unreachable
 * combinations; those renders are swallowed so that the
 * only screen renders on stdout are the listing pass's
 * reachable ones. Assertions and the screen count are
 * unaffected - only the stdout side effect is gated. */
static int saved_fd = -1, null_fd = -1;
static void renders_off(void)
{
    fflush(stdout);
    if (saved_fd >= 0) dup2(null_fd, fileno(stdout));
}
static void renders_on(void)
{
    fflush(stdout);
    if (saved_fd >= 0) dup2(saved_fd, fileno(stdout));
}

static int failures = 0, screens = 0;
#define CHECK(cond, ...) do { \
    if (!(cond)) { failures++; \
        fprintf(stderr, "FAIL: "); \
        fprintf(stderr, __VA_ARGS__); \
        fprintf(stderr, "\n"); } } while (0)

/* ui_lines rows are space-padded to 21 + NUL. */
static void trimmed(int row, char *out)
{
    memcpy(out, ui_lines[row], UI_COLS);
    out[UI_COLS] = 0;
    for (int i = UI_COLS - 1; i >= 0 && out[i] == ' '; i--) out[i] = 0;
}

static void check_screen_bytes(const char *what)
{
    for (int r = 0; r < UI_ROWS; r++) {
        for (int c = 0; c < UI_COLS; c++) {
            unsigned char ch = (unsigned char)ui_lines[r][c];
            CHECK(ch >= 0x20 && ch <= 0x5F,
                  "%s: row %d col %d byte 0x%02X folds to '?'",
                  what, r, c, ch);
        }
        char t[UI_COLS + 1];
        trimmed(r, t);
        CHECK(strstr(t, "??") == NULL,
              "%s: row %d contains \"??\": '%s'", what, r, t);
    }
}

static int row_with_text(const char *text)
{
    for (int r = 0; r < UI_ROWS; r++) {
        char t[UI_COLS + 1];
        trimmed(r, t);
        if (strcmp(t, text) == 0) return r;
    }
    return -1;
}

/* The package/power row, composed independently: package at
 * the left, power group ending at column 21. */
static void check_pkg_power(int vcc, int gnd, const char *pkg,
                            const char *what)
{
    char pwr[20], exp[UI_COLS + 1];
    if (vcc > 0) snprintf(pwr, sizeof(pwr), "VCC:%d GND:%d", vcc, gnd);
    else snprintf(pwr, sizeof(pwr), "VCC-- GND--");
    memset(exp, ' ', UI_COLS);
    exp[UI_COLS] = 0;
    if (pkg) memcpy(exp, pkg, strlen(pkg));
    memcpy(exp + UI_COLS - (int)strlen(pwr), pwr, strlen(pwr));
    for (int r = 0; r < UI_ROWS; r++)
        if (memcmp(ui_lines[r], exp, UI_COLS) == 0) return;
    CHECK(0, "%s: package/power row '%s' not found", what, exp);
}

static void check_counts(int nin, int nout, const char *what)
{
    char exp[32];
    snprintf(exp, sizeof(exp), "%dX INPUT%s %dX OUTPUT%s",
             nin, nin == 1 ? "" : "S", nout, nout == 1 ? "" : "S");
    CHECK(strlen(exp) <= UI_COLS,
          "%s: counts row '%s' exceeds 21 chars", what, exp);
    CHECK(row_with_text(exp) >= 0,
          "%s: counts row '%s' not found", what, exp);
}

typedef struct {
    int kind; const char *base; const char *label;
    int span, vcc, gnd; const char *pkg;
    unsigned in_m, out_m;
    int decl_mod; /* CNT-declared modulus (counters); else 0 */
} ent_t;

static const ent_t ENTS[] = {
__ENTRIES__
};
#define NENTS (sizeof(ENTS) / sizeof(ENTS[0]))

static void letters_for(const ent_t *e, char letters[17])
{
    for (int p = 1; p <= 16; p++) {
        if (p > e->span) { letters[p] = '-'; continue; }
        if (p == e->vcc) { letters[p] = 'V'; continue; }
        if (p == e->gnd) { letters[p] = 'G'; continue; }
        letters[p] = (e->in_m >> (p - 1)) & 1 ? 'I' :
                     (e->out_m >> (p - 1)) & 1 ? 'O' : 'X';
    }
}

static int popcnt(unsigned m) { int n = 0; while (m) { n += m & 1; m >>= 1; } return n; }

static void audit_entry(const ent_t *e, int fam, int modulus)
{
    char name[128], func[64], note[22], what[96];
    snprintf(what, sizeof(what), "%s fam=%d mod=%d",
             e->base, fam, modulus);
    ui_screen_v4(e->kind, e->base, e->label, fam, modulus,
                 name, sizeof(name), func, sizeof(func),
                 note, sizeof(note));
    screens++;

    /* function row content */
    CHECK(func[0] != 0, "%s: function row empty", what);
    CHECK(strlen(func) <= UI_COLS,
          "%s: function row '%s' exceeds 21 chars", what, func);
    for (const char *p = func; *p; p++)
        CHECK((unsigned char)*p >= 0x20 && (unsigned char)*p <= 0x5F,
              "%s: function byte 0x%02X outside the font range",
              what, (unsigned char)*p);

    /* name wraps losslessly into <= 2 rows */
    ui_clear();
    int next = ui_wrap_name(name, 0, 2);
    CHECK(next >= 1 && next <= 2, "%s: name takes %d rows", what, next);
    {
        char joined[160] = "", want[160] = "";
        for (int r = 0; r < next; r++) {
            char t[UI_COLS + 1];
            trimmed(r, t);
            if (r) strcat(joined, " ");
            strcat(joined, t);
        }
        /* normalise the composed name the same way */
        for (const char *p = name; *p; p++) {
            char ch = *p == '\n' ? ' ' : *p;
            if (ch == ' ' && want[0] &&
                want[strlen(want) - 1] == ' ') continue;
            size_t l = strlen(want);
            want[l] = ch; want[l + 1] = 0;
        }
        while (want[0] && want[strlen(want) - 1] == ' ')
            want[strlen(want) - 1] = 0;
        CHECK(strcmp(joined, want) == 0,
              "%s: name wrap lossy: composed '%s' rendered '%s'",
              what, want, joined);
    }

    /* Schmitt note expectation */
    int want_note = e->kind == 1 /* NAND_TWIN, all verdicts */
        || (e->kind == 10 && strcmp(e->base, "4011") == 0)
        || (e->kind == 6 && fam == 1); /* INV union, LS only */
    if (want_note)
        CHECK(strcmp(note, "SCHMITT NOT TESTABLE") == 0,
              "%s: note row is '%s', want the Schmitt note",
              what, note);
    else
        CHECK(note[0] == 0, "%s: unexpected note row '%s'",
              what, note);

    /* full screen through the real ui_result */
    char letters[17];
    letters_for(e, letters);
    int nin = popcnt(e->in_m), nout = popcnt(e->out_m);
    ui_result(name, func, note, NULL, e->vcc, e->gnd, e->pkg,
              e->span, letters, nin, nout);
    check_screen_bytes(what);
    CHECK(row_with_text(func) >= 0,
          "%s: function row '%s' not on screen verbatim", what, func);
    if (want_note)
        CHECK(row_with_text("SCHMITT NOT TESTABLE") >= 0,
              "%s: note row missing from screen", what);
    check_pkg_power(e->vcc, e->gnd, e->pkg, what);
    check_counts(nin, nout, what);
    CHECK(ui_draw_on == 1, "%s: drawing not on", what);
    for (int r = 5; r < UI_ROWS; r++) {
        char t[UI_COLS + 1];
        trimmed(r, t);
        CHECK(t[0] == 0, "%s: text reached drawing page %d", what, r);
    }

}

/* The listing pass: reachable combinations only (see the
 * header comment). Renders through the same composer and
 * screen path and byte-checks its own output, but is not
 * part of the assertion screen count. */
static void list_entry(const ent_t *e, int fam, int modulus)
{
    char name[128], func[64], note[22], what[96];
    snprintf(what, sizeof(what), "listing %s fam=%d mod=%d",
             e->base, fam, modulus);
    ui_screen_v4(e->kind, e->base, e->label, fam, modulus,
                 name, sizeof(name), func, sizeof(func),
                 note, sizeof(note));
    char letters[17];
    letters_for(e, letters);
    ui_result(name, func, note, NULL, e->vcc, e->gnd, e->pkg,
              e->span, letters, popcnt(e->in_m), popcnt(e->out_m));
    check_screen_bytes(what);

    /* the name rows are the screen rows above the function row */
    char nrows[300] = "";
    int fr = row_with_text(func);
    for (int r = 0; r < fr; r++) {
        char t[UI_COLS + 1];
        trimmed(r, t);
        if (r) strcat(nrows, " / ");
        strcat(nrows, t);
    }
    printf("LIST\t%s\t%d\t%d\t%s\t%s\t%s\n", e->base, fam, modulus,
           nrows, func, note[0] ? note : "-");
}

int main(void)
{
    saved_fd = dup(fileno(stdout));
    null_fd = open("/dev/null", O_WRONLY);
    renders_off();

    /* counts-format bound, brute-forced: every (in, out)
     * with in + out <= 14 must fit 21 chars */
    for (int a = 0; a <= 14; a++)
        for (int b = 0; b + a <= 14; b++) {
            char buf[32];
            snprintf(buf, sizeof(buf), "%dX INPUT%s %dX OUTPUT%s",
                     a, a == 1 ? "" : "S", b, b == 1 ? "" : "S");
            CHECK(strlen(buf) <= UI_COLS,
                  "counts bound: '%s' exceeds 21 chars", buf);
        }

    for (unsigned i = 0; i < NENTS; i++) {
        const ent_t *e = &ENTS[i];
        audit_entry(e, 2, 0); /* CMOS */
        audit_entry(e, 1, 0); /* LS */
        audit_entry(e, 0, 0); /* indeterminate */
        if (e->kind == 0) {   /* counters: modulus variants */
            audit_entry(e, 2, 10);
            audit_entry(e, 2, 16);
            audit_entry(e, 1, 10);
            audit_entry(e, 0, 16);
        }
    }

    /* fingerprint screens: every map x family word */
    {
        static const struct { int span, vcc, gnd; const char *pkg; }
            maps[] = { __MAPS__ };
        static const char *fams[] =
            { "CMOS", "TTL-TYPE", "MIXED", "UNKNOWN" };
        for (unsigned mi = 0;
             mi < sizeof(maps) / sizeof(maps[0]); mi++) {
            for (unsigned fi = 0;
                 fi < sizeof(fams) / sizeof(fams[0]); fi++) {
                char letters[17], what[64];
                for (int p = 1; p <= 16; p++)
                    letters[p] = p > maps[mi].span ? '-' :
                        p == maps[mi].vcc ? 'V' :
                        p == maps[mi].gnd ? 'G' : 'I';
                snprintf(what, sizeof(what), "fingerprint map %u %s",
                         mi, fams[fi]);
                ui_result(NULL, NULL, NULL, (char *)fams[fi],
                          maps[mi].vcc, maps[mi].gnd, maps[mi].pkg,
                          maps[mi].span, letters, 3, 2);
                screens++;
                check_screen_bytes(what);
                char exp[32];
                snprintf(exp, sizeof(exp), "FAMILY: %s", fams[fi]);
                CHECK(row_with_text(exp) == 0,
                      "%s: family row wrong", what);
                CHECK(row_with_text("NO LIBRARY MATCH") == 1,
                      "%s: no-match row wrong", what);
                check_pkg_power(maps[mi].vcc, maps[mi].gnd,
                                maps[mi].pkg, what);
                check_counts(3, 2, what);
            }
        }
    }

    /* possible-CD4046B screen, hardware classification:
     * pin 13 INPUT (release-flagged), outputs {1,2,4,6,7,12},
     * inputs {3,5,9,10,11,13,14,15} */
    {
        char letters[17];
        const char *cls = "OOIOIOOGVIIIOIII"; /* pins 1..16 */
        for (int p = 1; p <= 16; p++) letters[p] = cls[p - 1];
        ui_result("POSSIBLE CD4046B", "PLL -FINGERPRINT ONLY",
                  NULL, NULL, 16, 8, "DIP-16", 16, letters, 8, 6);
        screens++;
        check_screen_bytes("possible 4046");
        CHECK(row_with_text("POSSIBLE CD4046B") == 0,
              "4046: name row wrong");
        CHECK(row_with_text("PLL -FINGERPRINT ONLY") == 1,
              "4046: function row wrong");
        check_pkg_power(16, 8, "DIP-16", "possible 4046");
        check_counts(8, 6, "possible 4046");
    }

    /* no-power screen */
    {
        ui_result(NULL, NULL, NULL, NULL, -1, -1, NULL, 0,
                  NULL, 0, 0);
        screens++;
        check_screen_bytes("no power");
        CHECK(row_with_text("NO LIBRARY MATCH") == 0,
              "no power: row 0 wrong");
        CHECK(row_with_text("STAGE 0: UNKNOWN MAP") == 1,
              "no power: row 1 wrong");
        {
            /* the placeholder group stands alone on row 2,
             * right-aligned like any power group */
            char exp[UI_COLS + 1];
            memset(exp, ' ', UI_COLS);
            exp[UI_COLS] = 0;
            memcpy(exp + UI_COLS - 11, "VCC-- GND--", 11);
            CHECK(memcmp(ui_lines[2], exp, UI_COLS) == 0,
                  "no power: power placeholder row wrong");
        }
        CHECK(row_with_text("NO POWER APPLIED") == 3,
              "no power: advisory row wrong");
        CHECK(row_with_text("CHECK SEATING / TYPE") == 4,
              "no power: advisory row 2 wrong");
    }

    /* listing pass: reachable combinations only - a counter
     * at its CNT-declared modulus, every other entry in the
     * plain three-verdict form. This is the only pass whose
     * screen renders reach stdout. */
    renders_on();
    for (unsigned i = 0; i < NENTS; i++) {
        const ent_t *e = &ENTS[i];
        int mod = e->kind == 0 ? e->decl_mod : 0;
        list_entry(e, 2, mod);
        list_entry(e, 1, mod);
        list_entry(e, 0, mod);
    }

    printf("AUDIT: %d screens checked, %d failures\n",
           screens, failures);
    return failures ? 1 : 0;
}
"""


def cstr(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def main():
    # cross-check the MAP_SCREEN spans against main.c's MAPS[]
    main_c = open(os.path.join(HERE, "..", "master", "main.c")).read()
    m = re.search(r"static const powermap_t MAPS\[\] = \{(.*?)\n\};",
                  main_c, re.S)
    spans = [int(x) for x in
             re.findall(r"\{\s*\"[^\"]+\",\s*\d+,\s*\d+,\s*(\d+),", m.group(1))]
    assert spans == [s for (s, _, _, _) in MAP_SCREEN], \
        f"MAP_SCREEN spans {spans} drifted from MAPS[] in main.c"

    rows = []
    for e in library_def.ENTRIES:
        kind, base, label, map_idx = e[0], e[1], e[2], e[3]
        in_m, out_m = e[4], e[5]
        # the modulus the entry's own CNT step declares; the
        # listing shows counters only at this modulus
        decl_mod = 0
        if kind == "COUNTER":
            cnts = [s[3] for s in e[8] if s[0] == "CNT"]
            assert len(cnts) == 1, \
                f"{base}: expected one CNT step, got {len(cnts)}"
            decl_mod = cnts[0]
            assert decl_mod in (10, 16), \
                f"{base}: CNT modulus {decl_mod} not in (10, 16)"
        span, vcc, gnd, pkg = MAP_SCREEN[map_idx]
        rows.append(
            f'\t{{ {EK[kind]}, {cstr(base)}, {cstr(label)}, '
            f'{span}, {vcc}, {gnd}, {cstr(pkg)}, '
            f'0x{in_m:04X}u, 0x{out_m:04X}u, {decl_mod} }},')
    maps = ", ".join(
        f"{{ {s}, {v}, {g}, {cstr(p)} }}"
        for (s, v, g, p) in MAP_SCREEN)
    src = (HARNESS.replace("__ENTRIES__", "\n".join(rows))
                  .replace("__MAPS__", maps))
    with tempfile.TemporaryDirectory() as td:
        cpath = os.path.join(td, "audit.c")
        exe = os.path.join(td, "audit")
        open(cpath, "w").write(src)
        cc = subprocess.run(
            ["cc", "-std=c99", "-Wall", "-Wextra", "-O2",
             "-fsanitize=address,undefined",
             "-I", os.path.join(HERE, "..", "master"),
             "-o", exe, cpath],
            capture_output=True, text=True)
        if cc.returncode != 0:
            print(cc.stdout)
            print(cc.stderr)
            print("AUDIT: harness build failed")
            return 1
        run = subprocess.run([exe], capture_output=True, text=True)
    sys.stderr.write(run.stderr)
    listing = []
    for line in run.stdout.splitlines():
        if line.startswith("LIST\t"):
            _, base, fam, mod, name, func, note = line.split("\t")
            listing.append((base, int(fam), int(mod), name, func, note))
        else:
            print(line)
    fam_name = {2: "CMOS", 1: "LS", 0: "INDET"}
    print(f"\n--- listing (reachable combinations only): "
          f"{len(listing)} composed screens ---")
    for base, fam, mod, name, func, note in listing:
        mod_s = f" MOD{mod}" if mod else ""
        print(f"{base:>6} {fam_name[fam]:<5}{mod_s:<6} "
              f"name[{name}] func[{func}] note[{note}]")
    return run.returncode


if __name__ == "__main__":
    raise SystemExit(main())
