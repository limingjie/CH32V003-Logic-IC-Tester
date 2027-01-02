/*
 * oled.h — OLED screens for the master.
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
 * main.c), a function/detail line, an optional note line, a
 * package row carrying the power pins in colon form, a
 * counts row, and — anchored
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
/*   band 0 (page 5): top pin letters (DUT pins span..half+1);        */
/*   band 1 (page 6): the shell — continuous top/bottom borders,      */
/*                    end caps, and the pin numbers 1..half inside    */
/*                    in the 3x5 mini digits (UI_FONT 64..73);        */
/*   band 2 (page 7): bottom pin letters (DUT pins 1..half).          */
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
 * lines; the IC drawing comes out as the prototype's three
 * ASCII rows (letters / shell / letters).
 * Page updates are no-ops. */
static void ui_draw_ascii(void)
{
	int half = ui_draw_half;
	int start = 9 - half; /* first letter column, 3-char pitch */
	char row[40];
	for (int r = 0; r < 3; r++) {
		memset(row, ' ', sizeof(row));
		int len;
		if (r == 0 || r == 2) {
			const char *letters = r == 0 ? ui_draw_top
			                             : ui_draw_bot;
			for (int i = 0; i < half; i++)
				row[start + 3 * i] = letters[i];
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
		/* A letter band: 5x7 letters over the pin slots.
		 * No lead ticks: on the real panel they crowded the
		 * letters (owner's bench verdict on the v3 screen),
		 * so the shell band alone carries the pin positions. */
		const char *letters = band == 0 ? ui_draw_top
		                                : ui_draw_bot;
		for (int i = 0; i < half; i++) {
			char ch = letters[i];
			if (ch >= 'a' && ch <= 'z') ch = (char)(ch - 'a' + 'A');
			const uint8_t *g = UI_FONT[(ch >= 0x20 && ch <= 0x5F)
			                           ? ch - 0x20 : '?' - 0x20];
			int x = ui_slot_x(i);
			for (int k = 0; k < 5; k++) ui_page[x + k] = g[k];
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

static int ui_bar_cells = -1; /* filled-cell count ui_bar()
                               * last drew on the bar page; -1 =
                               * unknown (nothing valid shown).
                               * ui_clear() resets it: every
                               * wholesale screen change starts
                               * with ui_clear(). */

static void ui_clear(void)
{
	for (int r = 0; r < UI_ROWS; r++) ui_set_line(r, "");
	ui_draw_on = 0;
	ui_bar_cells = -1;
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
static int ui_bar_set(int filled);

static void ui_scan_start(void)
{
	ui_result_shown = 0;
	ui_notes = 0;
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
	ui_bar_set(0);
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
/* main.c drives it with ui_bar(cells): the argument is the exact     */
/* filled-cell count, a literal constant at each call site — stage    */
/* milestones only, no percentages and no arithmetic anywhere in      */
/* the progress path.                                                 */
/*                                                                    */
/* ui_bar() is DIRTY-CHECKED: the bar page is rewritten only when     */
/* the filled-cell count changes. A page write is ~12 ms of I2C,      */
/* and in the powered stages the slave's 500 ms protocol watchdog     */
/* drops VCC if bus frames stop — a per-candidate progress call in    */
/* Stage 4's loop once starved it exactly that way (the bar was       */
/* rewritten for every candidate while the loop sent no frames).      */
/* The constant milestones land at stage boundaries, between bus      */
/* frames, and Stage 4 makes no bar calls at all, so the powered      */
/* stages stay off the I2C bus while they work.                       */

#define UI_BAR_ROW (UI_ROWS - 1)

/* Compose the bar text into its line buffer with exactly `filled`
 * cells; returns the filled-cell count (what ui_bar() dirty-checks
 * on), clamped to the bar's width. */
static int ui_bar_set(int filled)
{
	char line[UI_COLS + 1];
	int cells = UI_COLS - 2;
	if (filled > cells) filled = cells;
	if (filled < 0) filled = 0;
	line[0] = '[';
	for (int i = 0; i < cells; i++)
		line[1 + i] = i < filled ? '#' : '-';
	line[UI_COLS - 1] = ']';
	line[UI_COLS] = 0;
	ui_set_line(UI_BAR_ROW, line);
	return filled;
}

static void ui_bar(int cells)
{
	if (ui_result_shown) return;
	int filled = ui_bar_set(cells);
	if (filled == ui_bar_cells) return; /* page already shows it */
	ui_bar_cells = filled;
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
	/* Lean splash (owner, after the v3 bench check): the
	 * 8-line capability list overwhelmed — title, the three
	 * families on one line, and the instruction, with air
	 * between them. Rows 2, 4 and 7 stay blank (ui_clear). */
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
	ui_set_line(1, "LITE-16 AUTO-ID");
	ui_set_line(3, "74HC / 74LS / CD4000");
	ui_set_line(5, "INSERT CHIP");
	ui_set_line(6, "PRESS BUTTON TO TEST");
	ui_draw();
}

/* ------------------------------------------------------------------ */
/* Result screen v4 — the whole verdict on ONE screen, never          */
/* scrolled (the owner's fixed layout, adopted 2027-01-01):           */
/*   name       family + IC code ONLY, one line — never the           */
/*              parenthesised function suffix the console name        */
/*              carries. A candidate set spanning two families        */
/*              combines into one line ("74HC139/CD4556"); only       */
/*              the hex-inverter union needs two (see                 */
/*              ui_screen_v4), using the spare 8th row.                */
/*   function   the entry's function (see ui_screen_v4): the          */
/*              stored label in digit-x form, uppercased and          */
/*              abbreviated to fit; a counter's confirmed             */
/*              modulus is appended ("UP/DOWN COUNTER MOD16").        */
/*   note       "SCHMITT NOT TESTABLE", between the function          */
/*              and meta rows, for an entry whose candidates          */
/*              split on Schmitt while its name takes ONE row         */
/*              (the 00/132 twin, the CD4011/4093 twin, the           */
/*              hex-inverter union's LS verdict): no channel          */
/*              can measure a threshold, so the split is              */
/*              reported, never hidden. The union's two-row           */
/*              verdicts keep the caveat inline in the                */
/*              function row instead — there is no row to             */
/*              spare.                                                */
/*   meta       package LEFT, power RIGHT-aligned, colon form:        */
/*              "DIP-16     VCC:16 GND:8" — one row for both          */
/*              (the seat itself is visible in the drawing's          */
/*              pin geometry). The widest pair (DIP-16 with           */
/*              VCC:16 GND:8) still leaves a gap inside 21.           */
/*   counts     the pin counts only, in X-form:                       */
/*              "8X INPUTS 4X OUTPUTS". The widest real pair          */
/*              ("12X INPUTS 2X OUTPUTS") is exactly 21 chars:        */
/*              inputs + outputs <= 14 on any seat, so a              */
/*              two-digit count always pairs with a one-digit         */
/*              one. With no map applied there is no meta row         */
/*              and the counts are omitted.                           */
/*   drawing    the IC drawing (pages 5..7, bottom-anchored): the     */
/*              part in its shell at its real pin count, letters      */
/*              per DUT pin — V = VCC, G = GND, I = input,            */
/*              O = output, X = NC. With no name (fingerprint         */
/*              only) the same skeleton carries "FAMILY: <family>"    */
/*              then "NO LIBRARY MATCH". With no power                */
/*              (letters == NULL) there is no classification to       */
/*              draw: the meta row is followed by the no-power       */
/*              advisory lines instead.                               */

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
/* The v4 name and function lines (OLED only — the console prints     */
/* the full composed name and never needs these). ui_screen_v4()      */
/* builds both from the identified entry's kind/base/label, its       */
/* audited name facts (ui_facts_t), the family verdict and a          */
/* confirmed counter modulus — the generator of PROPOSED-CHANGES      */
/* sections 2-7, on the section-8 vehicle:                          */
/*                                                                    */
/*   name: family + IC code only, asserting exactly the candidate     */
/*   set the evidence supports. A single-series CMOS match is         */
/*   "74HC-CLASS <code>" (never a bare 74HC number) or "CD<code>B";  */
/*   a candidate set spanning two series names both                   */
/*   ("74HC<code>/CD<twin>"); an LS verdict collapses to the LS       */
/*   form; an indeterminate verdict wears the 74X scheme (a CD        */
/*   number drops its B); a verdict the candidate set cannot          */
/*   satisfy is a conflict form ("<code> (TTL-TYPE?)", "<code>        */
/*   (CMOS?)"). Only the hex-inverter union takes two name lines.     */
/*                                                                    */
/*   function: the stored label uppercased (labels already carry      */
/*   the digit-x count forms), with a trailing " /<digits>" fold      */
/*   suffix stripped, open outputs spelled in the verdict's own       */
/*   vocabulary (OPEN-DRAIN / OPEN-COLL.), and an abbreviation        */
/*   pass, applied in order, stopping as soon as the line fits        */
/*   21 chars:                                                        */
/*     BUFFER -> BUF, COUNTER -> CTR, DECODER -> DEC,                 */
/*     EXPANDABLE -> EXP, OPEN-DRAIN -> OD, OPEN-COLL. -> OC,         */
/*     ", " -> ",", HIGH -> HI, ADDRESSABLE -> ADDR.                  */
/*   A counter's function is generated from its confirmed             */
/*   modulus and clock count ("U/D CTR MOD16 2-CLK"). The pass       */
/*   runs ONLY in this OLED compose path; the console always          */
/*   sees the full labels.                                            */
/*                                                                    */
/*   note: "SCHMITT NOT TESTABLE" when the entry's candidates         */
/*   split on Schmitt (the schmitt_split fact, or the twin and        */
/*   union kinds, which split by construction) AND the composed       */
/*   name takes one row — the one-row condition is what leaves        */
/*   a row free for it (see the layout above ui_result).              */
/*                                                                    */
/* kind is main.c's EK_* value and fam its FAM_* value (LS 1,         */
/* CMOS 2; anything else reads as indeterminate here).                */

#define UIK_COUNTER   0 /* main.c EK_COUNTER   */
#define UIK_NAND_TWIN 1 /* main.c EK_NAND_TWIN */
#define UIK_INV       6 /* main.c EK_INV       */
#define UIK_PART      9 /* main.c EK_PART      */
#define UIK_CD       10 /* main.c EK_CD        */
#define UIF_LS        1 /* main.c FAM_LS       */
#define UIF_CMOS      2 /* main.c FAM_CMOS     */

/* The identified entry's name facts, audited in
 * tools/library_def.py and carried to the master in the
 * generated S4_NFLG / S4_TSTRS tables (lib_get() unpacks
 * them into libentry_t; stage4_identify() passes them
 * across). ui_screen_v4() generates the name and function
 * rows from these facts + the family verdict — the same
 * generator rules s4_compose_name() implements for the
 * console (PROPOSED-CHANGES sections 2-8): no name is a
 * stored string anywhere. */
typedef struct {
	int ls_exists;     /* a TTL (74LS-class) version exists */
	int cmos_exists;   /* a CMOS version exists (0: LS-only) */
	int has_twin_x;    /* a cross-series twin exists */
	int has_twin_s;    /* a same-series second number exists */
	int schmitt_split; /* the same-series twin splits on Schmitt */
	int clocks;        /* counters: clock inputs 1/2; else 0 */
	const char *twin_x; /* cross-series twin number (74-numbered
	                     * entries; a CD entry's is its own base) */
	const char *twin_s; /* same-series second number, or NULL */
} ui_facts_t;

/* Small substring search standing in for the library
 * strstr: the one call site (ui_replace_all) would
 * otherwise pull newlib's strstr into the link (~800 B).
 * Semantics identical to strstr. */
static const char *ui_strstr(const char *hay, const char *needle)
{
	if (!*needle) return hay;
	for (; *hay; hay++) {
		const char *h = hay, *nd = needle;
		while (*h && *nd && *h == *nd) { h++; nd++; }
		if (!*nd) return hay;
	}
	return NULL;
}

static void ui_replace_all(char *s, const char *from, const char *to)
{
	size_t fl = strlen(from), tl = strlen(to);
	char *p = s;
	while ((p = (char *)ui_strstr(p, from)) != NULL) {
		memmove(p + tl, p + fl, strlen(p + fl) + 1);
		memcpy(p, to, tl);
		p += tl;
	}
}

static void ui_label_line(const char *label, int fam, char *out,
                          unsigned n)
{
	unsigned i = 0;
	for (; i + 1 < n && label[i]; i++) {
		char ch = label[i];
		out[i] = (ch >= 'a' && ch <= 'z') ? (char)(ch - 'a' + 'A')
		                                  : ch;
	}
	out[i] = 0;
	/* Strip a trailing " /<digits>" fold suffix (the 139's
	 * "/4556" and its kin): the fold is named in the v4
	 * name lines, so the function line need not repeat it. */
	for (char *p = out; *p; p++) {
		if (p[0] == ' ' && p[1] == '/') {
			const char *q = p + 2;
			while (*q >= '0' && *q <= '9') q++;
			if (*q == 0 && q > p + 2) { *p = 0; break; }
		}
	}
	/* Open outputs in the verdict's own vocabulary
	 * (section 7): a bipolar die's open output is a
	 * collector, a CMOS die's is a drain. The stored
	 * label always says open-drain; a TTL-type verdict
	 * rewrites it before the fit pass, which may still
	 * abbreviate either spelled form when it cannot
	 * fit (OPEN-DRAIN -> OD, OPEN-COLL. -> OC). */
	if (fam == UIF_LS)
		ui_replace_all(out, "OPEN-DRAIN", "OPEN-COLL.");
	static const char *const rules[][2] = {
		{ "BUFFER", "BUF" }, { "COUNTER", "CTR" },
		{ "DECODER", "DEC" }, { "EXPANDABLE", "EXP" },
		{ "OPEN-DRAIN", "OD" }, { "OPEN-COLL.", "OC" },
		{ ", ", "," }, { "HIGH", "HI" },
		{ "ADDRESSABLE", "ADDR" },
	};
	for (unsigned r = 0; r < sizeof(rules) / sizeof(rules[0]); r++) {
		if (strlen(out) <= UI_COLS) break;
		ui_replace_all(out, rules[r][0], rules[r][1]);
	}
}

static void ui_screen_v4(int kind, const char *base, const char *label,
                         int fam, int modulus, const ui_facts_t *f,
                         char *name, unsigned nname,
                         char *func, unsigned nfunc,
                         char *note, unsigned nnote)
{
	if (nnote) note[0] = 0;
	if (kind == UIK_INV) {
		if (fam == UIF_CMOS)
			snprintf(name, nname,
			         "74HC04/14\nCD40106/4069/4584");
		else if (fam == UIF_LS)
			snprintf(name, nname, "74LS04/14");
		else
			snprintf(name, nname,
			         "74X04/14\nCD40106/4069/4584");
		if (fam == UIF_LS) {
			/* One name row: the Schmitt caveat moves
			 * to the note row, out of the function. */
			snprintf(func, nfunc, "6X INVERTER");
			snprintf(note, nnote, "SCHMITT NOT TESTABLE");
		} else {
			snprintf(func, nfunc, "%s",
			         (fam == UIF_CMOS)
			         ? "6X INVERTER SCHMITT?"
			         : "6X INVERTER FAMILY ?");
		}
		return;
	}
	if (kind == UIK_NAND_TWIN) {
		if (fam == UIF_CMOS)
			snprintf(name, nname, "74HC-CLASS 00/132");
		else if (fam == UIF_LS)
			snprintf(name, nname, "74LS00/132");
		else
			snprintf(name, nname, "74X00/132");
		snprintf(func, nfunc, "4X NAND GATES");
		snprintf(note, nnote, "SCHMITT NOT TESTABLE");
		return;
	}
	/* The generated name — the same rules as the console's
	 * s4_name_core(): an LS verdict collapses to the LS
	 * form, a cross-series candidate set names both series,
	 * an open family wears the 74X scheme (a CD number
	 * drops its B), and a verdict the candidate set cannot
	 * satisfy is a conflict form, never a name. */
	if (fam == UIF_LS) {
		if (!f->ls_exists)
			snprintf(name, nname, "%s (TTL-TYPE?)", base);
		else if (f->has_twin_s)
			snprintf(name, nname, "74LS%s/%s", base,
			         f->twin_s);
		else
			snprintf(name, nname, "74LS%s", base);
	} else if (fam == UIF_CMOS) {
		if (!f->cmos_exists)
			snprintf(name, nname, "%s (CMOS?)", base);
		else if (kind == UIK_CD) {
			if (f->has_twin_s)
				snprintf(name, nname, "CD%s/%s", base,
				         f->twin_s);
			else if (f->has_twin_x)
				snprintf(name, nname, "74HC%s/CD%s",
				         base, base);
			else
				snprintf(name, nname, "CD%sB", base);
		} else if (f->has_twin_x)
			snprintf(name, nname, "74HC%s/CD%s", base,
			         f->twin_x);
		else if (f->has_twin_s)
			snprintf(name, nname, "74HC-CLASS %s/%s", base,
			         f->twin_s);
		else
			snprintf(name, nname, "74HC-CLASS %s", base);
	} else {
		if (kind == UIK_CD) {
			if (f->has_twin_s)
				snprintf(name, nname, "CD%s/%s", base,
				         f->twin_s);
			else if (f->has_twin_x)
				snprintf(name, nname, "74X%s/CD%s", base,
				         base);
			else
				snprintf(name, nname, "CD%s", base);
		} else if (f->has_twin_x)
			snprintf(name, nname, "74X%s/CD%s", base,
			         f->twin_x);
		else if (f->has_twin_s)
			snprintf(name, nname, "74X%s/%s", base,
			         f->twin_s);
		else
			snprintf(name, nname, "74X%s", base);
	}
	/* The Schmitt note: the fact is set (today only the
	 * CD4011/4093 twin) and the composed name — always a
	 * single row on this path — leaves a row for it. */
	{
		int one_row = 1;
		for (const char *p = name; *p; p++)
			if (*p == '\n') { one_row = 0; break; }
		if (f->schmitt_split && one_row)
			snprintf(note, nnote, "SCHMITT NOT TESTABLE");
	}
	if (kind == UIK_COUNTER) {
		/* Section 6: the confirmed modulus and the
		 * entry's clock count — the two facts that
		 * separate 190/191 (one clock, direction pin)
		 * from 192/193 (two clocks) and each pair by
		 * modulus. The label is a placeholder, so the
		 * function text is generated, not read. */
		if (modulus)
			snprintf(func, nfunc, "U/D CTR MOD%d %d-CLK",
			         modulus, f->clocks);
		else
			snprintf(func, nfunc, "U/D CTR %d-CLK",
			         f->clocks);
	} else {
		ui_label_line(label, fam, func, nfunc);
	}
}

/* The meta row (package left, power right-aligned in colon
 * form) and the counts row (pin counts only, X-form), shared
 * by the identified and fingerprint skeletons. The meta row
 * appears when a map applied (a package, or a known VCC pin);
 * the counts row only when a classification exists to count.
 * Returns the next free row. */
static int ui_meta_rows(int row, const char *pkg, int vcc_pin,
                        int gnd_pin, const char *letters,
                        int n_in, int n_out)
{
	if (pkg || vcc_pin > 0) {
		char line[UI_COLS + 1];
		memset(line, ' ', UI_COLS);
		line[UI_COLS] = 0;
		if (pkg) {
			int n = (int)strlen(pkg);
			if (n > UI_COLS) n = UI_COLS;
			memcpy(line, pkg, (size_t)n);
		}
		if (vcc_pin > 0) {
			char pw[32];
			snprintf(pw, sizeof(pw), "VCC:%d GND:%d",
			         vcc_pin, gnd_pin);
			int pl = (int)strlen(pw);
			/* Right-aligned; the widest pair (DIP-16
			 * with VCC:16 GND:8) cannot reach the
			 * package text. */
			memcpy(line + (UI_COLS - pl), pw, (size_t)pl);
		}
		ui_set_line(row++, line);
	}
	if (letters) {
		char cnt[32];
		snprintf(cnt, sizeof(cnt), "%dX INPUTS %dX OUTPUTS",
		         n_in, n_out);
		ui_set_line(row++, cnt);
	}
	return row;
}

static void ui_result(const char *name, const char *func_line,
                      const char *note_line,
                      const char *fam_line, int vcc_pin, int gnd_pin,
                      const char *pkg, int span,
                      const char *letters, int n_in, int n_out)
{
	ui_clear();
	int row;
	if (name) {
		/* v4: name rows, function row, the Schmitt note
		 * row when the entry carries one, then the meta
		 * and counts rows and the drawing. */
		row = ui_wrap_name(name, 0, 2);
		if (func_line) ui_set_line(row++, func_line);
		if (note_line && note_line[0])
			ui_set_line(row++, note_line);
	} else if (fam_line) {
		/* Fingerprint screen, same skeleton: family,
		 * no-match, then the meta and counts rows and
		 * the drawing. */
		char line[UI_COLS + 1];
		snprintf(line, sizeof(line), "FAMILY: %s", fam_line);
		ui_set_line(0, line);
		ui_set_line(1, "NO LIBRARY MATCH");
		row = 2;
	} else {
		ui_set_line(0, "NO LIBRARY MATCH");
		ui_set_line(1, "STAGE 0: UNKNOWN MAP");
		row = 2;
	}
	row = ui_meta_rows(row, pkg, vcc_pin, gnd_pin, letters,
	                   n_in, n_out);
	if (letters) {
		/* The drawing's per-pin letters, in DUT pin order:
		 * the letters array is indexed by DUT pin (main.c's
		 * ui_letters converts through the applied map's
		 * seat), so the bottom band is pins 1..half and the
		 * top band pins span..half+1, whatever seat the
		 * part sits in. Only the part's own pins are drawn:
		 * for a DIP-14 the empty socket positions do not
		 * appear at all. */
		int half = span / 2;
		ui_draw_half = half;
		for (int i = 0; i < half; i++) {
			ui_draw_top[i] = letters[span - i];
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

/* ------------------------------------------------------------------ */
/* No-power endings with something specific to say — the empty        */
/* socket, a chip present with no power map, and the reseat hints.    */
/* These verdicts have no classification and no family, so              */
/* ui_result()'s skeletons do not fit them; the caller supplies the    */
/* whole text skeleton instead: two header lines (both required),     */
/* an optional package row (ui_meta_rows with no power pins — none    */
/* were applied), an optional middle line, and the closing advisory   */
/* lines (either may be NULL). ui_result()'s own no-power branch      */
/* stays as the default for a caller with nothing more specific.      */

static void ui_result_nopower(const char *head0, const char *head1,
                              const char *pkg, const char *mid,
                              const char *tail0, const char *tail1)
{
	ui_clear();
	ui_set_line(0, head0);
	ui_set_line(1, head1);
	int row = 2;
	if (pkg)
		row = ui_meta_rows(row, pkg, -1, -1, NULL, 0, 0);
	if (mid) ui_set_line(row++, mid);
	if (tail0) ui_set_line(row++, tail0);
	if (tail1) ui_set_line(row, tail1);
	ui_result_shown = 1;
	ui_draw();
}

#endif /* OLED_H */
