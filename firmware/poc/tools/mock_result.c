/*
 * mock_result.c — host mock-ups of the OLED result screen.
 *
 * Compiles master/oled.h with UI_HOST_TEST: the I2C driver is
 * compiled out and "drawing" prints the 8 text lines to stdout,
 * so the result-screen layout (which is pure text) can be
 * eyeballed and diffed without hardware. The letter arrays
 * below are the Stage-3 classifications from real bench runs,
 * in socket-contact order (index 1..16), exactly as main.c's
 * ui_letters() builds them.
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

/* bottom: contacts 1..8 left-to-right; top: contacts 16..9
 * left-to-right (the order the screen's top row reads). */
static void mk_letters(char letters[17], const char *bottom8,
                       const char *top8)
{
	letters[0] = 0;
	for (int i = 0; i < 8; i++) letters[1 + i] = bottom8[i];
	for (int i = 0; i < 8; i++) letters[16 - i] = top8[i];
}

static void show(const char *title, const char *name,
                 const char *fam, const char *map,
                 const char *letters, int n_in, int n_out)
{
	printf("== %s ==\n", title);
	ui_result(name, fam, map, letters, n_in, n_out);
	putchar('\n');
}

int main(void)
{
	char l[17];

	/* 74HC32, DIP-14 in the 16-socket: in {1,2,4,5,9,10,12,13},
	 * out {3,6,8,11}, GND pin 7, VCC pin 14. */
	mk_letters(l, "IIOIIOG-", "VIIOIIO-");
	show("74HC32 (DIP-14)", "74HC-class 32 (OR)", "CMOS",
	     "STD DIP-14", l, 8, 4);

	/* The founding fake: a CMOS 193 under a 74LS191 marking.
	 * in {1,4,5,9,10,11,14,15}, out {2,3,6,7,12,13}. */
	mk_letters(l, "IOOIIOOG", "VIIOOIII");
	show("founding fake 193 (DIP-16)",
	     "74HC-class 193 (CMOS; HC not confirmed)", "CMOS",
	     "STD DIP-16", l, 8, 6);

	/* The relabelled 74LS174, now named: in {1,3,4,6,9,11,13,14},
	 * out {2,5,7,10,12,15}. */
	mk_letters(l, "IOIIOIOG", "VOIIOIOI");
	show("74LS174 (DIP-16)", "74LS174", "LS", "STD DIP-16",
	     l, 8, 6);

	/* CD4046: fingerprinted, no library entry — NO MATCH.
	 * in {3,5,9,10,11,13,14,15}, out {1,2,4,6,7,12}. */
	mk_letters(l, "OOIOIOOG", "VIIIOIII");
	show("CD4046 fingerprint (DIP-16)", NULL, "CMOS",
	     "STD DIP-16", l, 8, 6);

	/* Hex inverter with the OLED two-line short name. */
	mk_letters(l, "IOIOIOG-", "VIOIOIO-");
	show("hex inverter, CMOS (DIP-14)",
	     "HEX INVERTER\n04/14/40106/4069/4584", "CMOS",
	     "STD DIP-14", l, 6, 6);

	/* Quad NAND twin: the console name needs 3 lines, so the
	 * info line gives way — the map still shows the package. */
	mk_letters(l, "IIOIIOG-", "VIIOIIO-");
	show("quad NAND twin (DIP-14)",
	     "74HC-class 00 / 132 (NAND; Schmitt split not available)",
	     "CMOS", "STD DIP-14", l, 8, 4);

	/* No power: unknown map, nothing classified. */
	show("NO MATCH, no power", NULL, "INDET", "NONE", NULL, 0, 0);

	return 0;
}
