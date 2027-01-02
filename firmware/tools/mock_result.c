/*
 * mock_result.c — host mock-ups of the OLED result screen (v4).
 *
 * Compiles master/oled.h with UI_HOST_TEST: the I2C driver is
 * compiled out and "drawing" prints the screen to stdout, so
 * the result-screen layout can be eyeballed and diffed without
 * hardware. The text pages print as |...| lines; the IC
 * drawing (pixel work on the device) prints as the prototype's
 * three ASCII rows — letters, the shell with its
 * pin numbers, letters. The letter arrays below are the
 * Stage-3 classifications from real bench runs (or, for the
 * 175/139, the entries' declared pin patterns), in DUT pin
 * order (index 1..16), exactly as main.c's ui_letters() builds
 * them (the 74HC73 case is a layout exercise for the rotated
 * seat, composed from the entry's pin pattern).
 *
 * Identified screens are composed by the REAL ui_screen_v4()
 * from (kind, base, label, family, modulus, name facts) —
 * kind is main.c's EK_* value, family its FAM_* value
 * (1 = LS, 2 = CMOS, 0 = indeterminate), the facts the
 * entry's audited row in tools/library_def.py — exactly as
 * main.c composes them.
 *
 * Build & run:
 *   cc -o /tmp/mock_result mock_result.c && /tmp/mock_result
 */
#include <stdio.h>
#include <stdint.h>
#include <string.h>

#define UI_HOST_TEST 1
#include "../master/oled.h"
#undef printf

/* bottom: DUT pins 1..8 left-to-right; top: DUT pins span..9
 * left-to-right (the order the screen's top row reads). */
static void mk_letters(char letters[17], int span,
                       const char *bottom8, const char *top)
{
	letters[0] = 0;
	for (int pin = 1; pin <= 8; pin++) letters[pin] = bottom8[pin - 1];
	for (int i = 0; span - i > 8; i++) letters[span - i] = top[i];
}

/* The entry's audited name facts (tools/library_def.py),
 * packed into the ui_facts_t ui_screen_v4() now takes. */
static ui_facts_t F(int ls, int cmos, const char *tx,
                    const char *ts, int schmitt, int clocks)
{
	ui_facts_t f;
	f.ls_exists = ls;
	f.cmos_exists = cmos;
	f.has_twin_x = tx != NULL;
	f.has_twin_s = ts != NULL;
	f.schmitt_split = schmitt;
	f.clocks = clocks;
	f.twin_x = tx;
	f.twin_s = ts;
	return f;
}

static void show(const char *title, int kind, const char *base,
                 const char *label, int modulus, int fam,
                 ui_facts_t fcts,
                 int vcc_pin, int gnd_pin, const char *pkg, int span,
                 const char *letters, int n_in, int n_out)
{
	char name[128], func[64], note[22];
	ui_screen_v4(kind, base, label, fam, modulus, &fcts,
	             name, sizeof(name), func, sizeof(func),
	             note, sizeof(note));
	printf("== %s ==\n", title);
	ui_result(name, func, note, NULL, vcc_pin, gnd_pin,
	          pkg, span, letters, n_in, n_out);
	putchar('\n');
}

static void show_fingerprint(const char *title, const char *fam_line,
                             int vcc_pin, int gnd_pin,
                             const char *pkg, int span,
                             const char *letters, int n_in, int n_out)
{
	printf("== %s ==\n", title);
	ui_result(NULL, NULL, NULL, fam_line, vcc_pin, gnd_pin,
	          pkg, span, letters, n_in, n_out);
	putchar('\n');
}

/* main.c EK_* values */
#define K_COUNTER   0
#define K_NAND_TWIN 1
#define K_BUF125    7
#define K_INV       6
#define K_PART      9
#define K_CD       10
/* main.c FAM_* values */
#define F_INDET 0
#define F_LS   1
#define F_CMOS 2

int main(void)
{
	char l[17];

	/* 74HC175 identified (CMOS verdict): in {1,4,5,9,12,13},
	 * out {2,3,6,7,10,11,14,15} (Q and Q-bar). */
	mk_letters(l, 16, "IOOIIOOG", "VOOIIOOI");
	show("74HC175 (DIP-16)", K_PART, "175", "4X D flip-flop", 0,
	     F_CMOS, F(1, 1, "40175", NULL, 0, 0),
	     16, 8, "DIP-16", 16, l, 6, 8);

	/* The founding fake: a CMOS 193 under a 74LS191 marking.
	 * in {1,4,5,9,10,11,14,15}, out {2,3,6,7,12,13}. */
	mk_letters(l, 16, "IOOIIOOG", "VIIOOIII");
	show("founding fake 193 (DIP-16)", K_COUNTER, "193",
	     "counter 193", 16, F_CMOS, F(1, 1, "40193", NULL, 0, 2),
	     16, 8, "DIP-16", 16, l, 8, 6);

	/* The relabelled 74LS174, now named: in {1,3,4,6,9,11,13,14},
	 * out {2,5,7,10,12,15}. */
	mk_letters(l, 16, "IOIIOIOG", "VOIIOIOI");
	show("74LS174 (DIP-16)", K_PART, "174", "6X D flip-flop", 0,
	     F_LS, F(1, 1, "40174", NULL, 0, 0),
	     16, 8, "DIP-16", 16, l, 8, 6);

	/* The same 174 under a CMOS verdict: the CD40174B fold-in
	 * joins the name on one combined line. Same letters. */
	show("74HC174/CD40174, CMOS (DIP-16)", K_PART, "174",
	     "6X D flip-flop", 0, F_CMOS, F(1, 1, "40174", NULL, 0, 0),
	     16, 8, "DIP-16", 16, l, 8, 6);

	/* 74HC32, DIP-14 in the 16-socket: in {1,2,4,5,9,10,12,13},
	 * out {3,6,8,11}, GND pin 7, VCC pin 14. */
	mk_letters(l, 14, "IIOIIOGO", "VIIOII");
	show("74HC32 (DIP-14)", K_PART, "32", "4X OR gates", 0,
	     F_CMOS, F(1, 1, NULL, NULL, 0, 0),
	     14, 7, "DIP-14", 14, l, 8, 4);

	/* 74HC125 (DIP-14): the entry whose function row was
	 * reported as "??" on the bench — the label needs the
	 * abbreviation pass (BUFFER -> BUF) to land on exactly
	 * 21 chars. Letters are the entry's declared pattern,
	 * the same quad layout as the 32. */
	show("74HC125 (DIP-14)", K_BUF125, "125",
	     "tri-state buffer, OE low", 0, F_CMOS,
	     F(1, 1, NULL, NULL, 0, 0), 14, 7,
	     "DIP-14", 14, l, 8, 4);

	/* CD4011/4093 twin (CMOS verdict): a Schmitt-split CD
	 * entry — the note row sits between the function and
	 * package rows. Same quad NAND pattern as the 32. */
	show("CD4011/4093 twin, CMOS (DIP-14)", K_CD, "4011",
	     "4X NAND gates", 0, F_CMOS, F(0, 1, NULL, "4093", 1, 0),
	     14, 7, "DIP-14", 14,
	     l, 8, 4);

	/* The 00/132 NAND twin, CMOS and LS verdicts. Same pin
	 * pattern as the 74HC32 above. */
	show("NAND twin 00/132, CMOS (DIP-14)", K_NAND_TWIN, "00",
	     "NAND (00/132)", 0, F_CMOS, F(1, 1, NULL, NULL, 0, 0),
	     14, 7, "DIP-14", 14, l, 8, 4);
	show("NAND twin 00/132, LS (DIP-14)", K_NAND_TWIN, "00",
	     "NAND (00/132)", 0, F_LS, F(1, 1, NULL, NULL, 0, 0),
	     14, 7, "DIP-14", 14, l, 8, 4);

	/* The hex-inverter union, CMOS verdict (two compact
	 * family rows), LS verdict (one row) and indeterminate
	 * verdict (the same two-row split, bare numbers): in
	 * {1,3,5,9,11,13}, out {2,4,6,8,10,12} on the DIP-14
	 * seat. */
	mk_letters(l, 14, "IOIOIOGO", "VIOIOI");
	show("hex inverter union, CMOS (DIP-14)", K_INV, "04",
	     "6X inverter", 0, F_CMOS, F(1, 1, NULL, NULL, 0, 0),
	     14, 7, "DIP-14", 14, l, 6, 6);
	show("hex inverter union, LS (DIP-14)", K_INV, "04",
	     "6X inverter", 0, F_LS, F(1, 1, NULL, NULL, 0, 0),
	     14, 7, "DIP-14", 14, l, 6, 6);
	show("hex inverter union, indeterminate (DIP-14)", K_INV,
	     "04", "6X inverter", 0, F_INDET,
	     F(1, 1, NULL, NULL, 0, 0), 14, 7, "DIP-14", 14,
	     l, 6, 6);

	/* 74HC139 / CD4556B: a two-family pair under a CMOS
	 * verdict — one combined name line. in {1,2,3,13,14,15},
	 * out {4,5,6,7,9,10,11,12}. */
	mk_letters(l, 16, "IIIOOOOG", "VIIIOOOO");
	show("139 / CD4556B, CMOS (DIP-16)", K_PART, "139",
	     "2X 2-to-4 decoder", 0, F_CMOS,
	     F(1, 1, "4556", NULL, 0, 0), 16, 8,
	     "DIP-16", 16, l, 6, 8);

	/* 74HC73 on the rotated seat (pin 1 at T7): the drawing
	 * stays in DUT pin order; the package row replaces the
	 * old MAP line. in {1,2,3,5,6,7,10,14}, out {8,9,12,13},
	 * VCC pin 4, GND pin 11. */
	mk_letters(l, 14, "IIIVIIIO", "IOOGIO");
	show("74HC73 (DIP-14, rotated seat)", K_PART, "73",
	     "2X JK flip-flop", 0, F_CMOS, F(1, 1, NULL, NULL, 0, 0),
	     4, 11, "DIP-14", 14, l, 8, 4);

	/* 74HC165: the two-digit input count — the header's
	 * worst case. in {1,2,3,4,5,6,10,11,12,13,14,15},
	 * out {7,9}. */
	mk_letters(l, 16, "IIIIIIOG", "VIIIIIIO");
	show("74HC165 (DIP-16)", K_PART, "165", "PISO shift register", 0,
	     F_CMOS, F(1, 1, NULL, NULL, 0, 0),
	     16, 8, "DIP-16", 16, l, 12, 2);

	/* An unknown CMOS part: fingerprinted, no library entry
	 * and no possible match — the family leads the fingerprint
	 * skeleton. in {3,5,9,10,11,13,14,15}, out {1,2,4,6,7,12}. */
	mk_letters(l, 16, "OOIOIOOG", "VIIIOIII");
	show_fingerprint("unknown part fingerprint (DIP-16)", "CMOS",
	                 16, 8, "DIP-16", 16, l, 8, 6);

	/* CD4046B possible match, on the classification the
	 * hardware actually produces: the stable signature is
	 * outputs {1,2,4} and inputs {3,5,9,10,14}, and pin 13
	 * — a tri-state output sitting Hi-Z under the probe —
	 * classifies INPUT (its letter below) while the release
	 * test flags it output-like; that combination earns the
	 * possible screen instead of the plain fingerprint. The
	 * semi-driven R/C pins 6/7/12 read as outputs here, 11
	 * and the Zener pin 15 as inputs — all don't-care. */
	mk_letters(l, 16, "OOIOIOOG", "VIIIOIII");
	printf("== possible CD4046B (DIP-16) ==\n");
	ui_result("POSSIBLE CD4046B", "PLL -FINGERPRINT ONLY", NULL,
	          NULL, 16, 8, "DIP-16", 16, l, 8, 6);
	putchar('\n');

	/* No power: unknown map, nothing classified, no family. */
	printf("== NO MATCH, no power ==\n");
	ui_result(NULL, NULL, NULL, NULL, -1, -1, NULL, 0, NULL, 0, 0);
	putchar('\n');

	return 0;
}
