/*
 * main.c — Lite-16 POC MASTER (U1, CH32V003F4P6).
 *
 * Stage 0 + Stage 1 of the identification funnel (FIRMWARE-PLAN
 * §7), and nothing else: an unpowered pairwise diode scan over all
 * 16 socket contacts, then a power-map match against the built-in
 * table. No MOSFETs are fitted in this POC, so nothing can power
 * the DUT — the scan only ever moves microamps through 330 ohm.
 *
 * Test polarities are the plan's settled Rev-3 ones:
 *   GND test (primary): return R driven HIGH, X weakly pulled DOWN.
 *     A pin diode to the GND rail carries rail -> diode -> X, so a
 *     clamped X reads HIGH (~4.4 V); an unconnected X follows the
 *     pull to ~0 V. GND-clamp iff Vx > 3.8 V.
 *   VCC test (supporting): R driven LOW, X weakly pulled UP.
 *     Current flows X -> diode -> rail, so a clamped X reads LOW
 *     (~0.6 V); unconnected reads ~5 V. VCC-clamp iff Vx < 1.2 V.
 * (LS inputs have no diode to VCC, so a missing VCC clamp never
 * vetoes a map whose GND signature matches — §7.)
 *
 * Console: the report goes out through ch32fun's SWIO debug
 * printf (FUNCONF_USE_DEBUGPRINTF) on this chip's PD1, carried by
 * the WCH-LinkE and read on the host with `minichlink -T`. There
 * is no UART anywhere in this POC. The data flow is the owner's
 * relay model: the master dispatches tasks over the PC6 bus, the
 * slave replies with status/data, and the master relays
 * everything to SWIO. The slave never prints.
 */
#include "ch32fun.h"
#include <stdint.h>
#include <string.h>
#include "pinmap_poc.h"
#include "bus.h"
#include "channels.h"

/* ------------------------------------------------------------------ */
/* Console: ch32fun's SWIO debug printf (see header comment).
 * ch32fun.c provides printf() but ch32fun.h declares only the
 * mini_* helpers, so printf is declared here. Every report line
 * below is the master relaying its own results and the slave's
 * bus replies to SWIO; the slave itself never prints.            */
int printf(const char *format, ...);

/* ------------------------------------------------------------------ */
/* Bus master: one transaction, <= 3 attempts (plan §5 retry cap).     */

static int bus_cmd(uint8_t cmd, const uint8_t *pay, uint8_t len, frame_t *resp)
{
	for (int attempt = 0; attempt < 3; attempt++) {
		bus_send(cmd, pay, len);
		uint32_t deadline = bus_now() + BUS_MS(10); /* 10 ms response window */
		for (;;) {
			uint32_t remain = deadline - bus_now();
			if ((int32_t)remain <= 0) break;
			frame_t f;
			int r = bus_recv(&f, (uint32_t)(remain / 48000u) + 1u);
			if (r == 1) {
				if (f.cmd == cmd) {
					if (resp) *resp = f;
					return 1;
				}
				/* stray/late frame for another command: keep waiting */
			} else {
				break; /* timeout or bad CRC: retry the whole command */
			}
		}
	}
	return 0;
}

/* ------------------------------------------------------------------ */
/* One 16-contact abstraction over the two chips (§5: U1 mirrors the   */
/* same operations locally). Remote state is shadowed so SETCH is      */
/* only sent when a slave channel actually changes.                    */

static uint8_t shadow_remote[NCHAN];
static int bus_fault; /* set when a slave transaction fails mid-scan */

static int remote_setch(void)
{
	return bus_cmd(CMD_SETCH, shadow_remote, NCHAN, NULL);
}

static void set_contact(int contact, uint8_t mode)
{
	int li = chan_index_of_contact(contact); /* master's own table */
	if (li >= 0) {
		chan_set(li, mode);
		return;
	}
	for (int i = 0; i < NCHAN; i++) {
		if (POC_SLAVE_CONTACTS[i] == contact) {
			if (shadow_remote[i] != mode) {
				shadow_remote[i] = mode;
				if (!remote_setch()) bus_fault = 1;
			}
			return;
		}
	}
}

static uint16_t read_contact(int contact)
{
	int li = chan_index_of_contact(contact);
	if (li >= 0) return chan_adc(li);
	frame_t f;
	if (!bus_cmd(CMD_READ, NULL, 0, &f) || f.len < 17) {
		bus_fault = 1;
		return 0;
	}
	for (int i = 0; i < NCHAN; i++) {
		if (POC_SLAVE_CONTACTS[i] == contact)
			return (uint16_t)(f.payload[2 * i] | (f.payload[2 * i + 1] << 8));
	}
	return 0;
}

static void all_contacts_hiz(void)
{
	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) shadow_remote[i] = CHMODE_HIZ;
	bus_cmd(CMD_ALL_OFF, NULL, 0, NULL);
}

/* ------------------------------------------------------------------ */
/* Stage 0 scan                                                        */

#define GND_CLAMP_MV 3800 /* GND test: clamped X sits ~4.4 V */
#define VCC_CLAMP_MV 1200 /* VCC test: clamped X sits ~0.6 V */
#define SETTLE_US    1000 /* 1 ms: rail charge through a weak pull is slow;
                           * the slave side also reads later than the local
                           * side (bus round trip), so start generous and
                           * shorten only while results stay identical */

static uint16_t gnd_mask[17], vcc_mask[17]; /* per X: bitmask of returns */
static uint8_t  gnd_cnt[17],  vcc_cnt[17];  /* per return R */
static uint8_t  populated[17];
static int      pop_count;

typedef struct { uint8_t test, r, x; uint16_t mv; } clamp_ev_t;
static clamp_ev_t ev[3];
static int ev_n;

/*
 * Bleed the DUT's internal rails before each measurement: the die's
 * VCC rail holds charge from the previous test (its only exits are
 * the same diode paths being measured), so without this one pair's
 * result leans on the pair measured before it. Drive every contact
 * LOW for 1 ms — the rails empty through the lower diodes — then
 * release everything to Hi-Z.
 */
static void discharge_all(void)
{
	for (int i = 0; i < NCHAN; i++) chan_set(i, CHMODE_DRIVE0);
	memset(shadow_remote, CHMODE_DRIVE0, NCHAN);
	if (!remote_setch()) bus_fault = 1;
	Delay_Ms(1);
	chan_all_hiz();
	memset(shadow_remote, CHMODE_HIZ, NCHAN);
	if (!remote_setch()) bus_fault = 1;
}

/* One measurement: discharge, R driven, X pulled, settle, ADC-read X. */
static int measure(int R, int X, int gnd_test)
{
	discharge_all();
	set_contact(R, gnd_test ? CHMODE_DRIVE1 : CHMODE_DRIVE0);
	set_contact(X, gnd_test ? CHMODE_PULLDN : CHMODE_PULLUP);
	Delay_Us(SETTLE_US);
	uint16_t adc = read_contact(X);
	set_contact(X, CHMODE_HIZ);
	/* CH32V003 ADC is 10-bit: full scale is 1023, NOT 4095. The
	 * 4095 scale capped every reading at 1249 mV, which made the
	 * GND test (> 3800 mV) unreachable and the VCC test trigger
	 * on anything below ~4.8 V real. Found by Claude, 2026-12-31. */
	return (int)((uint32_t)adc * 5000u / 1023u);
}

static void record_ev(int test, int R, int X, int mv)
{
	if (ev_n < 3) {
		ev[ev_n].test = (uint8_t)test;
		ev[ev_n].r = (uint8_t)R;
		ev[ev_n].x = (uint8_t)X;
		ev[ev_n].mv = (uint16_t)mv;
		ev_n++;
	}
}

static void run_scan_matrix(void)
{
	memset(gnd_mask, 0, sizeof(gnd_mask));
	memset(vcc_mask, 0, sizeof(vcc_mask));
	memset(gnd_cnt, 0, sizeof(gnd_cnt));
	memset(vcc_cnt, 0, sizeof(vcc_cnt));
	ev_n = 0;
	bus_fault = 0;

	for (int R = 1; R <= 16 && !bus_fault; R++) {
		for (int X = 1; X <= 16 && !bus_fault; X++) {
			if (X == R) continue;
			int mv = measure(R, X, 1); /* GND test */
			if (mv > GND_CLAMP_MV) {
				gnd_mask[X] |= (uint16_t)(1u << (R - 1));
				gnd_cnt[R]++;
				record_ev(1, R, X, mv);
			}
			mv = measure(R, X, 0); /* VCC test */
			if (mv < VCC_CLAMP_MV) {
				vcc_mask[X] |= (uint16_t)(1u << (R - 1));
				vcc_cnt[R]++;
				record_ev(0, R, X, mv);
			}
		}
		set_contact(R, CHMODE_HIZ);
		/* Contacts 9..16 live on the slave: those measurements were
		 * dispatched over the bus and their data relayed back. */
		printf("  return contact %2d : GND-test clamps %2d, VCC-test clamps %2d%s\r\n",
		       R, gnd_cnt[R], vcc_cnt[R],
		       chan_index_of_contact(R) >= 0 ? "" : " (via slave)");
	}
	all_contacts_hiz();
}

/* ------------------------------------------------------------------ */
/* Stage 1 analysis                                                    */

static int in_span(int contact, int span)
{
	if (span == 16) return 1;
	if (span == 14) return contact <= 7 || contact >= 10;
	return contact <= 4 || contact >= 13; /* span 8 */
}

static int contact_to_pin(int contact, int span)
{
	if (!in_span(contact, span)) return -1;
	if (span == 16) return contact;
	if (span == 14) return contact <= 7 ? contact : contact - 2;
	/* Span 8, right side: contact = 16 - 8 + pin (plan App. B
	 * formula), so pin = contact - 8. (Contacts 13..16 = pins
	 * 5..8; pin 8 sits at the top, on contact 16.) */
	return contact <= 4 ? contact : contact - 8;
}

typedef struct { const char *name; uint8_t vcc, gnd, span; } powermap_t;

/* Socket contacts, pin-1-aligned (plan Appendix B). */
static const powermap_t MAPS[] = {
	{ "Standard DIP-16",                 16,  8, 16 },
	{ "Standard DIP-14",                 16,  7, 14 },
	{ "Standard DIP-8 (also CD40107)",   16,  4,  8 },
	{ "74x73 / 74x77",                    4, 13, 14 },
	{ "74x90 / 92 / 93",                  5, 12, 14 }, /* GND = pin 10 -> contact 12 */
	{ "74x76",                            5, 13, 16 },
};
#define NMAPS (sizeof(MAPS) / sizeof(MAPS[0]))

static void analyze_and_report(void)
{
	pop_count = 0;
	for (int c = 1; c <= 16; c++) {
		populated[c] = (uint8_t)(gnd_mask[c] || vcc_mask[c] ||
		                         gnd_cnt[c] || vcc_cnt[c]);
		if (populated[c]) pop_count++;
	}

	if (bus_fault) {
		printf("[SCAN] BUS ERR - slave stopped responding; scan aborted.\r\n");
		return;
	}
	if (pop_count == 0) {
		printf("  No clamps measured on any contact.\r\n");
		printf("[SCAN] No chip detected - socket appears empty.\r\n");
		return;
	}

	/* Package span: smallest standard span containing all populated. */
	int span = 16;
	{
		static const int spans[3] = { 8, 14, 16 };
		for (int s = 0; s < 3; s++) {
			int ok = 1;
			for (int c = 1; c <= 16; c++)
				if (populated[c] && !in_span(c, spans[s])) { ok = 0; break; }
			if (ok) { span = spans[s]; break; }
		}
	}

	/* Common nodes: populated return with the highest clamp count. */
	int gnd_node = 0, vcc_node = 0;
	for (int c = 1; c <= 16; c++) {
		if (!populated[c]) continue;
		if (gnd_node == 0 || gnd_cnt[c] > gnd_cnt[gnd_node]) gnd_node = c;
		if (vcc_node == 0 || vcc_cnt[c] > vcc_cnt[vcc_node]) vcc_node = c;
	}
	if (gnd_cnt[gnd_node] == 0) gnd_node = 0;
	if (vcc_cnt[vcc_node] == 0) vcc_node = 0;

	/* Representative clamp lines (Appendix C: a few, then summary). */
	for (int i = 0; i < ev_n; i++) {
		int pr = contact_to_pin(ev[i].r, span);
		int px = contact_to_pin(ev[i].x, span);
		if (pr < 0 || px < 0) continue;
		printf("  Holding pin %d as return (%s test), pin %d clamps @ %d.%02d V -> diode to pin %d's rail\r\n",
		           pr, ev[i].test ? "GND" : "VCC", px,
		           ev[i].mv / 1000, (ev[i].mv % 1000) / 10, pr);
	}
	if (gnd_node)
		printf("  Lower-rail common node : pin %d  (%d of %d pins clamp to it)\r\n",
		           contact_to_pin(gnd_node, span), gnd_cnt[gnd_node], pop_count - 1);
	else
		printf("  Lower-rail common node : none found  (0 of %d pins clamp to it)\r\n",
		           pop_count - 1);
	if (vcc_node)
		printf("  Upper-rail common node : pin %d  (%d of %d pins clamp to it)\r\n",
		           contact_to_pin(vcc_node, span), vcc_cnt[vcc_node], pop_count - 1);
	else
		printf("  Upper-rail common node : none found  (0 of %d pins clamp to it)\r\n",
		           pop_count - 1);
	printf("  Populated contacts     : %d (DIP-%d span)\r\n", pop_count, span);

	/* Empty (NC / unoccupied) contacts inside the span, as DUT pins. */
	{
		int any = 0;
		printf("  Empty contacts         : ");
		for (int c = 1; c <= 16; c++) {
			if (in_span(c, span) && !populated[c]) {
				printf(any ? ", pin %d" : "pin %d", contact_to_pin(c, span));
				any = 1;
			}
		}
		printf(any ? "\r\n" : "none\r\n");
	}

	printf("[SCAN] Stage 1: power map match\r\n");
	if (gnd_node)
		printf("  GND detected on PIN %d\r\n", contact_to_pin(gnd_node, span));
	else
		printf("  GND node: none found\r\n");
	if (vcc_node)
		printf("  VCC detected on PIN %d\r\n", contact_to_pin(vcc_node, span));
	else
		printf("  VCC node: none found (LS parts have no VCC diode - supporting test only)\r\n");

	const powermap_t *hit = NULL;
	int provisional = 0;
	if (gnd_node && vcc_node) {
		for (unsigned i = 0; i < NMAPS; i++) {
			if (MAPS[i].span == span && MAPS[i].vcc == vcc_node &&
			    MAPS[i].gnd == gnd_node) { hit = &MAPS[i]; break; }
		}
	}
	if (!hit && gnd_node && !vcc_node) {
		/* Plan §7: LS parts have no diode to VCC, so a missing VCC
		 * node must not veto a match. Fall back to the GND
		 * signature alone — but only when (span, GND) names
		 * exactly one map; an ambiguous GND-only signature still
		 * matches nothing. */
		const powermap_t *cand = NULL;
		int n = 0;
		for (unsigned i = 0; i < NMAPS; i++) {
			if (MAPS[i].span == span && MAPS[i].gnd == gnd_node) {
				cand = &MAPS[i];
				n++;
			}
		}
		if (n == 1) { hit = cand; provisional = 1; }
	}

	if (hit) {
		if (provisional)
			printf("  Map = \"%s\" - GND signature match (no VCC-diode signature; the LS-family pattern).\r\n", hit->name);
		else
			printf("  Map = \"%s\" - exact match, no conflicts.\r\n", hit->name);
		printf("[SCAN] POC stops here: powered stages are not fitted in this build.\r\n");
	} else {
		/* Approved rule: the full dump appears only on NO MATCH. */
		printf("  NO MATCH - no known power map has this signature. Full Stage-0 counts:\r\n");
		printf("    contact : GND clamps / VCC clamps (as return) : populated\r\n");
		for (int c = 1; c <= 16; c++) {
			printf("    %7d : %10d / %10d : %s\r\n", c,
			           gnd_cnt[c], vcc_cnt[c], populated[c] ? "yes" : "no");
		}
		printf("[SCAN] Result: NO MATCH. (In the full tester, no power would be applied.)\r\n");
	}
}

static void do_scan(const char *trigger)
{
	printf("\r\n[SCAN] %s - starting identification.\r\n", trigger);
	printf("[SCAN] Stage 0: unpowered census (pairwise diode scan)\r\n");
	run_scan_matrix();
	analyze_and_report();
}

/* ------------------------------------------------------------------ */

int main(void)
{
	SystemInit();
	funGpioInitAll(); /* port clocks before any funPinMode (chan_set) */
	funAnalogInit();
	/* Plan Rev 6/7: ADC prescaler /8 set explicitly (6 MHz). */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) shadow_remote[i] = CHMODE_HIZ;

	bus_init();
	Delay_Ms(50);

	printf("\r\n[BOOT] Master ready.  CH32V003 @ 48 MHz, POC build (unpowered detection only).\r\n");
	printf("[BOOT] Slave check ... ");
	frame_t f;
	if (bus_cmd(CMD_PING, NULL, 0, &f) && f.len >= 1 && f.payload[0] == BUS_ACK) {
		printf("PING -> ACK\r\n[BOOT] Slave ready.\r\n");
		/* Relay the slave's own status report to SWIO (the slave
		 * never prints; the master relays everything it says). */
		frame_t p;
		if (bus_cmd(CMD_POLL, NULL, 0, &p) && p.len >= 1) {
			int pressed = p.payload[0] & 1;
			if (p.len >= 2) {
				uint8_t st = p.payload[1];
				printf("[BOOT] Slave status (relayed via POLL): %s, %s%s.\r\n",
				       (st & POLL_STATUS_HIZ) ? "channels safe" : "channels NOT all Hi-Z",
				       pressed ? "button PRESSED" : "button released",
				       (st & POLL_STATUS_WDTRIP) ? ", watchdog tripped" : "");
			} else {
				printf("[BOOT] Slave status (relayed via POLL): %s (no status byte).\r\n",
				       pressed ? "button PRESSED" : "button released");
			}
		} else {
			printf("[BOOT] Slave status: POLL not answered.\r\n");
		}
	} else {
		printf("NO RESPONSE (check the PC6 bus wire and slave power).\r\n");
	}
	printf("[BOOT] Power switches: not fitted in this POC - the socket is never powered.\r\n");

	uint32_t boot = bus_now();
	int auto_done = 0;
	int press_votes = 0, scan_armed = 1;

	for (;;) {
		/* One free scan 1 s after boot. */
		if (!auto_done && (uint32_t)(bus_now() - boot) > BUS_MS(1000)) {
			auto_done = 1;
			do_scan("Auto scan (1 s after boot)");
		}
		/* POLL at ~20 Hz is also the slave's watchdog feed (§5). */
		if (bus_cmd(CMD_POLL, NULL, 0, &f) && f.len >= 1) {
			int pressed = f.payload[0] & 1;
			if (pressed) {
				if (press_votes < 2) press_votes++;
			} else {
				press_votes = 0;
				scan_armed = 1;
			}
			if (press_votes >= 2 && scan_armed) {
				scan_armed = 0; /* one scan per press */
				do_scan("Button pressed");
			}
		}
		Delay_Ms(48); /* ~20 Hz poll cadence */
	}
}
