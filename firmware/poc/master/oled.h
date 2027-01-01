/*
 * oled.h — OLED build variant for the POC master (Phase 3).
 *
 * Compiled ONLY when OLED_BUILD is defined (see Makefile.oled /
 * main_oled.c); the default bench build is untouched and keeps
 * the SWIO console. This variant follows FIRMWARE-PLAN Rev 8 §4:
 * SSD1306 128x64 on U1's hardware I2C (PC1 = SDA, PC2 = SCL),
 * 100 kHz (CTLR2 FREQ = 48, CKCFGR CCR = 240 at 48 MHz APB1),
 * page-mode rendering (one 128-byte page buffer — a framebuffer
 * would cost half the RAM), 5x7 font, 21x8 characters. The
 * SSD1315 modules the owner also has are SSD1306-command-
 * compatible, so this one command set serves both.
 *
 * What it does to the firmware's output: there is NO printf
 * in this variant (the plan's product has no console). main.c's
 * printf calls are macro-discarded under OLED_BUILD, so the
 * ~4.5 KB of debug strings are never linked; snprintf stays
 * (name composition writes to RAM buffers). The screens are
 * the plan's: a boot splash, a progress screen fed by
 * ui_note() calls at the stage boundaries, a fault screen
 * (ui_fault), and the RESULT screen (ui_result) that ends a
 * scan. Text is upper-case folded (font: ASCII 0x20..0x5F).
 *
 * Owner's density rule: pack each screen, but a test RESULT
 * fits entirely on ONE screen — no scrolling. ui_result()
 * guarantees it: the name wraps to at most 3 lines, then family,
 * power map and the IN/OUT pin lists; a pin list that would
 * overflow its lines degrades to a count, never a scroll.
 *
 * Failure behaviour: a missing or dead OLED must never break
 * the tester — every I2C wait is bounded, errors latch
 * oled_dead, and all drawing becomes a no-op.
 */
#ifndef OLED_H
#define OLED_H

#include <stdarg.h>
#include <string.h>

/* No printf in this variant: every printf call in main.c is
 * discarded (arguments unevaluated — the firmware's printf
 * arguments are side-effect-free values and literals), so the
 * debug strings and ch32fun's weak printf are never linked.
 * main.c's own printf prototype is guarded out under
 * OLED_BUILD for the same reason. */
#define printf(...) ((void)0)

/* ch32fun's snprintf (weak; stays in this variant — only the
 * console printf is replaced). Declared here because this
 * header is included before main.c's own prototype. */
int snprintf(char *buffer, unsigned int buffer_len,
             const char *format, ...);

/* ------------------------------------------------------------------ */
/* Font: 5x7, column bytes (bit 0 = top pixel), ASCII 0x20..0x5F.     */

static const uint8_t UI_FONT[64][5] = {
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
};

/* ------------------------------------------------------------------ */
/* SSD1306 over hardware I2C1 (PC1/PC2), polled, bounded waits.       */

#define OLED_ADDR 0x3C

static int oled_dead;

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

/* ------------------------------------------------------------------ */
/* Text screens: 8 lines x 21 chars, page-mode flush.                 */

#define UI_ROWS 8
#define UI_COLS 21

static char ui_lines[UI_ROWS][UI_COLS + 1];
static uint8_t ui_page[128];

static void ui_draw(void)
{
	if (oled_dead) return;
	for (int page = 0; page < UI_ROWS; page++) {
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
		uint8_t setpage[3] = { (uint8_t)(0xB0 + page), 0x00, 0x10 };
		oled_cmds(setpage, 3);
		oled_tx(0x40, ui_page, 128);
		if (oled_dead) return;
	}
}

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
}

/* ------------------------------------------------------------------ */
/* Progress screen: stage notes appended by ui_note() at the stage    */
/* boundaries in main.c. Redrawn per note (a scan has ~8 notes, so    */
/* I2C traffic stays trivial next to the bus protocol's 500 ms        */
/* watchdog). After a result/fault screen, notes stop redrawing       */
/* until the next scan starts.                                        */

static int ui_result_shown;
static int ui_notes;
static int ui_wrap_name(const char *name, int first_row);

static void ui_scan_start(void)
{
	ui_result_shown = 0;
	ui_notes = 0;
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
}

static void ui_note(const char *text)
{
	if (ui_result_shown) return;
	if (ui_notes >= UI_ROWS - 1) {
		for (int r = 1; r < UI_ROWS - 1; r++)
			memcpy(ui_lines[r], ui_lines[r + 1], UI_COLS + 1);
		ui_set_line(UI_ROWS - 1, "");
	} else {
		ui_notes++;
	}
	ui_set_line(ui_notes, text);
	ui_draw();
}

static void ui_fault(const char *msg)
{
	ui_clear();
	ui_set_line(0, "FAULT - POWER OFF");
	ui_wrap_name(msg, 2);
	ui_result_shown = 1;
	ui_draw();
}

static void ui_splash(void)
{
	ui_clear();
	ui_set_line(0, "LOGIC IC TESTER");
	ui_set_line(1, "LITE-16 POC");
	ui_set_line(3, "OLED: SSD1306/1315");
	ui_set_line(4, "BUS: PC6  SLAVE: U2");
	ui_set_line(6, "INSERT CHIP,");
	ui_set_line(7, "PRESS TEST BUTTON");
	ui_draw();
}

/* ------------------------------------------------------------------ */
/* Result screen — the whole verdict on ONE screen, never scrolled:   */
/*   lines 0..2  part name, word-wrapped (or NO MATCH)                */
/*   line 3      family                                               */
/*   line 4      power map: name + VCC/GND DUT pins                   */
/*   lines 5..6  IN pin list (wraps; degrades to a count)             */
/*   line 7      OUT pin list (same rule)                             */

static int ui_wrap_name(const char *name, int first_row)
{
	/* Greedy word wrap into at most 3 lines of UI_COLS. */
	int row = first_row;
	const char *p = name;
	while (*p && row < first_row + 3) {
		while (*p == ' ') p++;
		if (!*p) break;
		char line[UI_COLS + 1];
		int n = 0;
		while (*p && n < UI_COLS) {
			while (*p == ' ') p++;
			if (!*p) break;
			const char *w = p;
			int wl = 0;
			while (w[wl] && w[wl] != ' ') wl++;
			if (n > 0 && n + 1 + wl > UI_COLS) break;
			if (n > 0) line[n++] = ' ';
			if (wl > UI_COLS - n) wl = UI_COLS - n; /* lone long word: cut */
			memcpy(line + n, w, wl);
			n += wl;
			p = w + wl;
		}
		line[n] = 0;
		ui_set_line(row++, line);
	}
	return row;
}

static int ui_pin_list(int row, const char *tag, uint16_t mask,
                       int span, int max_rows)
{
	/* Build "IN: 1,4,5,..." and wrap it over at most max_rows
	 * lines (continuation lines indent to the list start). If
	 * even that cannot hold it, fall back to the count form on
	 * one line — the result screen never scrolls. Returns the
	 * number of rows used. */
	char full[64];
	int n = snprintf(full, sizeof(full), "%s:", tag);
	int cnt = 0;
	for (int pin = 1; pin <= span; pin++) {
		if (!(mask & (uint16_t)(1u << (pin - 1)))) continue;
		cnt++;
		n += snprintf(full + n, sizeof(full) - (unsigned)n,
		              "%s%d", cnt > 1 ? "," : "", pin);
	}
	if (cnt == 0) {
		snprintf(full, sizeof(full), "%s: NONE", tag);
		n = (int)strlen(full);
	}
	if (n <= UI_COLS) {
		ui_set_line(row, full);
		return 1;
	}
	/* Would the wrapped form fit in max_rows? */
	int indent = 0;
	while (full[indent] && full[indent] != ':') indent++;
	indent += 1; /* align under the first pin number */
	int rows = 1, col = 0;
	for (int i = 0; i < n; i++) {
		if (col >= UI_COLS) { rows++; col = indent; }
		col++;
		if (full[i] == ',' && col > UI_COLS - 3 && i + 1 < n) {
			rows++; col = indent;
			i++; /* comma starts the continuation */
		}
	}
	if (rows > max_rows) {
		char line[UI_COLS + 1];
		snprintf(line, sizeof(line), "%s: X%d PINS", tag, cnt);
		ui_set_line(row, line);
		return 1;
	}
	/* Emit the wrapped lines. */
	int i = 0, r = row;
	while (i < n) {
		char line[UI_COLS + 1];
		int m = 0;
		if (r > row)
			while (m < indent) line[m++] = ' ';
		int start = i;
		while (i < n && m < UI_COLS) {
			if (full[i] == ',' && m > UI_COLS - 3 && i > start) break;
			line[m++] = full[i++];
		}
		if (i < n && full[i] == ',') i++; /* comma leads continuation */
		line[m] = 0;
		ui_set_line(r++, line);
	}
	return r - row;
}

static void ui_result(const char *name, const char *fam,
                      const char *map_name, int vcc_pin, int gnd_pin,
                      int span, uint16_t in_mask, uint16_t out_mask)
{
	ui_clear();
	int row = 0;
	if (name) {
		row = ui_wrap_name(name, 0);
	} else {
		ui_set_line(0, "NO LIBRARY MATCH");
		ui_set_line(1, "FINGERPRINT STANDS");
		row = 2;
	}
	char line[UI_COLS + 1];
	snprintf(line, sizeof(line), "FAM: %s", fam);
	ui_set_line(row++, line);
	if (vcc_pin > 0) {
		snprintf(line, sizeof(line), "MAP: %s", map_name);
		ui_set_line(row++, line);
		/* The map stores CONTACT numbers; the screen speaks
		 * DUT pins (right column: pin = contact - (16 - span)). */
		int vp = vcc_pin <= 8 ? vcc_pin : vcc_pin - (16 - span);
		int gp = gnd_pin <= 8 ? gnd_pin : gnd_pin - (16 - span);
		snprintf(line, sizeof(line), "VCC PIN %d  GND PIN %d", vp, gp);
		ui_set_line(row++, line);
		/* Remaining rows: IN gets all but one, OUT the last. */
		int left = UI_ROWS - row;
		row += ui_pin_list(row, "IN", in_mask, span, left - 1);
		ui_pin_list(row, "OUT", out_mask, span, UI_ROWS - row);
	} else {
		ui_set_line(row++, "MAP: NONE - NO POWER");
		ui_set_line(row++, "STAGE 0: UNKNOWN MAP");
		ui_set_line(row, "CHECK SEATING / TYPE");
	}
	ui_result_shown = 1;
	ui_draw();
}

#endif /* OLED_H */
