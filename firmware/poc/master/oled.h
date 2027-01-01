/*
 * oled.h — OLED screens for the POC master (Phase 3).
 *
 * Included by main.c only in the product build: the DEBUG
 * build (`make DEBUG=1` — the Makefile's one definition)
 * compiles this header, and all OLED code with it, out and
 * keeps the SWIO console. This build follows FIRMWARE-PLAN
 * Rev 8 §4:
 * SSD1306 128x64 on U1's hardware I2C (PC1 = SDA, PC2 = SCL),
 * 100 kHz (CTLR2 FREQ = 48, CKCFGR CCR = 240 at 48 MHz APB1),
 * page-mode rendering (one 128-byte page buffer — a framebuffer
 * would cost half the RAM), 5x7 font, 21x8 characters. The
 * SSD1315 modules the owner also has are SSD1306-command-
 * compatible, so this one command set serves both.
 *
 * What it does to the firmware's output: there is NO printf
 * in this build (the plan's product has no console). main.c's
 * printf calls are macro-discarded here, so the
 * ~4.5 KB of debug strings are never linked; snprintf stays
 * (name composition writes to RAM buffers). The screens are
 * the plan's: a boot splash, a progress screen fed by
 * ui_note() calls at the stage boundaries with a progress
 * bar on its bottom row, a fault screen (ui_fault), and the
 * RESULT screen (ui_result) that ends a scan. Text is
 * upper-case folded (font: ASCII 0x20..0x5F).
 *
 * Owner's density rule: pack each screen, but a test RESULT
 * fits entirely on ONE screen — no scrolling. ui_result()
 * guarantees it: the name wraps to at most 2 lines (the few
 * names that need 3 get compact two-line OLED forms in
 * main.c), a function/detail line, a header with the power
 * pins and the in/out counts, the map name, and — anchored
 * to the bottom three pages — the IC drawing: the part at
 * its real pin count inside a drawn shell. The text layout
 * runs on the host (tools/mock_result.c, UI_HOST_TEST) and
 * prints mock-ups; the drawing bands are pixel work there
 * and ASCII art in the mock-ups.
 *
 * Failure behaviour: a missing or dead OLED must never break
 * the tester — every I2C wait is bounded, errors latch
 * oled_dead, and all drawing becomes a no-op.
 */
#ifndef OLED_H
#define OLED_H

#include <stdarg.h>
#include <string.h>

/* No printf in this build: every printf call in main.c is
 * discarded (arguments unevaluated — the firmware's printf
 * arguments are side-effect-free values and literals), so the
 * debug strings and ch32fun's weak printf are never linked.
 * main.c's own printf prototype is declared only under
 * DEBUG for the same reason. */
#define printf(...) ((void)0)

/* ch32fun's snprintf (weak; stays in this variant — only the
 * console printf is replaced). Declared here because this
 * header is included before main.c's own prototype. Under
 * UI_HOST_TEST the host's <stdio.h> already declares it, with
 * an incompatible prototype, so the declaration is skipped. */
#ifndef UI_HOST_TEST
int snprintf(char *buffer, unsigned int buffer_len,
             const char *format, ...);
#endif

/* ------------------------------------------------------------------ */
/* Font: 5x7, column bytes (bit 0 = top pixel), ASCII 0x20..0x5F,     */
/* plus — beyond the ASCII range, the owner's custom glyphs — the     */
/* 3x5 mini digits (entries 64..73 = '0'..'9', three used columns,    */
/* bits 0..4) that draw the pin numbers inside the result screen's    */
/* IC shell, where a full 5x7 digit cannot fit.                       */

static const uint8_t UI_FONT[74][5] = {
	{0x00, 0x00, 0x00, 0x00, 0x00}, /*   */
	{0x00, 0x00, 0x5F, 0x00, 0x00}, /* ! */
	{0x00, 0x03, 0x00, 0x03, 0x00}, /* " */
	{0x14, 0x7F, 0x14, 0x7F, 0x14}, /* # */
	{0x24, 0x2A, 0x7F, 0x2A, 0x12}, /* $ */
	{0x63, 0x13, 0x08, 0x66, 0x61}, /* % */
	{0x36, 0x49, 0x55, 0x22, 0x50}, /* & */
	{0x00, 0x04, 0x03, 0x00, 0x00}, /* ' */
	{0x00, 0x1C, 0x22, 0x41, 0x00}, /* ( */
	{0x00, 0x41, 0x22, 0x1C, 0x00}, /* ) */
	{0x2A, 0x1C, 0x3E, 0x1C, 0x08}, /* * */
	{0x00, 0x08, 0x3E, 0x08, 0x00}, /* + */
	{0x40, 0x30, 0x00, 0x00, 0x00}, /* , */
	{0x00, 0x08, 0x08, 0x08, 0x00}, /* - */
	{0x00, 0x60, 0x00, 0x00, 0x00}, /* . */
	{0x60, 0x10, 0x08, 0x04, 0x03}, /* / */
	{0x3E, 0x49, 0x45, 0x43, 0x3E}, /* 0 */
	{0x00, 0x42, 0x7F, 0x40, 0x00}, /* 1 */
	{0x42, 0x61, 0x51, 0x49, 0x46}, /* 2 */
	{0x22, 0x41, 0x49, 0x49, 0x36}, /* 3 */
	{0x18, 0x14, 0x12, 0x7F, 0x10}, /* 4 */
	{0x27, 0x45, 0x45, 0x45, 0x39}, /* 5 */
	{0x3E, 0x49, 0x49, 0x49, 0x30}, /* 6 */
	{0x01, 0x01, 0x79, 0x05, 0x03}, /* 7 */
	{0x36, 0x49, 0x49, 0x49, 0x36}, /* 8 */
	{0x06, 0x49, 0x49, 0x49, 0x3E}, /* 9 */
	{0x00, 0x36, 0x00, 0x00, 0x00}, /* : */
	{0x40, 0x36, 0x00, 0x00, 0x00}, /* ; */
	{0x08, 0x14, 0x22, 0x41, 0x00}, /* < */
	{0x14, 0x14, 0x14, 0x14, 0x14}, /* = */
	{0x00, 0x41, 0x22, 0x14, 0x08}, /* > */
	{0x02, 0x01, 0x51, 0x09, 0x06}, /* ? */
	{0x1E, 0x61, 0x6D, 0x65, 0x2E}, /* @ */
	{0x7E, 0x09, 0x09, 0x09, 0x7E}, /* A */
	{0x7F, 0x49, 0x49, 0x49, 0x36}, /* B */
	{0x3E, 0x41, 0x41, 0x41, 0x41}, /* C */
	{0x7F, 0x41, 0x41, 0x22, 0x1C}, /* D */
	{0x7F, 0x49, 0x49, 0x49, 0x41}, /* E */
	{0x7F, 0x09, 0x09, 0x09, 0x01}, /* F */
	{0x3E, 0x41, 0x49, 0x49, 0x39}, /* G */
	{0x7F, 0x08, 0x08, 0x08, 0x7F}, /* H */
	{0x00, 0x41, 0x7F, 0x41, 0x00}, /* I */
	{0x20, 0x40, 0x41, 0x3F, 0x01}, /* J */
	{0x7F, 0x08, 0x14, 0x22, 0x41}, /* K */
	{0x7F, 0x40, 0x40, 0x40, 0x40}, /* L */
	{0x7F, 0x02, 0x0C, 0x02, 0x7F}, /* M */
	{0x7F, 0x06, 0x08, 0x30, 0x7F}, /* N */
	{0x3E, 0x41, 0x41, 0x41, 0x3E}, /* O */
	{0x7F, 0x09, 0x09, 0x09, 0x06}, /* P */
	{0x3E, 0x41, 0x51, 0x21, 0x5E}, /* Q */
	{0x7F, 0x09, 0x19, 0x29, 0x46}, /* R */
	{0x46, 0x49, 0x49, 0x49, 0x31}, /* S */
	{0x01, 0x01, 0x7F, 0x01, 0x01}, /* T */
	{0x3F, 0x40, 0x40, 0x40, 0x3F}, /* U */
	{0x1F, 0x20, 0x40, 0x20, 0x1F}, /* V */
	{0x7F, 0x20, 0x18, 0x20, 0x7F}, /* W */
	{0x41, 0x22, 0x1C, 0x22, 0x41}, /* X */
	{0x01, 0x02, 0x7C, 0x02, 0x01}, /* Y */
	{0x61, 0x51, 0x49, 0x45, 0x43}, /* Z */
	{0x00, 0x7F, 0x41, 0x41, 0x00}, /* [ */
	{0x03, 0x04, 0x08, 0x10, 0x60}, /* \ */
	{0x00, 0x41, 0x41, 0x7F, 0x00}, /* ] */
	{0x00, 0x02, 0x01, 0x02, 0x00}, /* ^ */
	{0x40, 0x40, 0x40, 0x40, 0x40}, /* _ */
	/* Mini digits 0..9 (3x5, bits 0..4; columns 3..4 unused). */
	{0x1F, 0x11, 0x1F, 0x00, 0x00}, /* mini 0 */
	{0x12, 0x1F, 0x10, 0x00, 0x00}, /* mini 1 */
	{0x1D, 0x15, 0x17, 0x00, 0x00}, /* mini 2 */
	{0x11, 0x15, 0x1F, 0x00, 0x00}, /* mini 3 */
	{0x07, 0x04, 0x1F, 0x00, 0x00}, /* mini 4 */
	{0x17, 0x15, 0x1B, 0x00, 0x00}, /* mini 5 */
	{0x1F, 0x15, 0x1B, 0x00, 0x00}, /* mini 6 */
	{0x01, 0x0A, 0x07, 0x00, 0x00}, /* mini 7 */
	{0x1F, 0x15, 0x1F, 0x00, 0x00}, /* mini 8 */
	{0x17, 0x15, 0x1F, 0x00, 0x00}, /* mini 9 */
};

/* ------------------------------------------------------------------ */
/* SSD1306 over hardware I2C1 (PC1/PC2), polled, bounded waits.       */
/* The whole driver is compiled out under UI_HOST_TEST (the host      */
/* mock-ups in tools/mock_result.c): the screen-layout code below     */
/* is pure text and runs unchanged on the host.                       */

#define OLED_ADDR 0x3C

static int oled_dead;

#ifndef UI_HOST_TEST
static int i2c_wait(uint16_t mask)
{
	for (int i = 0; i < 20000; i++)
		if (I2C1->STAR1 & mask) return 0;
	return -1;
}

/* One transaction: control byte (0x00 cmd / 0x40 data) + payload. */
static int oled_tx(uint8_t ctrl, const uint8_t *buf, int len)
{
	if (oled_dead) return -1;
	I2C1->CTLR1 |= I2C_CTLR1_START;
	if (i2c_wait(I2C_STAR1_SB)) goto fail;
	I2C1->DATAR = (OLED_ADDR << 1);
	if (i2c_wait(I2C_STAR1_ADDR)) goto fail;
	(void)I2C1->STAR2; /* read clears ADDR */
	if (i2c_wait(I2C_STAR1_TXE)) goto fail;
	I2C1->DATAR = ctrl;
	for (int i = 0; i < len; i++) {
		if (i2c_wait(I2C_STAR1_TXE)) goto fail;
		I2C1->DATAR = buf[i];
	}
	if (i2c_wait(I2C_STAR1_BTF)) goto fail;
	I2C1->CTLR1 |= I2C_CTLR1_STOP;
	return 0;
fail:
	I2C1->CTLR1 |= I2C_CTLR1_STOP;
	oled_dead = 1;
	return -1;
}

static void oled_cmds(const uint8_t *cmds, int n)
{
	/* SSD1306 accepts a stream of commands under one control byte. */
	oled_tx(0x00, cmds, n);
}

static void oled_init(void)
{
	RCC->APB1PCENR |= RCC_APB1Periph_I2C1;
	funPinMode(PC1, GPIO_Speed_10MHz | GPIO_CNF_OUT_OD_AF);
	funPinMode(PC2, GPIO_Speed_10MHz | GPIO_CNF_OUT_OD_AF);
	I2C1->CTLR2 = 48;              /* FREQ: 48 MHz APB1 */
	I2C1->CKCFGR = 240;            /* CCR: 100 kHz standard mode */
	I2C1->CTLR1 = I2C_CTLR1_PE;
	static const uint8_t init_seq[] = {
		0xAE,             /* display off */
		0xD5, 0x80,       /* clock divide / osc */
		0xA8, 0x3F,       /* mux ratio 64 */
		0xD3, 0x00,       /* display offset 0 */
		0x40,             /* start line 0 */
		0x8D, 0x14,       /* charge pump on */
		0x20, 0x02,       /* page addressing mode (plan §4) */
		0xA1,             /* segment remap */
		0xC8,             /* COM scan descending */
		0xDA, 0x12,       /* COM pins config */
		0x81, 0xCF,       /* contrast */
		0xD9, 0xF1,       /* pre-charge */
		0xDB, 0x40,       /* VCOMH level */
		0xA4,             /* resume to RAM display */
		0xA6,             /* normal (not inverted) */
		0xAF,             /* display on */
	};
	oled_cmds(init_seq, (int)sizeof(init_seq));
}
#endif /* UI_HOST_TEST */

/* ------------------------------------------------------------------ */
/* Text screens: 8 lines x 21 chars, page-mode flush.                 */

#define UI_ROWS 8
#define UI_COLS 21

static char ui_lines[UI_ROWS][UI_COLS + 1];

/* ------------------------------------------------------------------ */
/* The result screen's IC drawing: three bands on pages 5..7,         */
/* anchored to the bottom of the screen, centred horizontally, the    */
/* body drawn at the part's real pin count (per-side 8 or 7 — a       */
/* DIP-14's empty socket positions do not appear at all):             */
/*   band 0 (page 5): top pin letters (DUT pins span..half+1) with    */
/*                    a lead tick in the band's bottom 2 pixels;      */
/*   band 1 (page 6): the shell — continuous top/bottom borders,      */
/*                    end caps, and the pin numbers 1..half inside    */
/*                    in the 3x5 mini digits (UI_FONT 64..73);        */
/*   band 2 (page 7): bottom pin letters (DUT pins 1..half) with a    */
/*                    lead tick in the band's top 2 pixels.           */
/* ui_draw_top/bot hold the per-pin letters in DUT pin order.         */

#define UI_DRAW_PAGE0 5

static int  ui_draw_on;
static int  ui_draw_half;   /* pins per side: 8 or 7 */
static char ui_draw_top[8]; /* DUT pins span..half+1, left to right */
static char ui_draw_bot[8]; /* DUT pins 1..half, left to right */

#ifdef UI_HOST_TEST
/* Host mock-ups: "drawing" prints the screen to stdout so the
 * layout can be eyeballed and diffed without hardware
 * (tools/mock_result.c). Text pages are printed as |...|
 * lines; the IC drawing comes out as the prototype's five
 * ASCII rows (letters / ticks / shell / ticks / letters).
 * Page updates are no-ops. */
static void ui_draw_ascii(void)
{
	int half = ui_draw_half;
	int start = 9 - half; /* first letter column, 3-char pitch */
	char row[40];
	for (int r = 0; r < 5; r++) {
		memset(row, ' ', sizeof(row));
		int len;
		if (r == 0 || r == 4) {
			const char *letters = r == 0 ? ui_draw_top
			                             : ui_draw_bot;
			for (int i = 0; i < half; i++)
				row[start + 3 * i] = letters[i];
			len = start + 3 * (half - 1) + 1;
		} else if (r == 1 || r == 3) {
			for (int i = 0; i < half; i++)
				row[start + 3 * i] = '|';
			len = start + 3 * (half - 1) + 1;
		} else {
			row[start - 1] = '[';
			for (int i = 0; i < half; i++)
				row[start + 3 * i] = (char)('1' + i);
			row[start + 3 * (half - 1) + 1] = ']';
			len = start + 3 * (half - 1) + 2;
		}
		row[len] = 0;
		puts(row);
	}
}

static void ui_draw(void)
{
	if (ui_draw_on) {
		for (int r = 0; r < UI_DRAW_PAGE0; r++) {
			putchar('|');
			fwrite(ui_lines[r], 1, UI_COLS, stdout);
			fputs("|\n", stdout);
		}
		ui_draw_ascii();
		return;
	}
	for (int r = 0; r < UI_ROWS; r++) {
		putchar('|');
		fwrite(ui_lines[r], 1, UI_COLS, stdout);
		fputs("|\n", stdout);
	}
}

static void ui_draw_page(int page)
{
	(void)page;
}
#else
static uint8_t ui_page[128];

/* Pin-slot geometry: 14 px pitch, 5 px letters, the drawing
 * centred in the 128 px width. */
static int ui_slot_x(int i)
{
	int w = (ui_draw_half - 1) * 14 + 5;
	return (128 - w) / 2 + i * 14;
}

static void ui_send_page(int page)
{
	uint8_t setpage[3] = { (uint8_t)(0xB0 + page), 0x00, 0x10 };
	oled_cmds(setpage, 3);
	oled_tx(0x40, ui_page, 128);
}

static void ui_draw_band(int band)
{
	memset(ui_page, 0, sizeof(ui_page));
	int half = ui_draw_half;
	if (band == 1) {
		/* The shell: borders across the body width, end
		 * caps, and the pin numbers inside in the mini
		 * digits (their bits 0..4 shifted up one row, so
		 * they sit between the border rows 0 and 7). */
		int bl = ui_slot_x(0) + 2 - 8;
		int br = ui_slot_x(half - 1) + 2 + 8;
		for (int x = bl; x <= br; x++) ui_page[x] |= 0x81;
		for (int i = 0; i < half; i++) {
			const uint8_t *g = UI_FONT[64 + (i + 1)];
			int cx = ui_slot_x(i) + 2;
			for (int k = 0; k < 3; k++)
				ui_page[cx - 1 + k] |= (uint8_t)(g[k] << 1);
		}
		ui_page[bl] = 0xFF;
		ui_page[br] = 0xFF;
	} else {
		/* A letter band: 5x7 letters over the pin slots,
		 * plus the lead tick — bottom 2 pixels in the top
		 * band, top 2 pixels in the bottom band — at each
		 * pin's centre column, joining letter to shell. */
		const char *letters = band == 0 ? ui_draw_top
		                                : ui_draw_bot;
		uint8_t tick = band == 0 ? 0xC0 : 0x03;
		for (int i = 0; i < half; i++) {
			char ch = letters[i];
			if (ch >= 'a' && ch <= 'z') ch = (char)(ch - 'a' + 'A');
			const uint8_t *g = UI_FONT[(ch >= 0x20 && ch <= 0x5F)
			                           ? ch - 0x20 : '?' - 0x20];
			int x = ui_slot_x(i);
			for (int k = 0; k < 5; k++) ui_page[x + k] = g[k];
			ui_page[x + 2] |= tick;
		}
	}
	ui_send_page(UI_DRAW_PAGE0 + band);
}

static void ui_draw_page(int page)
{
	if (oled_dead) return;
	if (ui_draw_on && page >= UI_DRAW_PAGE0) {
		ui_draw_band(page - UI_DRAW_PAGE0);
		return;
	}
	int x = 0;
	for (int c = 0; c < UI_COLS; c++) {
		char ch = ui_lines[page][c];
		if (ch >= 'a' && ch <= 'z') ch = (char)(ch - 'a' + 'A');
		const uint8_t *g = UI_FONT[(ch >= 0x20 && ch <= 0x5F)
		                           ? ch - 0x20 : '?' - 0x20];
		for (int k = 0; k < 5; k++) ui_page[x++] = g[k];
		ui_page[x++] = 0;
	}
	while (x < 128) ui_page[x++] = 0;
	ui_send_page(page);
}

static void ui_draw(void)
{
	for (int page = 0; page < UI_ROWS; page++) {
		ui_draw_page(page);
		if (oled_dead) return;
	}
}
#endif /* UI_HOST_TEST */

static void ui_set_line(int row, const char *text)
{
	int i = 0;
	for (; i < UI_COLS && text[i]; i++) ui_lines[row][i] = text[i];
	for (; i < UI_COLS; i++) ui_lines[row][i] = ' ';
	ui_lines[row][UI_COLS] = 0;
}

static void ui_clear(void)
{
	for (int r = 0; r < UI_ROWS; r++) ui_set_line(r, "");
	ui_draw_on = 0;
}

/* ------------------------------------------------------------------ */
/* Progress screen: stage notes appended by ui_note() at the stage    */
/* boundaries in main.c, in rows 1..6. Row 7 is the progress bar      */
/* (below). Redrawn per note (a scan has ~5 notes, so I2C traffic     */
/* stays trivial next to the bus protocol's 500 ms watchdog). After   */
/* a result/fault screen, notes stop redrawing until the next scan    */
/* starts.                                                            */

static int ui_result_shown;
static int ui_notes;
static int ui_wrap_name(const char *name, int first_row, int max_lines);
static void ui_bar_set(int done, int total);

static void ui_scan_start(void)
{
	ui_result_shown = 0;
	ui_notes = 0;
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
	ui_bar_set(0, 1);
}

static void ui_note(const char *text)
{
	if (ui_result_shown) return;
	if (ui_notes >= UI_ROWS - 2) {
		for (int r = 1; r < UI_ROWS - 2; r++)
			memcpy(ui_lines[r], ui_lines[r + 1], UI_COLS + 1);
		ui_set_line(UI_ROWS - 2, "");
	} else {
		ui_notes++;
	}
	ui_set_line(ui_notes, text);
	ui_draw();
}

/* ------------------------------------------------------------------ */
/* Progress bar: the bottom row of the progress screen,               */
/* "[#####-----]" — 19 cells between the brackets, exactly one line.   */
/* Stage 0 is the long, frozen-looking stage, so the bar advances     */
/* once per return contact there and once per later stage boundary    */
/* (main.c counts 20 units over a whole scan). ui_progress()          */
/* rewrites only the bar's page, keeping each update to one 128-byte  */
/* I2C transfer.                                                      */

#define UI_BAR_ROW (UI_ROWS - 1)

static void ui_bar_set(int done, int total)
{
	char line[UI_COLS + 1];
	int cells = UI_COLS - 2;
	int filled = total > 0 ? (done * cells) / total : 0;
	if (filled > cells) filled = cells;
	if (filled < 0) filled = 0;
	line[0] = '[';
	for (int i = 0; i < cells; i++)
		line[1 + i] = i < filled ? '#' : '-';
	line[UI_COLS - 1] = ']';
	line[UI_COLS] = 0;
	ui_set_line(UI_BAR_ROW, line);
}

static void ui_progress(int done, int total)
{
	if (ui_result_shown) return;
	ui_bar_set(done, total);
	ui_draw_page(UI_BAR_ROW);
}

static void ui_fault(const char *msg)
{
	ui_clear();
	ui_set_line(0, "FAULT - POWER OFF");
	ui_wrap_name(msg, 2, 3);
	ui_result_shown = 1;
	ui_draw();
}

static void ui_splash(void)
{
	/* Capability, not connections (owner, screen redesign):
	 * what the tester can test, not how the screen is wired.
	 * The ten natural lines (two of them blank) fit the 8-row
	 * screen by dropping the blanks. */
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
	ui_set_line(1, "LITE-16 AUTO-ID");
	ui_set_line(2, "TESTS 74HC / 74LS");
	ui_set_line(3, "AND CD4000 LOGIC");
	ui_set_line(4, "DIP-14 AND DIP-16");
	ui_set_line(5, "89 TESTS - 97 PARTS");
	ui_set_line(6, "INSERT CHIP, PRESS");
	ui_set_line(7, "THE TEST BUTTON");
	ui_draw();
}

/* ------------------------------------------------------------------ */
/* Result screen v3 — the whole verdict on ONE screen, never          */
/* scrolled (the owner's approved prototype):                         */
/*   name       part name, word-wrapped, at most 2 lines. The few     */
/*              names that wrap to 3 (nine of the 267 family          */
/*              combinations, audited) get compact two-line OLED      */
/*              forms in main.c instead; the console keeps the        */
/*              full names. With no name (fingerprint only),          */
/*              line 1 is "NO LIBRARY MATCH" and line 2 carries       */
/*              the family: "FINGERPRINT: <family>".                  */
/*   function   one detail line: "MODULUS <n> CONFIRMED" for a        */
/*              counter run that recorded a modulus, else the         */
/*              entry's label (see ui_func_line).                     */
/*   header     "VCC16 GND8 8IN 6OUT" — colon-free and uniform, so    */
/*              two-digit counts need no fallback: the worst case     */
/*              "VCC16 GND8 12IN 11OUT" is exactly 21 chars. With     */
/*              no map applied the pins show as "--" and the          */
/*              counts are omitted.                                   */
/*   map line   "MAP: STANDARD DIP-16" — the applied map's name.      */
/*   drawing    the IC drawing (pages 5..7, bottom-anchored): the     */
/*              part in its shell at its real pin count, letters      */
/*              per DUT pin — V = VCC, G = GND, I = input,            */
/*              O = output, X = NC. Spare rows above the drawing      */
/*              stay blank. With no power (letters == NULL)           */
/*              there is no classification to draw: the header is     */
/*              followed by the no-power advisory lines instead.      */

static int ui_wrap_name(const char *name, int first_row, int max_lines)
{
	/* Greedy word wrap into at most max_lines lines of
	 * UI_COLS; a '\n' in the name forces a line break (the
	 * two-line OLED short names use it). Returns the row
	 * after the last line written. */
	int row = first_row;
	const char *p = name;
	while (*p && row < first_row + max_lines) {
		while (*p == ' ') p++;
		if (!*p) break;
		char line[UI_COLS + 1];
		int n = 0;
		while (*p && *p != '\n') {
			while (*p == ' ') p++;
			if (!*p || *p == '\n') break;
			const char *w = p;
			int wl = 0;
			while (w[wl] && w[wl] != ' ' && w[wl] != '\n') wl++;
			if (n > 0 && n + 1 + wl > UI_COLS) break;
			if (n > 0) line[n++] = ' ';
			if (wl > UI_COLS - n) wl = UI_COLS - n; /* lone long word: cut */
			memcpy(line + n, w, wl);
			n += wl;
			p = w + wl;
		}
		if (*p == '\n') p++;
		line[n] = 0;
		ui_set_line(row++, line);
	}
	return row;
}

/* ------------------------------------------------------------------ */
/* The function/detail line (OLED only — the console prints the       */
/* full label in its Candidate/Identified lines and never needs       */
/* this). Two sources:                                                */
/*   - a run that recorded a modulus (the COUNT step sets it when     */
/*     the wrap is observed): "MODULUS <n> CONFIRMED";                */
/*   - otherwise the entry's label, uppercased. A label longer than   */
/*     the 21-char line is shortened by this abbreviation pass,       */
/*     applied in order, stopping as soon as the line fits:           */
/*       BUFFER -> BUF, COUNTER -> CTR, DECODER -> DEC,               */
/*       EXPANDABLE -> EXP, then ", " -> ",", then HIGH -> HI.        */
/*     The pass runs ONLY in this OLED compose path; the console      */
/*     always sees the full labels.                                   */

static void ui_replace_all(char *s, const char *from, const char *to)
{
	size_t fl = strlen(from), tl = strlen(to);
	char *p = s;
	while ((p = strstr(p, from)) != NULL) {
		memmove(p + tl, p + fl, strlen(p + fl) + 1);
		memcpy(p, to, tl);
		p += tl;
	}
}

static void ui_func_line(const char *label, int modulus,
                         char *out, unsigned n)
{
	if (modulus) {
		snprintf(out, n, "MODULUS %d CONFIRMED", modulus);
		return;
	}
	unsigned i = 0;
	for (; i + 1 < n && label[i]; i++) {
		char ch = label[i];
		out[i] = (ch >= 'a' && ch <= 'z') ? (char)(ch - 'a' + 'A')
		                                  : ch;
	}
	out[i] = 0;
	static const char *const rules[][2] = {
		{ "BUFFER", "BUF" }, { "COUNTER", "CTR" },
		{ "DECODER", "DEC" }, { "EXPANDABLE", "EXP" },
		{ ", ", "," }, { "HIGH", "HI" },
	};
	for (unsigned r = 0; r < sizeof(rules) / sizeof(rules[0]); r++) {
		if (strlen(out) <= UI_COLS) break;
		ui_replace_all(out, rules[r][0], rules[r][1]);
	}
}

static void ui_result(const char *name, const char *func_line,
                      const char *fam_line, int vcc_pin, int gnd_pin,
                      const char *map_name, int span,
                      const char *letters, int n_in, int n_out)
{
	ui_clear();
	int row;
	if (name) {
		row = ui_wrap_name(name, 0, 2);
		if (func_line) ui_set_line(row++, func_line);
	} else {
		ui_set_line(0, "NO LIBRARY MATCH");
		if (fam_line) {
			char line[UI_COLS + 1];
			snprintf(line, sizeof(line), "FINGERPRINT: %s", fam_line);
			ui_set_line(1, line);
		} else {
			ui_set_line(1, "STAGE 0: UNKNOWN MAP");
		}
		row = 2;
	}
	{
		char hdr[64];
		if (vcc_pin > 0)
			snprintf(hdr, sizeof(hdr), "VCC%d GND%d %dIN %dOUT",
			         vcc_pin, gnd_pin, n_in, n_out);
		else
			snprintf(hdr, sizeof(hdr), "VCC-- GND--");
		ui_set_line(row++, hdr);
	}
	if (letters) {
		if (map_name) {
			char line[UI_COLS + 1];
			int m = snprintf(line, sizeof(line), "MAP: ");
			for (int i = 0; map_name[i] && m < UI_COLS; i++) {
				char ch = map_name[i];
				line[m++] = (ch >= 'a' && ch <= 'z')
				            ? (char)(ch - 'a' + 'A') : ch;
			}
			line[m] = 0;
			ui_set_line(row++, line);
		}
		/* The drawing's per-pin letters, in DUT pin order.
		 * The letters array is per socket contact; DUT pin
		 * p sits at contact p on the low side and at
		 * contact p + (16 - span) on the high side — so
		 * the top band (pins span..half+1) reads contacts
		 * 16 downwards and the bottom band (pins 1..half)
		 * reads contacts 1 upwards. Only the part's own
		 * pins are drawn: for a DIP-14 the empty socket
		 * positions do not appear at all. */
		int half = span / 2;
		ui_draw_half = half;
		for (int i = 0; i < half; i++) {
			ui_draw_top[i] = letters[16 - i];
			ui_draw_bot[i] = letters[1 + i];
		}
		ui_draw_on = 1;
	} else {
		/* No power was applied: no classification exists,
		 * so the advisory lines follow the header. */
		ui_set_line(row++, "NO POWER APPLIED");
		ui_set_line(row, "CHECK SEATING / TYPE");
	}
	ui_result_shown = 1;
	ui_draw();
}

#endif /* OLED_H */
