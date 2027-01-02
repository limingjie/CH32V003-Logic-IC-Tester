/*
 * slave.c — Lite-16 POC SLAVE (U2, CH32V003F4P6).
 *
 * A dumb pin executor for socket contacts 16..9 plus the UI button
 * on PC1. It speaks the §5 bus protocol on PC6: PING, POLL (button
 * + status), SETCH (apply 8 channel modes), READ (8 ADC values +
 * packed levels), ALL_OFF, SET_GATES, RELTEST (the §7 release
 * test, executed locally — its ~3 us sample point cannot cross
 * a millisecond bus), FETCH (serve a slave-resident Stage 4
 * library entry in <= 20-byte chunks; the entry is stored as a
 * compact PK3 record — see library_slave.h — and EXPANDED into
 * the master's fetch image in RAM on first request, so the
 * master assembles and executes exactly the image it has always
 * consumed, and this chip still never runs a test).
 *
 * TWO power gates are fitted on this chip (6-gate design): Q9,
 * the VCC switch for contact 16 (T1) — CJ2301 (P-channel, active
 * LOW) on PC0 — and Q2, the VCC switch for contact 13 (T4) —
 * CJ2301 on PD0. Each has a 100 kohm pull-up holding it OFF
 * whenever this chip is in reset. Both gate latches are
 * preloaded HIGH (OFF) before the pins become outputs, before
 * any bus activity (plan §6 bring-up rule). The remaining gates
 * (VCC contact 1 and all three GND switches) live on the master.
 *
 * Safety rule (plan §5, protocol layer): if no valid frame of any
 * kind arrives for 500 ms, force ALL_OFF — every channel Hi-Z and
 * the gate OFF. A bad-CRC frame gets silence, never a reply.
 *
 * Second layer (plan §5): the hardware IWDG runs from boot at
 * ≈ 500 ms nominal, fed once per main-loop pass. If this firmware
 * itself hangs with the VCC gate on — the case the protocol
 * watchdog cannot catch, because its check lives in the loop that
 * hung — the IWDG resets the chip; every pin returns to input and
 * the gate's pull-up drops Q9.
 *
 * The channels only ever pull/drive through 330 ohm; the gates
 * are the only things here that can power the DUT, and they are
 * driven exclusively by apply_gates() below.
 */
#ifndef SLAVE_BUILD
#error "slave.c must be built with -DSLAVE_BUILD=1 (see its Makefile)"
#endif
#include "ch32fun.h"
#include <stdint.h>
#include <string.h>
#include "pinmap_poc.h"
#include "bus.h"
#include "channels.h"
#include "library_slave.h" /* GENERATED slave-resident library
                            * images (tools/gen_library.py) */

#define BUTTON_PIN PC1 /* press = LOW, internal pull-up (plan App. A) */
#define GATE_VCC16_PIN PC0 /* Q9 gate: CJ2301 VCC C16 (T1), active
                            * LOW, 100k pull-up = OFF at reset */
#define GATE_VCC13_PIN PD0 /* Q2 gate: CJ2301 VCC C13 (T4), active
                            * LOW, 100k pull-up = OFF at reset */

static uint8_t cur_mode[NCHAN]; /* shadow, for the watchdog state check */
static uint8_t wd_tripped;      /* sticky: watchdog forced ALL_OFF (POLL status) */
static uint8_t gate_bits;       /* the applied GATE_BIT_* mask (SET_GATES state) */

/* The ONLY writer of the gate pins after gate_init(). The byte
 * is the complete desired gate state: bit set = that VCC switch
 * ON (gate driven LOW, P-channel). */
static void apply_gates(uint8_t bits)
{
	bits &= (uint8_t)(GATE_BIT_VCC16 | GATE_BIT_VCC13);
	funDigitalWrite(GATE_VCC16_PIN, (bits & GATE_BIT_VCC16) ? FUN_LOW : FUN_HIGH);
	funDigitalWrite(GATE_VCC13_PIN, (bits & GATE_BIT_VCC13) ? FUN_LOW : FUN_HIGH);
	gate_bits = bits;
}

/*
 * Plan §6 bring-up: the port clocks are already on (funGpioInitAll
 * ran first); preload the output latches to OFF — HIGH for these
 * P-channel gates — BEFORE setting the pins to output mode. The
 * latches reset to 0, so enabling output mode first would drive
 * the gates LOW and apply VCC before anything else in the system
 * ran.
 */
static void gate_init(void)
{
	funDigitalWrite(GATE_VCC16_PIN, FUN_HIGH); /* OFF */
	funDigitalWrite(GATE_VCC13_PIN, FUN_HIGH); /* OFF */
	funPinMode(GATE_VCC16_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	funPinMode(GATE_VCC13_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	gate_bits = 0;
}

/* IWDG CTLR key values (CH32V003 reference manual; the vendored
 * header names only the write-access key, IWDG_WriteAccess_Enable
 * = 0x5555). */
#define IWDG_KEY_RELOAD 0xAAAA /* feed: reload the counter */
#define IWDG_KEY_ENABLE 0xCCCC /* start the watchdog */

/*
 * Plan §5 layer (b): the hardware IWDG, the backstop for THIS
 * chip hanging with the VCC gate on.
 *
 * Timeout arithmetic: the IWDG counts the internal LSI,
 * ≈ 128 kHz nominal on the CH32V003 (the 40 kHz figure in an
 * earlier draft of this comment was the STM32 LSI — wrong
 * part). Prescaler IWDG_Prescaler_64 (/64, ch32v003hw.h) gives
 * a 128 000 / 64 = 2000 Hz counter clock; reload 1000 gives
 * 1000 / 2000 = 0.50 s nominal. At the LSI's tolerance extremes
 * the timeout stays inside the master's 1 s GND hold (§6): a
 * fast LSI only fires sooner, and a slow one (~100 kHz)
 * stretches it to 1000 / (100 000 / 64) ≈ 0.64 s.
 *
 * Bring-up order (Claude, review of 3fd5533): enable the LSI
 * and wait for it to be ready BEFORE programming the watchdog.
 * The PVU/RVU wait below can only complete once the LSI is
 * clocking the register updates; on a cold boot the LSI may
 * not be running yet, and waiting on STATR first could hang
 * the slave at boot with the watchdog never started.
 *
 * Feeding is once per main-loop pass, which suffices because
 * every blocking wait in the loop is ≤ 100 ms — in fact far
 * under: bus_recv is called in 20 ms slices, the longest reply
 * frame is ~4 ms of bit-banged TX, and the longest command
 * action (RELTEST) is microseconds. A healthy loop therefore
 * feeds at tens of Hz; only a genuine hang starves the IWDG.
 * Once started, the IWDG cannot be stopped except by reset.
 */
static void iwdg_init(void)
{
	RCC->RSTSCKR |= RCC_LSION;              /* LSI on ... */
	while (!(RCC->RSTSCKR & RCC_LSIRDY)) { } /* ... and ready */
	IWDG->CTLR = IWDG_WriteAccess_Enable; /* unlock PSCR / RLDR */
	IWDG->PSCR = IWDG_Prescaler_64;
	IWDG->RLDR = 1000;
	while (IWDG->STATR & (IWDG_PVU | IWDG_RVU)) { } /* updates latched */
	IWDG->CTLR = IWDG_KEY_RELOAD;
	IWDG->CTLR = IWDG_KEY_ENABLE;
}

static void iwdg_feed(void)
{
	IWDG->CTLR = IWDG_KEY_RELOAD;
}

static void apply_all_off(void)
{
	apply_gates(0); /* VCC off before anything else (plan §6) */
	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) cur_mode[i] = CHMODE_HIZ;
}

static int all_hiz(void)
{
	for (int i = 0; i < NCHAN; i++)
		if (cur_mode[i] != CHMODE_HIZ) return 0;
	return 1;
}

static void reply(uint8_t cmd, const uint8_t *pay, uint8_t len)
{
	/* Plan §5: a response starts >= 200 us after the master's frame
	 * ends. bus_recv() returns just after the CRC byte's stop bit,
	 * so 300 us from here is safely past that line. */
	Delay_Us(300);
	bus_send(cmd, pay, len);
}

/* ------------------------------------------------------------------ */
/* PK3 record expansion (library_slave.h)                              */
/*                                                                     */
/* A slave-resident entry is stored as a compact record; the image   */
/* the master fetches — [total u16][npairs u8][qpack u32][pairs      */
/* u32 x n][base NUL][label NUL][PK1 stream] — is built here, in     */
/* RAM, the first time an entry is requested, and chunks are         */
/* served from the buffer. Expansion is a pure function of the       */
/* record bytes (gen_library.py proves every record expands to       */
/* the same image the old per-entry image store held), and it        */
/* happens once per candidate: the ~ms it takes is invisible next    */
/* to a bus-paced scan.                                              */

#define IMG_MAX 320 /* the master's fetch buffer (main.c) */
static uint8_t  img_buf[IMG_MAX];
static int      img_idx = -1; /* entry expanded in img_buf; -1 = none */
static uint16_t img_total;    /* valid while img_idx >= 0 */

static int pop16(uint16_t m)
{
	int n = 0;
	while (m) { n += (int)(m & 1); m = (uint16_t)(m >> 1); }
	return n;
}

/* Mirror of gen_library.py's unpack_values: bit k of `packed` is
 * the value of the mask's k-th set bit (ascending). */
static uint16_t unpack_values(uint16_t mask, uint32_t packed)
{
	uint16_t v = 0;
	int k = 0;
	for (int pin = 0; pin < 16; pin++) {
		if (mask & (uint16_t)(1u << pin)) {
			if ((packed >> k) & 1u) v |= (uint16_t)(1u << pin);
			k++;
		}
	}
	return v;
}

/* Records lie in index order in S4S_IMAGE; S4S_LEN[i] is
 * entry i's record length in bytes (0 when the entry is
 * master-resident), so a record starts at the sum of the
 * lengths before it and ends S4S_LEN[i] bytes later. */
static const uint8_t *rec_ptr(unsigned idx)
{
	const uint8_t *p = S4S_IMAGE;
	for (unsigned j = 0; j < idx; j++)
		p += S4S_LEN[j];
	return p;
}

static const uint8_t *rec_end(unsigned idx)
{
	return rec_ptr(idx) + S4S_LEN[idx];
}

/* Read one packed pair at *pp (mask u16 LE + values packed
 * onto the mask's set bits), advance *pp past it, and return
 * the pair as (mask << 16) | values. */
static uint32_t read_packed_pair(const uint8_t **pp)
{
	const uint8_t *p = *pp;
	uint16_t mask = (uint16_t)(p[0] | ((uint16_t)p[1] << 8));
	p += 2;
	int nb = (pop16(mask) + 7) / 8;
	uint32_t packed = 0;
	for (int b = 0; b < nb; b++)
		packed |= (uint32_t)p[b] << (8 * b);
	p += nb;
	*pp = p;
	return ((uint32_t)mask << 16) | unpack_values(mask, packed);
}

/* The idx-th pair of the form-P shared pool (S4S_POOL is a run
 * of packed pairs, self-delimiting, so this walks). Expansion
 * runs once per entry and is cached, so the walk is cheap. */
static uint32_t pool_pair(unsigned idx)
{
	const uint8_t *p = S4S_POOL;
	uint32_t pair = 0;
	for (unsigned i = 0; i <= idx; i++)
		pair = read_packed_pair(&p);
	return pair;
}

/* Shared tail of the form-S and form-P expansions: the base,
 * label and PK1 stream follow the pair items in the record
 * and in the image alike, so copy them verbatim, then fill
 * the header (total, npairs, qpack from the record). */
static uint16_t img_finish(unsigned np, const uint8_t *p,
                           const uint8_t *rend, const uint8_t *rec)
{
	unsigned rest = (unsigned)(rend - p);
	if (7 + 4 * np + rest > IMG_MAX) return 0;
	memcpy(img_buf + 7 + 4 * np, p, rest);
	memcpy(img_buf + 3, rec + 2, 4); /* qpack, same byte order */
	img_buf[2] = (uint8_t)np;
	{
		uint16_t total = (uint16_t)(7 + 4 * np + rest);
		img_buf[0] = (uint8_t)(total & 0xFF);
		img_buf[1] = (uint8_t)(total >> 8);
		return total;
	}
}

/* Form S: [0x53][npairs][qpack][packed pairs][base][label][stream]
 * — unpack the pairs, copy qpack / strings / stream verbatim. */
static uint16_t img_expand_s(const uint8_t *rec, const uint8_t *rend)
{
	unsigned np = rec[1];
	if (np > 56) return 0;
	const uint8_t *p = rec + 6;
	uint8_t *w = img_buf + 7;
	for (unsigned i = 0; i < np; i++) {
		uint32_t pair = read_packed_pair(&p);
		w[0] = (uint8_t)(pair & 0xFF);
		w[1] = (uint8_t)((pair >> 8) & 0xFF);
		w[2] = (uint8_t)((pair >> 16) & 0xFF);
		w[3] = (uint8_t)((pair >> 24) & 0xFF);
		w += 4;
	}
	return img_finish(np, p, rend, rec);
}

/* Form P: [0x50][npairs][qpack][bitmap][items][base][label]
 * [stream] — like form S, but the bitmap (bit i = pair i, in
 * dictionary order) marks items that are one-byte references
 * into the shared pool instead of literal packed pairs. */
static uint16_t img_expand_p(const uint8_t *rec, const uint8_t *rend)
{
	unsigned np = rec[1];
	if (np > 56) return 0;
	const uint8_t *bitmap = rec + 6;
	const uint8_t *p = bitmap + (np + 7) / 8;
	uint8_t *w = img_buf + 7;
	for (unsigned i = 0; i < np; i++) {
		uint32_t pair;
		if ((bitmap[i >> 3] >> (i & 7)) & 1) {
			if (*p >= S4S_NPOOL) return 0;
			pair = pool_pair(*p++);
		} else {
			pair = read_packed_pair(&p);
		}
		w[0] = (uint8_t)(pair & 0xFF);
		w[1] = (uint8_t)((pair >> 8) & 0xFF);
		w[2] = (uint8_t)((pair >> 16) & 0xFF);
		w[3] = (uint8_t)((pair >> 24) & 0xFF);
		w += 4;
	}
	return img_finish(np, p, rend, rec);
}

/* Form T: [0x54][set_mask][exp_mask][nsteps][base][label]
 * [bitstream] — a fixed-mask combinational entry stored as its
 * truth table. Two passes over the bitstream: collect the
 * (mask, values) pairs and order them exactly as the packer
 * orders a dictionary (use count desc, first reference breaks
 * ties), then emit the PK1 stream against that dictionary. */
static uint32_t t_pair[56];
static uint8_t  t_cnt[56];
static uint16_t t_first[56];
static uint32_t t_sorted[56];

typedef struct { const uint8_t *d; uint32_t pos; } bitrd_t;

static unsigned bitrd_get(bitrd_t *r, int n)
{
	unsigned v = 0;
	for (int k = 0; k < n; k++) {
		v |= (unsigned)((r->d[r->pos >> 3] >> (r->pos & 7)) & 1) << k;
		r->pos++;
	}
	return v;
}

/* Decode one form-T step; returns the PK1 opcode (1=SET, 2=EXP,
 * 3=EXPZ) and the step's dictionary pair, or -1 on a bad tag. */
static int t_step(bitrd_t *r, uint16_t setm, uint16_t expm,
                  uint32_t *pair)
{
	int op = (int)bitrd_get(r, 2);
	if (op == 0) {
		unsigned pv = bitrd_get(r, pop16(setm));
		*pair = ((uint32_t)setm << 16) | unpack_values(setm, pv);
		return 1;
	}
	if (op == 1) {
		unsigned pv = bitrd_get(r, pop16(expm));
		*pair = ((uint32_t)expm << 16) | unpack_values(expm, pv);
		return 2;
	}
	if (op == 2) {
		*pair = (uint32_t)expm << 16;
		return 3;
	}
	return -1;
}

static uint16_t img_expand_t(const uint8_t *rec)
{
	uint16_t setm = (uint16_t)(rec[1] | ((uint16_t)rec[2] << 8));
	uint16_t expm = (uint16_t)(rec[3] | ((uint16_t)rec[4] << 8));
	uint16_t nsteps = (uint16_t)(rec[5] | ((uint16_t)rec[6] << 8));
	const uint8_t *base = rec + 7;
	const uint8_t *label = base + strlen((const char *)base) + 1;
	const uint8_t *bits = label + strlen((const char *)label) + 1;

	/* Pass 1: collect the pairs with counts and first refs. */
	unsigned np = 0;
	{
		bitrd_t r = { bits, 0 };
		for (unsigned s = 0; s < nsteps; s++) {
			uint32_t pair;
			if (t_step(&r, setm, expm, &pair) < 0) return 0;
			unsigned i = 0;
			while (i < np && t_pair[i] != pair) i++;
			if (i == np) {
				if (np >= 56) return 0;
				t_pair[np] = pair;
				t_cnt[np] = 1;
				t_first[np] = (uint16_t)s;
				np++;
			} else {
				t_cnt[i]++;
			}
		}
	}
	/* Dictionary order: use count desc, first reference asc —
	 * the packer's order_pairs(), via selection. */
	{
		uint8_t used[56] = { 0 };
		for (unsigned k = 0; k < np; k++) {
			unsigned best = np; /* none chosen yet */
			for (unsigned i = 0; i < np; i++) {
				if (used[i]) continue;
				if (best == np || t_cnt[i] > t_cnt[best] ||
				    (t_cnt[i] == t_cnt[best] &&
				     t_first[i] < t_first[best]))
					best = i;
			}
			used[best] = 1;
			t_sorted[k] = t_pair[best];
		}
	}

	/* Layout: header, pairs, strings, then the stream. */
	unsigned strbytes = (unsigned)(bits - base); /* base+label+NULs */
	unsigned hdr = 7 + 4 * np + strbytes;
	if (hdr >= IMG_MAX) return 0; /* the per-step check below
	                               * guards the stream's room */
	img_buf[2] = (uint8_t)np;
	memset(img_buf + 3, 0, 4); /* form T has no COUNT pins: qpack 0 */
	for (unsigned i = 0; i < np; i++) {
		uint8_t *w = img_buf + 7 + 4 * i;
		w[0] = (uint8_t)(t_sorted[i] & 0xFF);
		w[1] = (uint8_t)((t_sorted[i] >> 8) & 0xFF);
		w[2] = (uint8_t)((t_sorted[i] >> 16) & 0xFF);
		w[3] = (uint8_t)((t_sorted[i] >> 24) & 0xFF);
	}
	memcpy(img_buf + 7 + 4 * np, base, strbytes);

	/* Pass 2: emit the PK1 stream against the sorted dictionary. */
	{
		bitrd_t r = { bits, 0 };
		uint8_t *w = img_buf + hdr;
		uint8_t *wend = img_buf + IMG_MAX;
		for (unsigned s = 0; s < nsteps; s++) {
			uint32_t pair;
			int op = t_step(&r, setm, expm, &pair);
			if (op < 0) return 0;
			unsigned idx = 0;
			while (idx < np && t_sorted[idx] != pair) idx++;
			if (idx == np || w + 3 > wend) return 0; /* 2 for the
			                                  * step, 1 for END */
			if (idx < 31) {
				*w++ = (uint8_t)((op << 5) | idx);
			} else {
				*w++ = (uint8_t)((op << 5) | 31);
				*w++ = (uint8_t)(idx - 31);
			}
		}
		*w++ = 0; /* END */
		{
			uint16_t total = (uint16_t)(w - img_buf);
			img_buf[0] = (uint8_t)(total & 0xFF);
			img_buf[1] = (uint8_t)(total >> 8);
			return total;
		}
	}
}

static uint16_t img_expand(unsigned idx)
{
	const uint8_t *rec = rec_ptr(idx);
	if (rec[0] == 0x53) return img_expand_s(rec, rec_end(idx));
	if (rec[0] == 0x50) return img_expand_p(rec, rec_end(idx));
	if (rec[0] == 0x54) return img_expand_t(rec);
	return 0;
}

int main(void)
{
	SystemInit();
	funGpioInitAll(); /* port clocks before any latch preload (§6) */
	gate_init();      /* gate latch OFF before output mode, before
	                   * any bus activity (plan §6 bring-up rule) */
	funAnalogInit();
	/* Plan Rev 6/7: set the ADC prescaler explicitly to /8
	 * (6 MHz from 48 MHz HCLK); funAnalogInit leaves HCLK/2. */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	iwdg_init(); /* plan §5 layer (b) + §6 bring-up step (3):
	              * hardware watchdog on, ≈ 500 ms nominal */

	apply_all_off();
	funPinMode(BUTTON_PIN, GPIO_CNF_IN_PUPD);
	funDigitalWrite(BUTTON_PIN, FUN_HIGH); /* pull-up */
	bus_init();

	frame_t f;
	uint32_t last_valid = bus_now(); /* watchdog epoch (protocol layer) */

	for (;;) {
		iwdg_feed(); /* once per pass; every wait below is ≤ 100 ms
		              * (see iwdg_init), so a live loop always feeds
		              * in time and only a hang starves it */
		int r = bus_recv(&f, 20); /* 20 ms slices keep the watchdog fed */
		if (r == 1) {
			last_valid = bus_now(); /* any valid frame feeds it */
			switch (f.cmd) {
			case CMD_PING: {
				uint8_t ack = BUS_ACK;
				reply(CMD_PING, &ack, 1);
				break;
			}
			case CMD_POLL: {
				/* 2-byte status report (bus.h): the master relays
				 * this to its SWIO console; the slave never prints. */
				uint8_t pay[2];
				pay[0] = (funDigitalRead(BUTTON_PIN) == FUN_LOW) ? 1 : 0;
				pay[1] = (uint8_t)((all_hiz() ? POLL_STATUS_HIZ : 0) |
				                   (wd_tripped ? POLL_STATUS_WDTRIP : 0) |
				                   ((gate_bits & GATE_BIT_VCC16) ? POLL_STATUS_VCC_ON : 0) |
				                   ((gate_bits & GATE_BIT_VCC13) ? POLL_STATUS_VCC13_ON : 0));
				reply(CMD_POLL, pay, 2);
				break;
			}
			case CMD_SET_GATES:
				if (f.len == 1) {
					/* The byte is the full slave-gate state:
					 * bit0 = VCC C16 (T1), bit1 = VCC C13 (T4). */
					apply_gates(f.payload[0]);
					uint8_t ack = BUS_ACK;
					reply(CMD_SET_GATES, &ack, 1);
				}
				break;
			case CMD_RELTEST:
				if (f.len == 1 && f.payload[0] < NCHAN) {
					/* §7 release test, run locally: drive LOW
					 * 10 us, release, sample at ~3 us. The
					 * result is the raw ADC count. */
					uint16_t v = chan_release_test(f.payload[0]);
					cur_mode[f.payload[0]] = CHMODE_HIZ; /* test ends released */
					uint8_t pay[2];
					pay[0] = (uint8_t)(v & 0xFF);
					pay[1] = (uint8_t)(v >> 8);
					reply(CMD_RELTEST, pay, 2);
				}
				break;
			case CMD_SETCH:
				if (f.len == NCHAN) {
					for (int i = 0; i < NCHAN; i++) {
						chan_set(i, f.payload[i]);
						cur_mode[i] = f.payload[i];
					}
					uint8_t ack = BUS_ACK;
					reply(CMD_SETCH, &ack, 1);
				}
				break;
			case CMD_READ: {
				uint8_t pay[17];
				uint8_t levels = 0;
				for (int i = 0; i < NCHAN; i++) {
					uint16_t v = chan_adc(i);
					pay[2 * i] = (uint8_t)(v & 0xFF);
					pay[2 * i + 1] = (uint8_t)(v >> 8);
					if (chan_level(i)) levels |= (uint8_t)(1u << i);
				}
				pay[16] = levels;
				reply(CMD_READ, pay, 17);
				break;
			}
			case CMD_FETCH:
				if (f.len == 3) {
					/* [entry index][offset u16 LE] -> the
					 * image bytes from offset, at most one
					 * payload. The entry's PK3 record is
					 * expanded into img_buf on the first
					 * request for it; chunks are served
					 * from there. Silence for master-
					 * resident entries, failed expansions
					 * and out-of-range offsets. */
					unsigned idx = f.payload[0];
					uint16_t off = (uint16_t)(f.payload[1] |
					               ((uint16_t)f.payload[2] << 8));
					if (idx < S4_NLIB && S4S_LEN[idx] != 0) {
						if ((int)idx != img_idx) {
							img_total = img_expand(idx);
							img_idx = img_total ? (int)idx : -1;
						}
						if (img_idx == (int)idx && off < img_total) {
							uint16_t n = (uint16_t)(img_total - off);
							if (n > BUS_MAX_PAY) n = BUS_MAX_PAY;
							reply(CMD_FETCH, img_buf + off,
							      (uint8_t)n);
						}
					}
				}
				break;
			case CMD_ALL_OFF: {
				apply_all_off();
				uint8_t ack = BUS_ACK;
				reply(CMD_ALL_OFF, &ack, 1);
				break;
			}
			default:
				break; /* unknown command: silence */
			}
		}
		/* r == -1 (bad CRC) and r == 0 (timeout): silence either way. */

		/* Protocol watchdog: 500 ms without a valid frame ->
		 * ALL_OFF (channels Hi-Z AND the VCC gates off). A gate
		 * counts as "not off" even when every channel is Hi-Z:
		 * a powered DUT must never be left behind by a dead bus. */
		if ((!all_hiz() || gate_bits) &&
		    (uint32_t)(bus_now() - last_valid) > BUS_MS(500)) {
			apply_all_off();
			wd_tripped = 1;
		}
	}
}
