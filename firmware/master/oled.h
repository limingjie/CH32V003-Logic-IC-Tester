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

/* Filled-cell count the physical bar page currently shows;
 * -1 = unknown. ui_progress() redraws the bar page only when
 * this changes (see ui_progress for the watchdog invariant
 * behind the dirty check). ui_clear() — the first step of
 * every wholesale screen change (scan start, result, fault,
 * splash) — resets it, because the full draw that follows
 * overwrites the bar page with other content. The bar row's
 * text (ui_lines[UI_BAR_ROW]) is written only by ui_bar_set(),
 * so a ui_note()'s full redraw in between cannot desync it:
 * it re-renders exactly the string ui_bar_set() last set,
 * whose filled count is the cached one. */
static int ui_bar_drawn = -1;

static void ui_clear(void)
{
	for (int r = 0; r < UI_ROWS; r++) ui_set_line(r, "");
	ui_draw_on = 0;
	ui_bar_drawn = -1;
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
static int ui_bar_set(int done, int total);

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
/* main.c counts 100 units over a whole scan, allocated by the        */
/* stages' real durations (timing audit in the commit history):       */
/* Stage 0 (the long census, ~7 s) owns 0..74, advanced per return    */
/* contact; Stage 1 lands at 75; Stage 2 at 77; Stage 3 advances      */
/* per verdict (77..93: pass 1 per pin, then the re-probe per         */
/* verdict); family 95; rail re-confirm 96; Stage 4 advances per      */
/* candidate (96..99). Every scan ending — result, no-match, fault —  */
/* forces 100 before the screen switches, so the bar completes        */
/* exactly at scan end on the fastest and slowest paths alike.        */
/* ui_progress() rewrites only the bar's page, keeping each update    */
/* to one 128-byte I2C transfer — and only when the rendered bar      */
/* actually changes (the dirty check in ui_progress).                 */

#define UI_BAR_ROW (UI_ROWS - 1)

/* Compose the bar line in ui_lines and return its filled-cell
 * count — the whole rendered state, so callers can dirty-check
 * on it. */
static int ui_bar_set(int done, int total)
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
	return filled;
}

static void ui_progress(int done, int total)
{
	if (ui_result_shown) return;
	/* Dirty check — a watchdog invariant, not a cosmetic
	 * optimisation. While the rail is up, the slave cuts VCC
	 * after 500 ms without a valid bus frame, and one page
	 * write is ~12 ms of I2C during which no bus frame can
	 * be sent. A loop that redrew per iteration starved the
	 * watchdog and killed the rail mid-scan: Stage 4's
	 * candidate loop (143 candidates, no bus frame until
	 * the first fetch) redrew 143 times ≈ 1.7 s (bench
	 * regression, 2027-01-01). Powered-phase progress calls
	 * must therefore cost I2C time only when the bar's
	 * filled count changes — across that whole loop the
	 * value moves 96..98 of 100, one rendered state (18 of
	 * 19 cells), so it now draws nothing at all. */
	int filled = ui_bar_set(done, total);
	if (filled == ui_bar_drawn) return;
	ui_draw_page(UI_BAR_ROW);
	ui_bar_drawn = filled;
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
/*   note       "SCHMITT NOT TESTABLE" — present only for a           */
/*              Schmitt-split entry whose name takes one row          */
/*              (see ui_screen_v4).                                   */
/*   package/   "DIP-16" at the left of one shared row, the power     */
/*   power      group right-aligned in the original colon form:       */
/*              "DIP-16" ... "VCC:16 GND:8" is exactly 21 chars       */
/*              (the v3 header dropped the colons only because        */
/*              that one row also carried the counts; the seat is     */
/*              visible in the drawing's pin geometry, so no MAP      */
/*              line is needed). With no map applied the group        */
/*              shows as "--" and the counts row is omitted.          */
/*   counts     "<n>X INPUT(S) <m> OUTPUT(S)", spelled out in the     */
/*              digit-x form; n + m <= 14 on any seat (16 contacts    */
/*              minus VCC and GND), which bounds the row at           */
/*              exactly 21 chars (see ui_result).                     */
/*   drawing    the IC drawing (pages 5..7, bottom-anchored): the     */
/*              part in its shell at its real pin count, letters      */
/*              per DUT pin — V = VCC, G = GND, I = input,            */
/*              O = output, X = NC. With no name (fingerprint         */
/*              only) the same skeleton carries "FAMILY: <family>"    */
/*              then "NO LIBRARY MATCH". With no power                */
/*              (letters == NULL) there is no classification to       */
/*              draw: the header is followed by the no-power          */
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
/* GENERATES both from the identified entry's kind/base/label, its    */
/* audited name facts (ui_facts_t), the family verdict and a          */
/* confirmed counter modulus — the generator of PROPOSED-CHANGES      */
/* sections 2-7, on the section-8 vehicle (facts stored per entry     */
/* in tools/library_def.py, carried in S4_NFLG / S4_TSTRS). The       */
/* rules, shared with the console's s4_compose_name():                */
/*                                                                    */
/*   name: family + IC code only, asserting exactly the candidate     */
/*   set the evidence supports. A single-series CMOS match is         */
/*   "74HC-CLASS <code>" (never a bare 74HC number — nothing here     */
/*   can confirm HC over CD4000) or "CD<code>B"; a candidate set      */
/*   spanning two series names both ("74HC<code>/CD<twin>"); an       */
/*   LS verdict collapses to the LS form (the CD candidate is         */
/*   CMOS-only); an indeterminate verdict wears the 74X scheme        */
/*   ("74X193", "74X139/CD4556", CD numbers bare of their B — the     */
/*   proposal's lowercase "74x" is emitted as 'X': the font range     */
/*   is 0x20..0x5F and the panel folds case to the same glyph); a     */
/*   verdict the candidate set cannot satisfy is a conflict form      */
/*   ("<code> (TTL-TYPE?)" when no TTL version exists, "<code>        */
/*   (CMOS?)" for an LS-only part under a CMOS verdict). Only the     */
/*   hex-inverter union, with five candidates, takes two name         */
/*   lines ("74HC04/14" / "CD40106/4069/4584"); its indeterminate     */
/*   form splits the same way ("74X04/14" / "CD40106/4069/4584").     */
/*                                                                    */
/*   function: the stored label uppercased (labels already carry      */
/*   the digit-x count forms), with an abbreviation pass, applied     */
/*   in order, stopping as soon as the line fits 21 chars:            */
/*     BUFFER -> BUF, COUNTER -> CTR, DECODER -> DEC,                 */
/*     EXPANDABLE -> EXP, OPEN-DRAIN -> OD, OPEN-COLL. -> OC,         */
/*     ", " -> ",", HIGH -> HI, ADDRESSABLE -> ADDR.                  */
/*   Open outputs are spelled in the verdict's own vocabulary         */
/*   first (OPEN-DRAIN on a CMOS or open verdict, OPEN-COLL. on a     */
/*   TTL-type verdict) and abbreviated only if the spelled form       */
/*   cannot fit. A counter's function is generated from its           */
/*   confirmed modulus and its clock count ("U/D CTR MOD16            */
/*   2-CLK") — the two facts that separate 190/191/192/193.           */
/*   The pass runs ONLY in this OLED compose path; the console        */
/*   always sees the full labels.                                     */
/*                                                                    */
/*   note: the Schmitt-split note row, "SCHMITT NOT TESTABLE"         */
/*   (the limit is this instrument's capability, not the run's).      */
/*   An entry whose candidates split on Schmitt input type gets       */
/*   the note on its own row between the function and package         */
/*   rows whenever its name takes one row: the 00/132 twin in         */
/*   every verdict, the CD4011/4093 twin (the facts'                  */
/*   schmitt_split flag), and the hex-inverter union under an LS      */
/*   verdict (function row "6X INVERTER"). The union's CMOS form      */
/*   already fills all 8 rows with its two name rows, so it keeps     */
/*   the inline tail ("6X INVERTER SCHMITT?"), and its                */
/*   indeterminate form keeps "6X INVERTER FAMILY ?" — the            */
/*   unknown family is the larger caveat there.                       */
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

/* Hand substring search for ui_replace_all(): the library
 * strstr costs ~800 B of newlib in the product link, for this
 * one small job. Same contract as strstr for our uses (needle
 * never empty here): first match in h, or NULL. */
static char *ui_strstr(char *h, const char *n)
{
	if (!*n) return h;
	for (; *h; h++) {
		const char *a = h, *b = n;
		while (*a && *b && *a == *b) { a++; b++; }
		if (!*b) return h;
	}
	return NULL;
}

static void ui_replace_all(char *s, const char *from, const char *to)
{
	size_t fl = strlen(from), tl = strlen(to);
	char *p = s;
	while ((p = ui_strstr(p, from)) != NULL) {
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
	 * name lines, so the function line need not repeat it.
	 * Labels no longer carry fold suffixes since the name
	 * generator landed (the fold is entry data now); the
	 * strip stays as a guard for any that returns. */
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
	if (note && nnote) note[0] = 0;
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
			/* One name row: the Schmitt caveat gets
			 * its own note row and the function row
			 * is the plain description. */
			snprintf(func, nfunc, "6X INVERTER");
			if (note) snprintf(note, nnote,
			                   "SCHMITT NOT TESTABLE");
		} else {
			/* CMOS fills all 8 rows (two name rows)
			 * and the indeterminate form's caveat is
			 * the family itself: both keep the
			 * inline tail. */
			snprintf(func, nfunc, "%s",
			         fam == UIF_CMOS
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
		if (note) snprintf(note, nnote, "SCHMITT NOT TESTABLE");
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
	/* A same-series twin that splits on Schmitt input
	 * type (CD4011 plain / CD4093 Schmitt, the facts'
	 * schmitt_split flag): one name row in every
	 * verdict, so the note gets its own row. */
	if (note && f->schmitt_split)
		snprintf(note, nnote, "SCHMITT NOT TESTABLE");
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
		 * row when the entry carries one, then the
		 * package/power row, the counts row and the
		 * drawing. */
		row = ui_wrap_name(name, 0, 2);
		if (func_line) ui_set_line(row++, func_line);
		if (note_line && note_line[0])
			ui_set_line(row++, note_line);
	} else if (fam_line) {
		/* Fingerprint screen, same skeleton: family,
		 * no-match, package/power row, counts row,
		 * drawing. */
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
	{
		/* Package + power share one row: the package at
		 * the left, the power group right-aligned in the
		 * original colon form — "DIP-16" + "VCC:16 GND:8"
		 * is exactly 21 chars with its spacing (the
		 * colons only ever left because the old single
		 * header row had no room). With no package the
		 * power group stands alone, right-aligned; with
		 * no power nodes found it reads "VCC-- GND--",
		 * as before. */
		char pwr[20], line[UI_COLS + 1];
		if (vcc_pin > 0)
			snprintf(pwr, sizeof(pwr), "VCC:%d GND:%d",
			         vcc_pin, gnd_pin);
		else
			snprintf(pwr, sizeof(pwr), "VCC-- GND--");
		int pl = pkg ? (int)strlen(pkg) : 0;
		int rl = (int)strlen(pwr);
		int start = UI_COLS - rl;
		if (start < pl + 1) start = pl + 1; /* proven unreachable:
		                                     * 6 + 1 + 12 <= 21 */
		int i = 0;
		if (pl) { memcpy(line, pkg, pl); i = pl; }
		while (i < start) line[i++] = ' ';
		memcpy(line + start, pwr, rl);
		line[start + rl] = 0;
		ui_set_line(row++, line);
	}
	if (vcc_pin > 0) {
		/* Counts row, spelled out in the digit-x form.
		 * Fit is arithmetic, not sampled: a result sits
		 * on at most 16 contacts, two of which are VCC
		 * and GND, so n_in + n_out <= 14; the longest
		 * strings that bound allows are "12X INPUTS 2X
		 * OUTPUTS", "10X INPUTS 4X OUTPUTS" and "14X
		 * INPUTS 0X OUTPUTS" — each exactly 21 chars.
		 * (The old header's "12IN 11OUT" worst case was
		 * a formatting placeholder: no 16-pin part can
		 * have 23 signal pins.) audit_screens.py
		 * brute-forces every (in, out) pair under the
		 * bound through this format. */
		char cnt[UI_COLS + 1];
		snprintf(cnt, sizeof(cnt), "%dX INPUT%s %dX OUTPUT%s",
		         n_in, n_in == 1 ? "" : "S",
		         n_out, n_out == 1 ? "" : "S");
		ui_set_line(row++, cnt);
	}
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

#endif /* OLED_H */
