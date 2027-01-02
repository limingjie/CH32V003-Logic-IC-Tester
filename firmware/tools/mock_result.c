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
 * from (kind, base, label, family, modulus, facts) — kind is
 * main.c's EK_* value, family its FAM_* value (1 = LS,
 * 2 = CMOS, 0 = indeterminate), facts the entry's audited
 * name facts — exactly as main.c composes them.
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

static void show(const char *title, int kind, const char *base,
                 const char *label, int modulus, int fam,
                 const ui_facts_t *f,
                 int vcc_pin, int gnd_pin, const char *pkg, int span,
                 const char *letters, int n_in, int n_out)
{
	char name[128], func[64], note[24];
	ui_screen_v4(kind, base, label, fam, modulus, f,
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
#define K_INV       6
#define K_PART      9
#define K_CD       10
/* main.c FAM_* values */
#define F_LS   1
#define F_CMOS 2

/* Name facts (ui_facts_t), as lib_get() unpacks them from
 * S4_NFLG / S4_TSTRS for these entries. */
static const ui_facts_t F_STD  = { 1, 1, 0, 0, 0, 0, NULL, NULL };
static const ui_facts_t F_193  = { 1, 1, 1, 0, 0, 2, "40193", NULL };
static const ui_facts_t F_174  = { 1, 1, 1, 0, 0, 0, "40174", NULL };
static const ui_facts_t F_139  = { 1, 1, 1, 0, 0, 0, "4556", NULL };
static const ui_facts_t F_4011 = { 0, 1, 0, 1, 1, 0, NULL, "4093" };

int main(void)
{
	char l[17];

	/* 74HC175 identified (CMOS verdict): in {1,4,5,9,12,13},
	 * out {2,3,6,7,10,11,14,15} (Q and Q-bar). */
	mk_letters(l, 16, "IOOIIOOG", "VOOIIOOI");
	show("74HC175 (DIP-16)", K_PART, "175", "4X D flip-flop", 0,
	     F_CMOS, &F_STD, 16, 8, "DIP-16", 16, l, 6, 8);

	/* The founding fake: a CMOS 193 under a 74LS191 marking.
	 * in {1,4,5,9,10,11,14,15}, out {2,3,6,7,12,13}. */
	mk_letters(l, 16, "IOOIIOOG", "VIIOOIII");
	show("founding fake 193 (DIP-16)", K_COUNTER, "193",
	     "counter 193", 16, F_CMOS, &F_193, 16, 8, "DIP-16", 16, l, 8, 6);

	/* The relabelled 74LS174, now named: in {1,3,4,6,9,11,13,14},
	 * out {2,5,7,10,12,15}. */
	mk_letters(l, 16, "IOIIOIOG", "VOIIOIOI");
	show("74LS174 (DIP-16)", K_PART, "174", "6X D flip-flop", 0,
	     F_LS, &F_174, 16, 8, "DIP-16", 16, l, 8, 6);

	/* The same 174 under a CMOS verdict: the CD40174B fold-in
	 * joins the name on one combined line. Same letters. */
	show("74HC174/CD40174, CMOS (DIP-16)", K_PART, "174",
	     "6X D flip-flop", 0, F_CMOS, &F_174, 16, 8, "DIP-16", 16, l, 8, 6);

	/* 74HC32, DIP-14 in the 16-socket: in {1,2,4,5,9,10,12,13},
	 * out {3,6,8,11}, GND pin 7, VCC pin 14. */
	mk_letters(l, 14, "IIOIIOGO", "VIIOII");
	show("74HC32 (DIP-14)", K_PART, "32", "OR", 0,
	     F_CMOS, &F_STD, 14, 7, "DIP-14", 14, l, 8, 4);

	/* The 00/132 NAND twin, CMOS and LS verdicts. Same pin
	 * pattern as the 74HC32 above. */
	show("NAND twin 00/132, CMOS (DIP-14)", K_NAND_TWIN, "00",
	     "NAND (00/132)", 0, F_CMOS, &F_STD, 14, 7, "DIP-14", 14, l, 8, 4);
	show("NAND twin 00/132, LS (DIP-14)", K_NAND_TWIN, "00",
	     "NAND (00/132)", 0, F_LS, &F_STD, 14, 7, "DIP-14", 14, l, 8, 4);

	/* The CD4011B / CD4093B twin: the pair splits on Schmitt,
	 * so the note row follows the function in both verdicts
	 * (the LS verdict is the conflict form — a CD number has
	 * no TTL version). in {1,2,5,6,8,9,12,13},
	 * out {3,4,10,11} on the CD DIP-14 layout. */
	mk_letters(l, 14, "IIOOIIGI", "VIIOOI");
	show("CD4011/4093, CMOS (DIP-14)", K_CD, "4011",
	     "4X NAND gates", 0, F_CMOS, &F_4011, 14, 7, "DIP-14", 14, l, 8, 4);
	show("CD4011/4093, LS verdict (DIP-14)", K_CD, "4011",
	     "4X NAND gates", 0, F_LS, &F_4011, 14, 7, "DIP-14", 14, l, 8, 4);

	/* The hex-inverter union, CMOS verdict (two compact
	 * family rows) and LS verdict (one row): in {1,3,5,9,11,13},
	 * out {2,4,6,8,10,12} on the DIP-14 seat. */
	mk_letters(l, 14, "IOIOIOGO", "VIOIOI");
	show("hex inverter union, CMOS (DIP-14)", K_INV, "04",
	     "6X inverter", 0, F_CMOS, &F_STD, 14, 7, "DIP-14", 14, l, 6, 6);
	show("hex inverter union, LS (DIP-14)", K_INV, "04",
	     "6X inverter", 0, F_LS, &F_STD, 14, 7, "DIP-14", 14, l, 6, 6);

	/* 74HC139 / CD4556B: a two-family pair under a CMOS
	 * verdict — one combined name line. in {1,2,3,13,14,15},
	 * out {4,5,6,7,9,10,11,12}. */
	mk_letters(l, 16, "IIIOOOOG", "VIIIOOOO");
	show("139 / CD4556B, CMOS (DIP-16)", K_PART, "139",
	     "2X 2-to-4 decoder /4556", 0, F_CMOS, &F_139, 16, 8,
	     "DIP-16", 16, l, 6, 8);

	/* 74HC73 on the rotated seat (pin 1 at T7): the drawing
	 * stays in DUT pin order; the package row replaces the
	 * old MAP line. in {1,2,3,5,6,7,10,14}, out {8,9,12,13},
	 * VCC pin 4, GND pin 11. */
	mk_letters(l, 14, "IIIVIIIO", "IOOGIO");
	show("74HC73 (DIP-14, rotated seat)", K_PART, "73",
	     "2X JK flip-flop", 0, F_CMOS, &F_STD, 4, 11, "DIP-14", 14, l, 8, 4);

	/* 74HC165: the two-digit input count — the header's
	 * worst case. in {1,2,3,4,5,6,10,11,12,13,14,15},
	 * out {7,9}. */
	mk_letters(l, 16, "IIIIIIOG", "VIIIIIIO");
	show("74HC165 (DIP-16)", K_PART, "165", "PISO shift register", 0,
	     F_CMOS, &F_STD, 16, 8, "DIP-16", 16, l, 12, 2);

	/* An unknown CMOS part: fingerprinted, no library entry
	 * and no possible match — the family leads the fingerprint
	 * skeleton. in {3,5,9,10,11,13,14,15}, out {1,2,4,6,7,12}. */
	mk_letters(l, 16, "OOIOIOOG", "VIIIOIII");
	show_fingerprint("unknown part fingerprint (DIP-16)", "CMOS",
	                 16, 8, "DIP-16", 16, l, 8, 6);

	/* CD4046B possible match: the stable signature (outputs
	 * {1,2,4,13}, inputs {3,5,9,10,14}; the semi-driven R/C
	 * pins 6/7/12 read as outputs here, 11 and the Zener pin
	 * 15 as inputs — all don't-care) earns the possible
	 * screen instead of the plain fingerprint. */
	mk_letters(l, 16, "OOIOIOOG", "VIIOOIII");
	printf("== possible CD4046B (DIP-16) ==\n");
	ui_result("POSSIBLE CD4046B", "PLL -FINGERPRINT ONLY", NULL, NULL,
	          16, 8, "DIP-16", 16, l, 7, 7);
	putchar('\n');

	/* Empty socket: the census populated nothing at all,
	 * so the no-power ending says so in its own words. */
	printf("== NO CHIP (empty socket) ==\n");
	ui_result_nopower("NO CHIP INSERTED", "SOCKET EMPTY", NULL, NULL,
	                  "INSERT CHIP", "PRESS BUTTON TO TEST");
	putchar('\n');

	/* Chip present, no power map: contacts populated on a
	 * DIP-16 span but no map matched — the screen carries
	 * the two census facts (span, populated count) and no
	 * family claim (Stage 2 never ran). The widest count
	 * line, "16 CONTACTS POPULATED", is exactly 21 chars. */
	printf("== CHIP PRESENT, no power map (DIP-16) ==\n");
	ui_result_nopower("CHIP PRESENT", "NO POWER MAP FOUND", "DIP-16",
	                  "16 CONTACTS POPULATED",
	                  "CHECK SEATING / TYPE", NULL);
	putchar('\n');

	/* Mis-seated 73/77/78: the census found its power pair
	 * (VCC contact 4, GND contact 13) in the standard seat,
	 * so the ending names the reseat instead of failing. */
	printf("== RESEAT 73/77/78 (pin 1 at T7) ==\n");
	ui_result_nopower("RESEAT: PIN 1 AT T7", "73/77/78 TYPE",
	                  NULL, NULL,
	                  "NO POWER APPLIED", "CHECK SEATING / TYPE");
	putchar('\n');

	/* Mis-seated 90/92/93: power pair VCC contact 5,
	 * GND contact 12 in the standard seat. */
	printf("== RESEAT 90/92/93 (pin 1 at T8) ==\n");
	ui_result_nopower("RESEAT: PIN 1 AT T8", "90/92/93 TYPE",
	                  NULL, NULL,
	                  "NO POWER APPLIED", "CHECK SEATING / TYPE");
	putchar('\n');

	return 0;
}
