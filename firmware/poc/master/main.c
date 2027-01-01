/*
 * main.c — Lite-16 POC MASTER (U1, CH32V003F4P6).
 *
 * The identification funnel (FIRMWARE-PLAN §7): Stage 0 + Stage 1
 * unpowered (pairwise diode scan over all 16 socket contacts, then
 * a power-map match against the built-in table), and — since the
 * powered POC extension — Stages 2 + 3 on the three fitted MOSFET
 * channels (VCC contact 16 on the slave, GND contacts 7/8 here):
 * the §7 fight-probe classification, a loaded fight on the
 * outputs (raw voltages only: the ADC sits on the MCU side of
 * the 330 ohm, so the reading is never classified — see
 * stage3_drive), then the §7 family-signature release test on
 * the pins classified INPUT (so outputs cannot
 * vote on the family), powered only after a match the fitted
 * gates can serve. Stage 4 (functional identification against a
 * small data-driven library: the 74191/192/193 counter cluster
 * and the common DIP-14 gates) runs last, in the same powered
 * session. See the powered-stages section below for the safety
 * shape; the short version is that power_on() is the only way any
 * gate turns on, and it is reachable only from a qualifying match.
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
int snprintf(char *buffer, unsigned int buffer_len, const char *format, ...);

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

static int pin_to_contact(int pin, int span)
{
	if (span == 16) return pin;
	if (span == 14) return pin <= 7 ? pin : pin + 2;
	return pin <= 4 ? pin : pin + 8; /* span 8 */
}

/* ------------------------------------------------------------------ */
/* Powered stages (Stage 2 + Stage 3) — POC extension.                 */
/*                                                                     */
/* Exactly three of the design's nine MOSFETs are fitted in this       */
/* build (pinmap-v4.csv):                                              */
/*   Q9  VCC -> contact 16, CJ2301, gate = SLAVE PC0 (active LOW,      */
/*       100k pull-up = OFF at reset) — driven via CMD_SET_GATES.      */
/*   Q6  GND -> contact 8,  CJ2302, gate = MASTER PD0 (active HIGH,    */
/*       100k pull-down = OFF at reset).                               */
/*   Q5  GND -> contact 7,  CJ2302, gate = MASTER PC3 (active HIGH,    */
/*       100k pull-down = OFF at reset).                               */
/* PD0 / PC3 are not DUT channels on the master and PC0 is not a       */
/* DUT channel on the slave (pinmap_poc.h), so gate pins never         */
/* collide with the channel tables. F1 (PTC) is in the 5 V feed.       */
/*                                                                     */
/* Safety shape (plan §6): power_on() below is the ONLY function       */
/* that can turn any gate ON, and run_powered_stages() calls it        */
/* only after a Stage-1 match (exact, or the §7 GND-unique             */
/* provisional) on a map the fitted gates can serve. GND on            */
/* first, VCC off first — in every path including faults; the          */
/* single documented exception is the fault path, where the            */
/* master's GND stays on for up to 1 s while the slave's 500 ms        */
/* protocol watchdog guarantees its VCC gate drops. Powered            */
/* time is hard-bounded at 30 s from power_on (Stage 4 included).      */

#define GATE_GND8_PIN PD0 /* Q6 gate (master, active HIGH) */
#define GATE_GND7_PIN PC3 /* Q5 gate (master, active HIGH) */

/* Bring-up (plan §6): port clocks are already on (funGpioInitAll
 * ran first); preload both latches LOW (OFF for these N-channel
 * gates) BEFORE setting the pins to output mode. Called once
 * from main(), before the first scan and before any bus use of
 * the gates. */
static void gates_master_init(void)
{
	funDigitalWrite(GATE_GND8_PIN, FUN_LOW);
	funDigitalWrite(GATE_GND7_PIN, FUN_LOW);
	funPinMode(GATE_GND8_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	funPinMode(GATE_GND7_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
}

/* The ONLY writer of the master's gate pins after init. Only
 * contacts 7 and 8 have gates fitted; anything else is a no-op
 * (the servable-map check keeps such contacts out entirely). */
static void gate_gnd_set(int contact, int on)
{
	/* Braces are load-bearing: funDigitalWrite is a macro that
	 * expands to a braced block, so a braceless if/else chain
	 * around it does not compile. */
	if (contact == 8) {
		funDigitalWrite(GATE_GND8_PIN, on ? FUN_HIGH : FUN_LOW);
	} else if (contact == 7) {
		funDigitalWrite(GATE_GND7_PIN, on ? FUN_HIGH : FUN_LOW);
	}
}

static const powermap_t *pwr_map; /* map currently applied */
static int      pwr_active;       /* one of our gates is on */
static uint32_t pwr_since;        /* bus_now() at power_on */
#define PWR_LIMIT_MS 30000        /* hard bound on powered time
                                   * (30 s covers Stage 4's vectors) */

static int read_mv(int contact)
{
	return (int)((uint32_t)read_contact(contact) * 5000u / 1023u);
}

/*
 * Fresh-ack rule (plan §6): a SET_GATES is only believed once a
 * POLL that was SENT AFTER it reports the slave's gate latch in
 * the requested state (POLL_STATUS_VCC_ON). The bus is
 * single-master and the slave speaks only when spoken to, so
 * that reply cannot predate the SET_GATES it confirms.
 */
static int gates_confirm_vcc(int want_on)
{
	frame_t f;
	if (!bus_cmd(CMD_POLL, NULL, 0, &f) || f.len < 2) return 0;
	return ((f.payload[1] & POLL_STATUS_VCC_ON) != 0) == !!want_on;
}

static int gates_set_vcc(int on)
{
	uint8_t b = on ? GATE_BIT_VCC16 : 0;
	frame_t f;
	if (!bus_cmd(CMD_SET_GATES, &b, 1, &f) ||
	    f.len < 1 || f.payload[0] != BUS_ACK)
		return 0;
	return gates_confirm_vcc(on);
}

/*
 * Fault removal (plan §6 bus-error rule, POC form): channels
 * Hi-Z at once; the master's GND gate STAYS ON while VCC-off is
 * retried for up to 1 s — the slave's protocol watchdog drops
 * its gate within 500 ms of its last valid frame regardless —
 * then GND goes off last. Used for bus faults, unconfirmed gate
 * states and rail faults while powered.
 */
static void power_abort(const char *tag)
{
	all_contacts_hiz();
	uint32_t t0 = bus_now();
	int confirmed = 0;
	while ((uint32_t)(bus_now() - t0) < BUS_MS(1000)) {
		if (gates_set_vcc(0)) { confirmed = 1; break; }
		Delay_Ms(10);
	}
	if (pwr_map) gate_gnd_set(pwr_map->gnd, 0);
	pwr_active = 0;
	printf("[SCAN] %s - power removed under fault rules (VCC %s, GND held, then released).\r\n",
	       tag, confirmed ? "off, confirmed"
	                      : "unconfirmed - the slave watchdog drops it within 500 ms");
}

/* Normal removal: VCC off first (confirmed), then GND (§6). */
static void power_off(void)
{
	if (!pwr_active) return;
	all_contacts_hiz(); /* §6: channels Hi-Z before power removal */
	if (!gates_set_vcc(0)) {
		power_abort("BUS ERR - VCC-off unconfirmed during power_off");
		return;
	}
	gate_gnd_set(pwr_map->gnd, 0);
	pwr_active = 0;
	printf("  Power off: VCC contact 16 OFF (confirmed), GND contact %d OFF.\r\n",
	       pwr_map->gnd);
}

/*
 * The ONLY path that turns any gate ON. The caller guarantees a
 * Stage-1 match on a servable map. Order is the §6 rule:
 * channels Hi-Z, GND on, 1 ms settle, VCC on, fresh-ack confirm.
 * Any failure lands in the fault-removal path.
 */
static int power_on(const powermap_t *m)
{
	all_contacts_hiz(); /* all channels Hi-Z before any gate moves */
	pwr_map = m;
	pwr_since = bus_now();
	gate_gnd_set(m->gnd, 1); /* GND first, every map (§6) */
	pwr_active = 1;
	Delay_Ms(1);             /* §6 settle */
	printf("  GND contact %d ON (%s).\r\n", m->gnd,
	       m->gnd == 8 ? "master PD0" : "master PC3");
	if (!gates_set_vcc(1)) {
		power_abort("BUS ERR - VCC gate state unconfirmed during power-on");
		return 0;
	}
	printf("  VCC contact 16 ON (slave PC0) - confirmed fresh via POLL.\r\n");
	return 1;
}

static int power_expired(void)
{
	return pwr_active &&
	       (uint32_t)(bus_now() - pwr_since) > BUS_MS(PWR_LIMIT_MS);
}

/* §7 release test for any contact, in millivolts (-1 on bus
 * failure). Slave-side pins run the timed sequence on the slave
 * (CMD_RELTEST): the ~3 us sample point cannot be orchestrated
 * over a millisecond bus. */
static int release_test_mv(int contact)
{
	int li = chan_index_of_contact(contact);
	if (li >= 0)
		return (int)((uint32_t)chan_release_test(li) * 5000u / 1023u);
	for (int i = 0; i < NCHAN; i++) {
		if (POC_SLAVE_CONTACTS[i] == contact) {
			uint8_t idx = (uint8_t)i;
			frame_t f;
			if (!bus_cmd(CMD_RELTEST, &idx, 1, &f) || f.len < 2) {
				bus_fault = 1;
				return -1;
			}
			uint16_t adc = (uint16_t)(f.payload[0] |
			                          (f.payload[1] << 8));
			return (int)((uint32_t)adc * 5000u / 1023u);
		}
	}
	return -1;
}

#define RELEASE_LS_MV     500  /* §7 verdict threshold ~0.5 V */
#define RELEASE_LS_MAX_MV 3800 /* §7: an LS input floats to at most
                                * ~3.6 V; a node above this after
                                * release is being DRIVEN high — not
                                * an input signature, excluded */

/* Pin classes recorded by Stage 3, consumed by the Stage-2
 * family verdict: the release test runs only on INPUT pins. */
#define PINCLS_POWER  0
#define PINCLS_INPUT  1
#define PINCLS_OUTPUT 2
#define PINCLS_NC     3

/* Stage-3 by-products consumed by the family verdict and by
 * Stage 4's name composition. out_high[pin] records which rail a
 * classified OUTPUT was holding (1 = HIGH, 0 = LOW) so the loaded
 * fight knows which way to push. There is deliberately no
 * output-drive classification: while a channel DRIVES against a
 * DUT output, the channel's ADC reads the MCU side of the 330 ohm,
 * not the DUT pin (see stage3_drive), so the loaded voltages are
 * recorded raw and never turned into a family verdict. fam_class
 * is the release-test family, reset at the top of
 * run_powered_stages(). */
static uint8_t out_high[17];

#define FAM_NONE  0
#define FAM_LS    1
#define FAM_CMOS  2
#define FAM_MIXED 3
static int fam_class;

static void stage2_census(const powermap_t *m, int span)
{
	/* §7 rail-collapse check FIRST, before the census, so a
	 * short is cut in ~ms instead of after 16 reads and prints:
	 * read the delivered rail at the power contacts and abort
	 * if it is out of bounds. The ADC reference is the tester's
	 * own 5 V rail, so the reading is the voltage actually
	 * delivered at the contact — it sees the drop across the
	 * MOSFET/PTC path, not a sagging bench supply. The check
	 * detects a near-dead short pulling the delivered rail
	 * down — that is ALL it detects; it is not current
	 * protection (the PTC and the 330 ohm channels are). The
	 * 4.0 V / 0.5 V bounds are POC guard values: the plan
	 * specifies the check, not the numbers. */
	int vcc_mv = read_mv(m->vcc);
	int gnd_mv = read_mv(m->gnd);
	printf("  Delivered rail: VCC contact reads %d.%02d V, GND contact reads %d.%02d V.\r\n",
	       vcc_mv / 1000, (vcc_mv % 1000) / 10,
	       gnd_mv / 1000, (gnd_mv % 1000) / 10);
	if (bus_fault) {
		power_abort("BUS ERR - slave stopped answering at the rail check");
		return;
	}
	if (vcc_mv < 4000 || gnd_mv > 500) {
		power_abort("RAIL FAULT - delivered rail out of bounds (short or open gate)");
		return;
	}

	/* Then the read-only census: every channel Hi-Z, read the
	 * whole span, in DUT pin order. */
	printf("  Pin voltages (powered, all channels Hi-Z):\r\n");
	for (int pin = 1; pin <= span; pin++) {
		int c = pin_to_contact(pin, span);
		int mv = read_mv(c);
		printf("  PIN %2d : %d.%02d V\r\n", pin,
		       mv / 1000, (mv % 1000) / 10);
	}
	if (bus_fault) {
		power_abort("BUS ERR - slave stopped answering during the powered census");
		return;
	}
}

/*
 * Family signature (plan §7 Stage 2): the release test, run ONLY
 * on pins Stage 3 classified INPUT. An output sitting LOW
 * re-drives LOW after release and reads < 0.5 V —
 * indistinguishable from a CMOS input — so release-testing every
 * pin would let a chip's own outputs vote against its inputs
 * (an LS part's outputs would call it CMOS, and the verdict for
 * exactly the parts this tester exists to catch would come out
 * "mixed"). Classification therefore runs first and this test
 * never touches a known output — which is also strictly safer:
 * known outputs are never driven LOW at all.
 */
static void stage2_family(const powermap_t *m, int span,
                          const uint8_t *pin_class)
{
	printf("  Release test (family signature, INPUT pins only): drive LOW 10 us, sample at ~3 us, threshold 0.50 V.\r\n");
	int ls = 0, cmos = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		int c = pin_to_contact(pin, span);
		if (c == m->vcc || c == m->gnd) continue;
		if (pin_class[pin] != PINCLS_INPUT) continue;
		int mv = release_test_mv(c);
		if (mv < 0 || bus_fault) {
			power_abort("BUS ERR - slave stopped answering during the release test");
			return;
		}
		const char *band;
		if (mv >= RELEASE_LS_MV && mv <= RELEASE_LS_MAX_MV) {
			ls++;
			band = "sources current - LS-class input";
		} else if (mv > RELEASE_LS_MAX_MV) {
			band = "driven HIGH - output-like, not an input signature";
		} else {
			cmos++;
			band = "leakage only - CMOS-class input";
		}
		printf("  PIN %2d : %d.%02d V at ~3 us -> %s\r\n",
		       pin, mv / 1000, (mv % 1000) / 10, band);
		if (power_expired()) {
			printf("  Power time limit (%d s) reached - removing power.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return;
		}
	}
	if (!pwr_active) return;
	if (ls && !cmos) {
		fam_class = FAM_LS;
		printf("  Family: per-pin input currents consistent with 74LS (inputs source ~0.36 mA class).\r\n");
	} else if (cmos && !ls) {
		fam_class = FAM_CMOS;
		/* The release test cannot split HC from CD4000, and
		 * neither can the Stage-3 loaded fight: while a
		 * channel drives, its ADC reads the MCU side of the
		 * 330 ohm, not the DUT pin (see stage3_drive). The
		 * CMOS verdict is therefore reported plain. */
		printf("  Family: per-pin input currents consistent with CMOS - 74HC / CD4000 (inputs leak <= 1 uA class; the release test does not split HC from CD4000).\r\n");
	} else if (ls && cmos) {
		fam_class = FAM_MIXED;
		printf("  Family: indeterminate - mixed input signatures (%d LS-class, %d CMOS-class pins).\r\n", ls, cmos);
	} else {
		fam_class = FAM_NONE;
		printf("  Family: indeterminate - no input signature measured.\r\n");
	}
}

/* §7 fight-probe thresholds — the plan's exact figures. */
#define FIGHT_HIGH_MV 2200 /* before driving 0: fight iff node ABOVE ~2.2 V */
#define FIGHT_LOW_MV   800 /* before driving 1: fight iff node BELOW ~0.8 V */
#define FIGHT_SETTLE_US 200 /* the plan waits ~20 us for the node to
                             * settle against the weak pull; the
                             * Stage-0 bench lesson was that generous
                             * settle never changed a verdict's kind,
                             * so the POC waits 200 us. The thresholds
                             * above are the plan's, unchanged. */

/* Release the pin, pull it TOWARD the value about to be driven,
 * wait, ADC-read (plan §7 Stage 3). Returns millivolts. The POC
 * never actually drives the pin — the probe IS the test. */
static int fight_probe_mv(int contact, int toward_one)
{
	set_contact(contact, toward_one ? CHMODE_PULLUP : CHMODE_PULLDN);
	Delay_Us(FIGHT_SETTLE_US);
	int mv = read_mv(contact);
	set_contact(contact, CHMODE_HIZ);
	return mv;
}

static void stage3_classify(const powermap_t *m, int span,
                            int *n_in, int *n_out, uint8_t *pin_class)
{
	*n_in = 0;
	*n_out = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		int c = pin_to_contact(pin, span);
		if (c == m->vcc) {
			pin_class[pin] = PINCLS_POWER;
			printf("  PIN %2d : VCC       power switch Q9 (slave PC0)\r\n", pin);
			continue;
		}
		if (c == m->gnd) {
			pin_class[pin] = PINCLS_POWER;
			printf("  PIN %2d : GND       power switch %s\r\n", pin,
			       m->gnd == 8 ? "Q6 (master PD0)" : "Q5 (master PC3)");
			continue;
		}
		/* Probe toward 0: a pin holding the node ABOVE 2.2 V
		 * against the pull-down is driving HIGH. */
		int v0 = fight_probe_mv(c, 0);
		if (bus_fault) {
			power_abort("BUS ERR - slave stopped answering during classification");
			return;
		}
		if (v0 > FIGHT_HIGH_MV) {
			(*n_out)++;
			pin_class[pin] = PINCLS_OUTPUT;
			out_high[pin] = 1;
			printf("  PIN %2d : OUTPUT    holds HIGH (%d.%02d V) against pull-down\r\n",
			       pin, v0 / 1000, (v0 % 1000) / 10);
			continue;
		}
		/* Probe toward 1: a pin holding the node BELOW 0.8 V
		 * against the pull-up is driving LOW. */
		int v1 = fight_probe_mv(c, 1);
		if (bus_fault) {
			power_abort("BUS ERR - slave stopped answering during classification");
			return;
		}
		if (v1 < FIGHT_LOW_MV) {
			(*n_out)++;
			pin_class[pin] = PINCLS_OUTPUT;
			out_high[pin] = 0;
			printf("  PIN %2d : OUTPUT    holds LOW (%d.%02d V) against pull-up\r\n",
			       pin, v1 / 1000, (v1 % 1000) / 10);
			continue;
		}
		/* No drive-back on either probe: the pin follows the
		 * pulls. Stage 0 arbitrates the label: a pin WITH diode
		 * structure that follows pulls is an input; a pin with
		 * none is not bonded to the die (NC). A disabled
		 * tri-state output also lands on INPUT here — the known
		 * POC limitation; only functional vectors can split
		 * those, and vectors are later work. */
		if (populated[c]) {
			(*n_in)++;
			pin_class[pin] = PINCLS_INPUT;
			printf("  PIN %2d : INPUT     follows pull, no drive-back\r\n", pin);
		} else {
			pin_class[pin] = PINCLS_NC;
			printf("  PIN %2d : NC/TRI-ST no diode structure in Stage 0, follows pull\r\n", pin);
		}
		if (power_expired()) {
			printf("  Power time limit (%d s) reached - removing power.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return;
		}
	}
}

/*
 * Loaded fight on every pin classified OUTPUT (Stage 3 addition):
 * the channel drives the node the OTHER way through its 330 ohm
 * (a HIGH output is driven LOW and vice versa), settles ~200 us,
 * reads the node, and prints the raw loaded voltage. The fight
 * current is bounded by the 330 ohm at <= 15.2 mA — the
 * Phase-0-proven bound — and each drive lasts ~200 us.
 *
 * The reading is NOT classified, deliberately (Claude, Stage 4
 * review). The channel's ADC sits on the MCU side of the 330 ohm.
 * In the input/pull modes the resistor carries ~uA, so the two
 * sides of it sit within a millivolt of each other and the ADC
 * does read the DUT pin — which is why the fight-probe
 * classification above works. In drive mode ~13 mA flows and
 * ~4.3 V drops across the resistor, so the two sides are
 * different nodes and the ADC reads the MCU's OWN output node
 * (about 0.1–0.3 V when driving LOW, about 4.6–4.9 V when
 * driving HIGH), nearly independent of what the DUT output is
 * doing on the far side. An earlier version of this code banded
 * that reading into "strong (HC-class)" / "weak (CD4000-class)";
 * in fact both families land in the same band each way, so every
 * part read "weak". The genuine HC-vs-CD4000 difference on the
 * MCU side is only ~0.1 V and rests on the GPIO's unspecified
 * output resistance, so it is not used. The raw values are
 * printed for the record only.
 */
static void stage3_drive(int span, const uint8_t *pin_class)
{
	int measured = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		if (pin_class[pin] != PINCLS_OUTPUT) continue;
		int c = pin_to_contact(pin, span);
		set_contact(c, out_high[pin] ? CHMODE_DRIVE0 : CHMODE_DRIVE1);
		Delay_Us(FIGHT_SETTLE_US);
		int mv = read_mv(c);
		set_contact(c, CHMODE_HIZ);
		if (bus_fault) {
			power_abort("BUS ERR - slave stopped answering during the drive measurement");
			return;
		}
		measured++;
		printf("  PIN %2d : loaded drive, MCU-side node reads %d.%02d V (raw, not classified)\r\n",
		       pin, mv / 1000, (mv % 1000) / 10);
		if (power_expired()) {
			printf("  Power time limit (%d s) reached - removing power.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return;
		}
	}
	if (!pwr_active) return;
	if (!measured) {
		printf("  Output drive: not measured - no pins classified OUTPUT.\r\n");
	} else {
		printf("  Output drive: not classified - while driving, the ADC reads the MCU side of the 330 ohm, not the DUT pin; raw values only.\r\n");
	}
}

/* ------------------------------------------------------------------ */
/* Stage 4 — functional identification (data-driven library, in the   */
/* spirit of FIRMWARE-PLAN §8). An entry is a header {kind, base      */
/* number, console label, power-map index, expected INPUT mask,       */
/* expected OUTPUT mask (DUT pin numbers), Q pin list, tri-state      */
/* flag} plus a step table. Step ops are compact structs: SET drives  */
/* listed input pins to levels, PULSE_N pulses one pin, EXPECT reads  */
/* listed pins and compares, EXPECT_Z requires listed pins to be     */
/* high-impedance (follow a weak pull up AND down), COUNT clocks a    */
/* pin and verifies a 4-bit count sequence and its modulus.          */
/*                                                                     */
/* Execution rules (structural, not by convention):                    */
/*  - Stage 4 runs only in the Stage 2/3 powered session, and only    */
/*    for entries whose masks match the Stage-3 classification:      */
/*    exact equality for normal entries, the tri-state rule for      */
/*    the 125/126 (below). A non-matching entry never drives a pin.  */
/*  - The engine can only drive pins in s4_drive_ok, computed per    */
/*    entry as (entry inputs) INTERSECT (pins classified INPUT).     */
/*    s4_drive() refuses anything else, so no step table — however   */
/*    wrong — can drive a pin classified OUTPUT or a power pin.     */
/*  - Slave-side pins are driven/read through the existing bus       */
/*    commands (SETCH/READ), so a slave-side "10 us" pulse is in     */
/*    fact a SETCH round trip (~ms). The counters and gates here    */
/*    are level/edge parts with no minimum clock width anywhere     */
/*    near that, so the stretch is harmless; the plan's locally     */
/*    timed PULSE_N on the owning MCU is a full-design refinement.  */
/*                                                                     */
/* Counter discrimination — the per-hypothesis state table.          */
/* DATASHEET-CORRECTED roles (TI SN74HC191 / SN74HC193 and the       */
/* Nexperia equivalents): all three parts share A=15, B=1, C=10,     */
/* D=9, LOAD̅=11 (asynchronous), QA=3, QB=2, QC=6, QD=7 — the load   */
/* mechanism is IDENTICAL on all three. What changes is pins 4/5/14: */
/*                                                                     */
/*   pin    74191 hypothesis          74192/193 hypothesis           */
/*   4      CTEN̅ enable (H = hold)    CPD down clock (idle H)        */
/*   5      D/U̅ direction             CPU up clock (idle H)          */
/*          (L = up, H = down — TI)                                  */
/*   14     CLK (rising-edge count)   CLR clear (H, asynchronous)    */
/*   12/13  MAX/MIN, RCO̅ outputs      CO̅, BO̅ outputs               */
/*                                                                     */
/* (Two traps from early drafts do NOT exist: LOAD̅ is pin 11 on     */
/* all three, and C/D sit on pins 10/9 on all three. The real traps */
/* are the 4/5/14 role changes above.) Rest state for every entry:  */
/* pin4=H, pin5=H, pin14=L, pin11=H, data=0 — under 191 that reads  */
/* "disabled, no clock"; under 192/193 "clocks idle, no clear, no   */
/* load". Every driven pin is a true input under all three          */
/* hypotheses, so every step is harmless under all three. Two      */
/* independent observations separate the parts:                      */
/*   (1) pin 14's role: load 5 through the common load, pulse pin   */
/*       14 with pin 4 held H — a 192/193 CLEARS (Q=0); a 191       */
/*       HOLDS (Q=5, its clock is inhibited). The 191 entry         */
/*       expects 5, the 192/193 entries expect 0.                   */
/*   (2) the count modulus: COUNT up from 0 wraps at 10 (192) or    */
/*       16 (193); the 191 counts on pin 14 (modulus 16).           */
/* The winner is confirmed both ways: async-load 5 and read it      */
/* back, then count a few steps in the reverse direction. In the    */
/* 191 entry the direction pin (5) is always changed in its own     */
/* SET step while CTEN̅ (pin 4) is HIGH, and CTEN̅ is lowered in a   */
/* separate step after it: the datasheet allows changing D/U̅ only  */
/* while CE̅ or CLK is HIGH (Claude, Stage 4 review).               */
/*                                                                     */
/* Tri-state rule (74HC125/126): at Stage 3 a disabled tri-state     */
/* output classifies as INPUT, so exact mask equality would reject  */
/* the very parts the entries describe. A tri-state entry matches   */
/* when every pin it will drive is classified INPUT and declared an */
/* input, every entry output is classified OUTPUT or INPUT (never  */
/* the reverse, never NC/power), and no classified pin is left      */
/* unexplained. The entries' first steps hold the enables inactive  */
/* and EXPECT_Z every output before anything is enabled, and the    */
/* engine still never drives an entry-declared output pin.          */
/*                                                                     */
/* Accepted residual (Claude, Stage 4 review): that rule is NOT     */
/* airtight. A released open-collector / open-drain output is       */
/* indistinguishable from an input to the Stage-3 classifier — it   */
/* follows pulls exactly as an input does — so such a pin can be    */
/* classified INPUT, be declared an input by a matching entry, and  */
/* be driven by the engine; if the part later pulls it down, the    */
/* two fight through the channel's 330 ohm, which bounds the        */
/* current to ~15 mA. That bound is why the residual is accepted    */
/* rather than engineered away.                                     */

#define PB(p) ((uint16_t)(1u << ((p) - 1)))

enum { OP_END = 0, OP_SET, OP_PULSE_N, OP_EXPECT, OP_EXPECT_Z, OP_COUNT };

typedef struct {
	uint8_t  op;
	uint8_t  pin;     /* OP_PULSE_N / OP_COUNT: clock pin (DUT no.) */
	uint8_t  cnt;     /* OP_PULSE_N: pulses; OP_COUNT: max pulses */
	uint8_t  dir;     /* OP_COUNT: 0 = up, 1 = down */
	uint8_t  exp_mod; /* OP_COUNT: expected modulus; 0 = steps only */
	uint16_t mask;    /* OP_SET / OP_EXPECT / OP_EXPECT_Z: pins */
	uint16_t values;  /* OP_SET / OP_EXPECT: levels */
} step_t;

#define S_SET(m, v)          { OP_SET,      0,   0,    0, 0,    (uint16_t)(m), (uint16_t)(v) }
#define S_PULSE(p, n)        { OP_PULSE_N,  (p), (n),  0, 0,    0, 0 }
#define S_EXP(m, v)          { OP_EXPECT,   0,   0,    0, 0,    (uint16_t)(m), (uint16_t)(v) }
#define S_EXPZ(m)            { OP_EXPECT_Z, 0,   0,    0, 0,    (uint16_t)(m), 0 }
#define S_CNT(p, d, mod, mx) { OP_COUNT,    (p), (mx), (d), (mod), 0, 0 }
#define S_END                { OP_END,      0,   0,    0, 0,    0, 0 }

enum { EK_COUNTER, EK_NAND00, EK_NAND132, EK_AND08, EK_OR32, EK_XOR86,
       EK_NOR02, EK_INV, EK_BUF125, EK_BUF126 };

typedef struct {
	uint8_t     kind;
	const char *base;    /* "193", "00", ... — no family prefix */
	const char *label;   /* candidate-line description */
	uint8_t     map_idx; /* index into MAPS[] */
	uint16_t    in_mask, out_mask; /* DUT pin numbers, bit = pin-1 */
	uint8_t     q[4];    /* COUNT: QA, QB, QC, QD pin numbers */
	uint8_t     tristate;
	const step_t *steps;
} libentry_t;

/* --- Counter step tables (DIP-16, Standard DIP-16 map) ------------ */

#define CTR_IN   (PB(1)|PB(4)|PB(5)|PB(9)|PB(10)|PB(11)|PB(14)|PB(15))
#define CTR_OUT  (PB(2)|PB(3)|PB(6)|PB(7)|PB(12)|PB(13))
#define CTR_Q    (PB(3)|PB(2)|PB(6)|PB(7))
#define CTR_REST (PB(4)|PB(5)|PB(11))            /* clocks idle, no load */
#define CTR_LD5  (PB(15)|PB(10)|PB(4)|PB(5)|PB(11)) /* data = 5, rest held */

static const step_t STEPS_193[] = {
	S_SET(CTR_IN, CTR_REST),
	S_SET(CTR_IN, CTR_LD5),              /* present 5 on A..D */
	S_SET(PB(11), 0),                    /* LOAD̅ assert (async, all three) */
	S_SET(PB(11), PB(11)),               /* LOAD̅ release — Q = 5 */
	S_EXP(CTR_Q, PB(3)|PB(6)),           /* readback: Q = 5 */
	S_SET(PB(14), PB(14)),               /* pin-14 probe: CLR on this part */
	S_SET(PB(14), 0),
	S_EXP(CTR_Q|PB(12)|PB(13), PB(12)|PB(13)), /* Q = 0, CO̅/BO̅ idle HIGH */
	S_CNT(5, 0, 16, 20),                 /* CPU up-count: modulus 16 */
	S_SET(CTR_IN, CTR_LD5),
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),
	S_EXP(CTR_Q, PB(3)|PB(6)),           /* load confirmation: Q = 5 */
	S_PULSE(4, 3),                       /* CPD down-count: 5 -> 4 -> 3 -> 2 */
	S_EXP(CTR_Q, PB(2)),                 /* Q = 2 */
	S_SET(CTR_IN, CTR_REST),
	S_END
};

static const step_t STEPS_192[] = {
	S_SET(CTR_IN, CTR_REST),
	S_SET(CTR_IN, CTR_LD5),
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),
	S_EXP(CTR_Q, PB(3)|PB(6)),
	S_SET(PB(14), PB(14)),
	S_SET(PB(14), 0),
	S_EXP(CTR_Q|PB(12)|PB(13), PB(12)|PB(13)),
	S_CNT(5, 0, 10, 20),                 /* CPU up-count: modulus 10 (BCD) */
	S_SET(CTR_IN, CTR_LD5),
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),
	S_EXP(CTR_Q, PB(3)|PB(6)),
	S_PULSE(4, 3),
	S_EXP(CTR_Q, PB(2)),
	S_SET(CTR_IN, CTR_REST),
	S_END
};

static const step_t STEPS_191[] = {
	S_SET(CTR_IN, CTR_REST),             /* pin4=H (hold), pin5=H (D/U̅=down, level only) */
	S_SET(CTR_IN, CTR_LD5),
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),               /* Q = 5 */
	S_EXP(CTR_Q, PB(3)|PB(6)),
	S_SET(PB(14), PB(14)),               /* CLK edge while CTEN̅ = H: no count */
	S_SET(PB(14), 0),
	S_EXP(CTR_Q, PB(3)|PB(6)),           /* Q still 5 — pin 14 is a clock, not a clear */
	S_SET(CTR_IN, CTR_REST),             /* data back to 0 */
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),               /* Q = 0 */
	S_EXP(CTR_Q, 0),
	/* Direction BEFORE enable, in two separate SET steps (the
	 * 191 datasheet allows changing D/U̅ only while CE̅ or CLK
	 * is HIGH; Claude, Stage 4 review): pin 5 first, while
	 * CTEN̅ (pin 4) is still HIGH... */
	S_SET(CTR_IN, PB(4)|PB(11)),         /* pin5=L D/U̅ = UP (TI), still disabled */
	S_SET(CTR_IN, PB(11)),               /* pin4=L: enable, direction unchanged */
	S_CNT(14, 0, 16, 20),                /* CLK up-count: modulus 16 */
	/* The same discipline on the way to the down-count
	 * confirmation: disable first, then change direction. */
	S_SET(CTR_IN, PB(15)|PB(10)|PB(4)|PB(11)), /* pin4=H: disable, data=5, pin5 still L */
	S_SET(CTR_IN, CTR_LD5),              /* pin5=H D/U̅ = DOWN, while disabled */
	S_SET(PB(11), 0),
	S_SET(PB(11), PB(11)),
	S_EXP(CTR_Q, PB(3)|PB(6)),           /* Q = 5 */
	S_SET(CTR_IN, PB(15)|PB(10)|PB(5)|PB(11)), /* pin4=L: enable; pin5 already H (DOWN) */
	S_PULSE(14, 2),                      /* 5 -> 4 -> 3 */
	S_EXP(CTR_Q, PB(3)|PB(2)),           /* Q = 3 */
	S_SET(CTR_IN, CTR_REST),
	S_END
};

/* --- Quad-gate step tables (DIP-14, Standard DIP-14 map) ---------- */
/* Staggered parallel vectors: in every round the four gates see     */
/* four DIFFERENT input combos, and across the four rounds each gate */
/* sees all of 00/01/10/11 — a bridge between adjacent pins corrupts */
/* at least one gate's combo in at least one round.                  */

#define QG_IN  (PB(1)|PB(2)|PB(5)|PB(6)|PB(9)|PB(10)|PB(12)|PB(13))
#define QG_OUT (PB(3)|PB(4)|PB(8)|PB(11))
/* rounds as (G1,G2,G3,G4) combos: R1 00/01/10/11, R2 01/10/11/00,
 * R3 10/11/00/01, R4 11/00/01/10 */
#define QG_R1 (PB(6)|PB(9)|PB(12)|PB(13))
#define QG_R2 (PB(2)|PB(5)|PB(9)|PB(10))
#define QG_R3 (PB(1)|PB(5)|PB(6)|PB(13))
#define QG_R4 (PB(1)|PB(2)|PB(10)|PB(12))

#define QUAD_STEPS(EXP1, EXP2, EXP3, EXP4) \
	S_SET(QG_IN, QG_R1), S_EXP(QG_OUT, (EXP1)), \
	S_SET(QG_IN, QG_R2), S_EXP(QG_OUT, (EXP2)), \
	S_SET(QG_IN, QG_R3), S_EXP(QG_OUT, (EXP3)), \
	S_SET(QG_IN, QG_R4), S_EXP(QG_OUT, (EXP4)), \
	S_END

static const step_t STEPS_NAND00[] = { QUAD_STEPS(
	PB(3)|PB(4)|PB(8),  PB(3)|PB(4)|PB(11),
	PB(3)|PB(8)|PB(11), PB(4)|PB(8)|PB(11)) };
static const step_t STEPS_AND08[] = { QUAD_STEPS(
	PB(11), PB(8), PB(4), PB(3)) };
static const step_t STEPS_OR32[] = { QUAD_STEPS(
	PB(4)|PB(8)|PB(11), PB(3)|PB(4)|PB(8),
	PB(3)|PB(4)|PB(11), PB(3)|PB(8)|PB(11)) };
static const step_t STEPS_XOR86[] = { QUAD_STEPS(
	PB(4)|PB(8), PB(3)|PB(4), PB(3)|PB(11), PB(8)|PB(11)) };

/* 74HC132: its OWN pinout (Nexperia/TI 74HC132) — gate 2 sits on
 * pins 4/5 -> 6, not 5/6 -> 4. It does not share the 7400 layout,
 * so the 00 and the 132 are split by pinout, not by truth table. */
#define N132_IN  (PB(1)|PB(2)|PB(4)|PB(5)|PB(9)|PB(10)|PB(12)|PB(13))
#define N132_OUT (PB(3)|PB(6)|PB(8)|PB(11))
static const step_t STEPS_NAND132[] = {
	S_SET(N132_IN, PB(5)|PB(9)|PB(12)|PB(13)),  S_EXP(N132_OUT, PB(3)|PB(6)|PB(8)),
	S_SET(N132_IN, PB(2)|PB(4)|PB(9)|PB(10)),  S_EXP(N132_OUT, PB(3)|PB(6)|PB(11)),
	S_SET(N132_IN, PB(1)|PB(4)|PB(5)|PB(13)),  S_EXP(N132_OUT, PB(3)|PB(8)|PB(11)),
	S_SET(N132_IN, PB(1)|PB(2)|PB(10)|PB(12)), S_EXP(N132_OUT, PB(6)|PB(8)|PB(11)),
	S_END
};

/* 74HC02 NOR: mirrored layout (Nexperia 74HC02) — outputs on the
 * corner pins {1,4,10,13}, inputs {2,3,5,6,8,9,11,12}. */
#define N02_IN  (PB(2)|PB(3)|PB(5)|PB(6)|PB(8)|PB(9)|PB(11)|PB(12))
#define N02_OUT (PB(1)|PB(4)|PB(10)|PB(13))
static const step_t STEPS_NOR02[] = {
	S_SET(N02_IN, PB(6)|PB(8)|PB(11)|PB(12)),  S_EXP(N02_OUT, PB(1)),
	S_SET(N02_IN, PB(3)|PB(5)|PB(8)|PB(9)),    S_EXP(N02_OUT, PB(13)),
	S_SET(N02_IN, PB(2)|PB(5)|PB(6)|PB(12)),   S_EXP(N02_OUT, PB(10)),
	S_SET(N02_IN, PB(2)|PB(3)|PB(9)|PB(11)),   S_EXP(N02_OUT, PB(4)),
	S_END
};

/* Hex inverters 74HC04 / 74HC14 / CD40106B: one shared layout. */
#define INV_IN  (PB(1)|PB(3)|PB(5)|PB(9)|PB(11)|PB(13))
#define INV_OUT (PB(2)|PB(4)|PB(6)|PB(8)|PB(10)|PB(12))
static const step_t STEPS_INV[] = {
	S_SET(INV_IN, 0),                    S_EXP(INV_OUT, INV_OUT),
	S_SET(INV_IN, INV_IN),               S_EXP(INV_OUT, 0),
	S_SET(INV_IN, PB(1)|PB(5)|PB(11)),   S_EXP(INV_OUT, PB(4)|PB(8)|PB(12)),
	S_SET(INV_IN, PB(3)|PB(9)|PB(13)),   S_EXP(INV_OUT, PB(2)|PB(6)|PB(10)),
	S_END
};

/* Tri-state buffers 74HC125 (OE̅ active LOW) / 74HC126 (OE active
 * HIGH): one layout (Renesas HD74HC125/126) — OE {1,4,10,13},
 * A {2,5,9,12}, Y {3,6,8,11}. First steps hold the enables
 * INACTIVE and prove Z on every output before enabling anything. */
#define BUF_IN  (PB(1)|PB(2)|PB(4)|PB(5)|PB(9)|PB(10)|PB(12)|PB(13))
#define BUF_OUT (PB(3)|PB(6)|PB(8)|PB(11))
#define BUF_OE  (PB(1)|PB(4)|PB(10)|PB(13))
#define BUF_A   (PB(2)|PB(5)|PB(9)|PB(12))
static const step_t STEPS_BUF125[] = {
	S_SET(BUF_IN, BUF_OE),        S_EXPZ(BUF_OUT),  /* OE̅=H: disabled, A=0 */
	S_SET(BUF_IN, BUF_OE|BUF_A),  S_EXPZ(BUF_OUT),  /* A=1: still Z */
	S_SET(BUF_IN, 0),             S_EXP(BUF_OUT, 0),          /* enabled, A=0 */
	S_SET(BUF_IN, BUF_A),         S_EXP(BUF_OUT, BUF_OUT),    /* A=1 */
	S_SET(BUF_IN, PB(2)|PB(9)),   S_EXP(BUF_OUT, PB(3)|PB(8)), /* stagger */
	S_SET(BUF_IN, BUF_OE),        S_EXPZ(BUF_OUT),  /* disabled again */
	S_END
};
static const step_t STEPS_BUF126[] = {
	S_SET(BUF_IN, 0),             S_EXPZ(BUF_OUT),  /* OE=L: disabled, A=0 */
	S_SET(BUF_IN, BUF_A),         S_EXPZ(BUF_OUT),  /* A=1: still Z */
	S_SET(BUF_IN, BUF_OE),        S_EXP(BUF_OUT, 0),          /* enabled, A=0 */
	S_SET(BUF_IN, BUF_OE|BUF_A),  S_EXP(BUF_OUT, BUF_OUT),    /* A=1 */
	S_SET(BUF_IN, BUF_OE|PB(2)|PB(9)), S_EXP(BUF_OUT, PB(3)|PB(8)),
	S_SET(BUF_IN, 0),             S_EXPZ(BUF_OUT),  /* disabled again */
	S_END
};

/* The library. map_idx: 0 = Standard DIP-16, 1 = Standard DIP-14. */
static const libentry_t LIB[] = {
	{ EK_COUNTER, "193", "counter 193",            0, CTR_IN,  CTR_OUT,  { 3, 2, 6, 7 }, 0, STEPS_193 },
	{ EK_COUNTER, "192", "counter 192",            0, CTR_IN,  CTR_OUT,  { 3, 2, 6, 7 }, 0, STEPS_192 },
	{ EK_COUNTER, "191", "counter 191",            0, CTR_IN,  CTR_OUT,  { 3, 2, 6, 7 }, 0, STEPS_191 },
	{ EK_NAND00,  "00",  "quad 2-input NAND (7400 layout)", 1, QG_IN, QG_OUT, { 0, 0, 0, 0 }, 0, STEPS_NAND00 },
	{ EK_AND08,   "08",  "quad 2-input AND (7400 layout)",  1, QG_IN, QG_OUT, { 0, 0, 0, 0 }, 0, STEPS_AND08 },
	{ EK_OR32,    "32",  "quad 2-input OR (7400 layout)",   1, QG_IN, QG_OUT, { 0, 0, 0, 0 }, 0, STEPS_OR32 },
	{ EK_XOR86,   "86",  "quad 2-input XOR (7400 layout)",  1, QG_IN, QG_OUT, { 0, 0, 0, 0 }, 0, STEPS_XOR86 },
	{ EK_NAND132, "132", "quad 2-input NAND Schmitt (132 layout)", 1, N132_IN, N132_OUT, { 0, 0, 0, 0 }, 0, STEPS_NAND132 },
	{ EK_NOR02,   "02",  "quad 2-input NOR (02 layout)",   1, N02_IN, N02_OUT, { 0, 0, 0, 0 }, 0, STEPS_NOR02 },
	{ EK_INV,     "04",  "hex inverter",           1, INV_IN,  INV_OUT,  { 0, 0, 0, 0 }, 0, STEPS_INV },
	{ EK_BUF125,  "125", "quad tri-state buffer, OE active LOW",  1, BUF_IN, BUF_OUT, { 0, 0, 0, 0 }, 1, STEPS_BUF125 },
	{ EK_BUF126,  "126", "quad tri-state buffer, OE active HIGH", 1, BUF_IN, BUF_OUT, { 0, 0, 0, 0 }, 1, STEPS_BUF126 },
};
#define NLIB (sizeof(LIB) / sizeof(LIB[0]))

/* --- Stage-4 engine ------------------------------------------------ */

static int      s4_span;
static uint16_t s4_cls_in, s4_cls_out; /* Stage-3 classification masks */
static uint16_t s4_drive_ok;  /* pins the running entry may drive:
                               * entry inputs ∩ classified INPUT —
                               * the ONLY pins s4_drive() will touch */
static uint16_t s4_probe_ok;  /* pins EXPECT_Z may pull: the entry's
                               * declared outputs (pulls are not drives,
                               * but they are routed through a checked
                               * helper all the same) */
static uint8_t  s4_level[17]; /* shadow of driven levels, per DUT pin */
static int      s4_modulus;   /* modulus recorded by the last COUNT */

#define S4_LOGIC_MV 2000 /* ADC threshold for reading a DUT output:
                          * LS VOH(min) is 2.7 V and CMOS outputs sit
                          * at the rails, so 2.0 V splits both with
                          * margin. (Digital reads are useless here:
                          * Hi-Z channels are in analog mode, whose
                          * input buffer reads 0.) */

/* The single checked drive path. Returns 0 ok, -1 refused/fault. */
static int s4_drive(int pin, int level)
{
	if (!(s4_drive_ok & PB(pin))) return -1; /* structural refusal */
	set_contact(pin_to_contact(pin, s4_span),
	            level ? CHMODE_DRIVE1 : CHMODE_DRIVE0);
	s4_level[pin] = (uint8_t)(level != 0);
	return bus_fault ? -1 : 0;
}

static int s4_read(int pin)
{
	return read_mv(pin_to_contact(pin, s4_span)) >= S4_LOGIC_MV;
}

static int s4_read_q(const libentry_t *e)
{
	int v = 0;
	for (int i = 0; i < 4; i++)
		if (s4_read(e->q[i])) v |= 1 << i;
	return v;
}

/* One full pulse returning to the starting level: exactly one
 * rising edge per pulse, whichever level the pin rests at (the
 * counters' clocks idle HIGH on 192/193, LOW on the 191's CLK). */
static int s4_pulse(int pin, int n)
{
	for (int i = 0; i < n; i++) {
		int cur = s4_level[pin];
		if (s4_drive(pin, !cur) < 0) return -1;
		Delay_Us(10);
		if (s4_drive(pin, cur) < 0) return -1;
		Delay_Us(10);
		if (bus_fault) return -1;
	}
	return 0;
}

/* Hi-Z check for EXPECT_Z: the pin must FOLLOW a weak pull up
 * (above the plan's 2.2 V fight threshold) and a weak pull down
 * (below 0.8 V). A driven pin holds against one of the pulls. */
static int s4_is_z(int pin)
{
	if (!(s4_probe_ok & PB(pin))) return -1;
	int c = pin_to_contact(pin, s4_span);
	set_contact(c, CHMODE_PULLUP);
	Delay_Us(FIGHT_SETTLE_US);
	int up = read_mv(c);
	set_contact(c, CHMODE_PULLDN);
	Delay_Us(FIGHT_SETTLE_US);
	int dn = read_mv(c);
	set_contact(c, CHMODE_HIZ);
	if (bus_fault) return -1;
	return (up > FIGHT_HIGH_MV && dn < FIGHT_LOW_MV) ? 1 : 0;
}

static void s4_release_entry(const libentry_t *e)
{
	for (int pin = 1; pin <= 16; pin++) {
		if (e->in_mask & PB(pin)) {
			set_contact(pin_to_contact(pin, s4_span), CHMODE_HIZ);
			s4_level[pin] = 0;
		}
	}
}

/* Execute one step. Returns 1 = ok, 0 = expectation failed (entry
 * is a no-match), -1 = bus fault / refused drive. Failure detail
 * is printed as it happens — the bench log should say exactly
 * which step rejected the part. */
static int s4_exec_step(const libentry_t *e, const step_t *s, int idx)
{
	switch (s->op) {
	case OP_SET:
		for (int pin = 1; pin <= 16; pin++) {
			if (!(s->mask & PB(pin))) continue;
			if (s4_drive(pin, (s->values & PB(pin)) != 0) < 0) {
				printf("      step %d SET: drive refused or bus fault on pin %d\r\n", idx, pin);
				return -1;
			}
		}
		return bus_fault ? -1 : 1;
	case OP_PULSE_N:
		if (s4_pulse(s->pin, s->cnt) < 0) {
			printf("      step %d PULSE_N: bus fault on pin %d\r\n", idx, s->pin);
			return -1;
		}
		return 1;
	case OP_EXPECT:
		for (int pin = 1; pin <= 16; pin++) {
			if (!(s->mask & PB(pin))) continue;
			int want = (s->values & PB(pin)) != 0;
			int got = s4_read(pin);
			if (bus_fault) return -1;
			if (got != want) {
				printf("      step %d EXPECT: pin %d reads %d, expected %d\r\n",
				       idx, pin, got, want);
				return 0;
			}
		}
		return 1;
	case OP_EXPECT_Z:
		for (int pin = 1; pin <= 16; pin++) {
			if (!(s->mask & PB(pin))) continue;
			int z = s4_is_z(pin);
			if (z < 0) return -1;
			if (!z) {
				printf("      step %d EXPECT_Z: pin %d is driven, not high-Z\r\n",
				       idx, pin);
				return 0;
			}
		}
		return 1;
	case OP_COUNT: {
		int mod = s->exp_mod ? s->exp_mod : 16;
		int prev = s4_read_q(e);
		if (bus_fault) return -1;
		for (int i = 0; i < s->cnt; i++) {
			if (s4_pulse(s->pin, 1) < 0) return -1;
			int q = s4_read_q(e);
			if (bus_fault) return -1;
			int want = s->dir == 0 ? (prev + 1) % mod
			                       : (prev + mod - 1) % mod;
			if (q != want) {
				printf("      step %d COUNT: after pulse %d Q reads %d, expected %d\r\n",
				       idx, i + 1, q, want);
				return 0;
			}
			if (s->exp_mod &&
			    ((s->dir == 0 && prev == mod - 1 && q == 0) ||
			     (s->dir != 0 && prev == 0 && q == mod - 1))) {
				s4_modulus = mod; /* wrap observed: modulus proven */
				return 1;
			}
			prev = q;
		}
		if (s->exp_mod) {
			printf("      step %d COUNT: no wrap within %d pulses (modulus %d not seen)\r\n",
			       idx, s->cnt, mod);
			return 0;
		}
		return 1; /* steps-only mode: every step incremented right */
	}
	default:
		return 1;
	}
}

static int s4_run_entry(const libentry_t *e)
{
	s4_drive_ok = (uint16_t)(e->in_mask & s4_cls_in);
	s4_probe_ok = e->out_mask;
	s4_modulus = 0;
	memset(s4_level, 0, sizeof(s4_level));
	for (int i = 0; e->steps[i].op != OP_END; i++) {
		int r = s4_exec_step(e, &e->steps[i], i + 1);
		if (r <= 0) {
			s4_release_entry(e);
			return r;
		}
		if (power_expired()) {
			printf("  Power time limit (%d s) reached - removing power.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return -1;
		}
	}
	s4_release_entry(e);
	return 1;
}

/* Pattern gate: may this entry run against this classification? */
static int s4_pattern_match(const libentry_t *e)
{
	if (!e->tristate)
		return e->in_mask == s4_cls_in && e->out_mask == s4_cls_out;
	/* Tri-state rule (see the Stage-4 header comment). */
	if (e->in_mask & ~s4_cls_in) return 0;   /* a driven pin is not INPUT */
	if (e->out_mask & ~(s4_cls_in | s4_cls_out)) return 0; /* output is NC/power/other */
	if (s4_cls_out & ~e->out_mask) return 0; /* an output the entry doesn't declare */
	if (s4_cls_in & ~(e->in_mask | e->out_mask)) return 0; /* an unexplained input */
	return 1;
}

/* Compose the honest name: family from Stage 3, the twin caveats
 * where static vectors cannot split a pair, and class wording
 * (never a bare 74-number) when the family evidence does not
 * support one. The loaded-fight voltages play no part here: they
 * are not a classification (see stage3_drive), so a CMOS match is
 * always class-hedged, never a bare 74HC number. */
static void s4_compose_name(const libentry_t *e, char *buf, unsigned n)
{
	switch (e->kind) {
	case EK_COUNTER:
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS%s", e->base);
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class %s (CMOS family; drive signature does not confirm HC — CD4000 has no such part)", e->base);
		else
			snprintf(buf, n, "74-series %s (family signature indeterminate)", e->base);
		break;
	case EK_INV:
		/* 04 / 14 / 40106 share this layout and one truth table,
		 * and nothing available to this build separates them:
		 * the release test sees only "CMOS", and the loaded
		 * fight cannot classify drive (see stage3_drive). The
		 * full union is listed. */
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS04 / 74LS14 (Schmitt split not available)");
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "hex inverter, CMOS (74HC04 / 74HC14 / CD40106)");
		else
			snprintf(buf, n, "hex inverter (family signature indeterminate)");
		break;
	default: /* numbered gates and buffers */
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS%s", e->base);
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class %s (drive signature indeterminate)", e->label);
		else
			snprintf(buf, n, "%s (family signature indeterminate)", e->label);
		break;
	}
}

static void stage4_identify(const powermap_t *m, int span,
                            const uint8_t *pin_class)
{
	printf("[SCAN] Stage 4: functional identification\r\n");
	s4_span = span;
	s4_cls_in = 0;
	s4_cls_out = 0;
	for (int pin = 1; pin <= span; pin++) {
		if (pin_class[pin] == PINCLS_INPUT)       s4_cls_in  |= PB(pin);
		else if (pin_class[pin] == PINCLS_OUTPUT) s4_cls_out |= PB(pin);
	}

	int eligible = 0, identified = 0;
	for (unsigned i = 0; i < NLIB && pwr_active; i++) {
		const libentry_t *e = &LIB[i];
		if (&MAPS[e->map_idx] != m) continue;   /* wrong power map */
		if (!s4_pattern_match(e)) continue;     /* wrong pin pattern:
		                                         * not one pin driven */
		eligible++;
		printf("  Candidate: %s - running vectors...\r\n", e->label);
		int r = s4_run_entry(e);
		if (bus_fault) {
			power_abort("BUS ERR - slave stopped answering during Stage 4");
			return;
		}
		if (!pwr_active) return; /* power-limit path already acted */
		if (r == 1) {
			/* Re-confirm VCC before printing a name (Claude,
			 * Stage 4 review): a chip that lost VCC mid-run
			 * can be phantom-powered through its inputs, and
			 * a dead chip passes Hi-Z checks — the 125/126
			 * entries end on EXPECT_Z — so a name printed on
			 * an unconfirmed rail could be a phantom verdict.
			 * No name is printed on the abort path. */
			if (!gates_confirm_vcc(1)) {
				power_abort("BUS ERR - VCC lost during Stage 4 (slave watchdog); identification discarded");
				return;
			}
			char name[128];
			s4_compose_name(e, name, sizeof(name));
			if (e->kind == EK_COUNTER && s4_modulus)
				printf("  Identified: %s (COUNT modulus %d confirmed).\r\n",
				       name, s4_modulus);
			else
				printf("  Identified: %s.\r\n", name);
			identified = 1;
			break;
		}
		printf("    -> no match.\r\n");
	}
	if (!pwr_active) return;
	if (!eligible)
		printf("[SCAN] Stage 4: functional ID is not available for this pin pattern in this build.\r\n");
	else if (!identified)
		printf("[SCAN] Stage 4: functional ID found no match - the Stage 0-3 fingerprint above stands as the result.\r\n");
}

static void run_powered_stages(const powermap_t *m, int span)
{
	/* Servable-map gate: the fitted gates reach exactly one VCC
	 * contact (16) and two GND contacts (7, 8). Any other map is
	 * refused here and never powered — this check, on top of
	 * the Stage-1 match requirement, is the whole list of ways
	 * in. There is no other caller of power_on(). */
	if (m->vcc != 16 || (m->gnd != 7 && m->gnd != 8)) {
		printf("[SCAN] Stage 2: SKIPPED - map \"%s\" needs VCC on contact %d, GND on contact %d; this POC fits gates only for VCC contact 16 and GND contacts 7/8.\r\n",
		       m->name, m->vcc, m->gnd);
		printf("[SCAN] No power applied. (The full Lite-16 fits all nine MOSFETs.)\r\n");
		return;
	}

	printf("[SCAN] Stage 2: applying power (GND first, then VCC)\r\n");
	fam_class = FAM_NONE; /* per-scan state for Stages 3/4 */
	if (!power_on(m)) return; /* the abort path already removed power */
	stage2_census(m, span);
	if (pwr_active) {
		uint8_t pin_class[17] = { 0 };
		int n_in = 0, n_out = 0;
		printf("[SCAN] Stage 3: pin classification (fight probe, powered)\r\n");
		stage3_classify(m, span, &n_in, &n_out, pin_class);
		if (pwr_active) {
			/* Loaded fight next, while the classification
			 * is fresh: it loads only known outputs and
			 * records their raw MCU-side voltages. */
			stage3_drive(span, pin_class);
		}
		if (pwr_active) {
			/* Stage 2's family verdict comes after Stage 3 by
			 * design: the release test runs only on the pins
			 * just classified INPUT, so the DUT's own outputs
			 * cannot vote on the family (see stage2_family). */
			stage2_family(m, span, pin_class);
		}
		if (pwr_active) {
			/* Re-confirm the VCC gate before believing any of
			 * the Stage-2/3 results: the slave's protocol
			 * watchdog cuts VCC after 500 ms without a valid
			 * frame, and a long master stall (a slow printf
			 * storm can do it) would otherwise let us report
			 * classifications measured on an unpowered chip. */
			if (!gates_confirm_vcc(1)) {
				power_abort("BUS ERR - VCC lost while powered (slave watchdog); results discarded");
			} else {
				/* Stage 4 in the same powered session, gated
				 * by the re-confirmed rail like everything
				 * else above. */
				stage4_identify(m, span, pin_class);
				if (pwr_active) {
					printf("[SCAN] Result: %d inputs, %d outputs, power map \"%s\".\r\n",
					       n_in, n_out, m->name);
					power_off();
				}
			}
		}
	}
	printf("[SCAN] POC stops here: the funnel ends at Stage 4 in this build (no OLED; three of nine power gates fitted).\r\n");
}

/*
 * Pick a rail's common node from a per-contact clamp-count array
 * (index 0 unused, always 0). The winner must clamp nearly every
 * populated pin (within 3 of pop_count) AND beat the runner-up
 * by more than 3; anything less is stray clamps, not a rail, and
 * yields 0 (no node). Claude's rule, from his review of 3fd5533:
 * a bare argmax lets a stray count of 1 crown a power pin.
 */
static int pick_node(const uint8_t *cnt)
{
	int best = 0, second = 0;
	for (int c = 1; c <= 16; c++) {
		if (cnt[c] > cnt[best])        { second = cnt[best]; best = c; }
		else if (cnt[c] > second)      { second = cnt[c]; }
	}
	if (cnt[best] < pop_count - 3 || cnt[best] < second + 3) return 0;
	return best;
}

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

	/* Common nodes: each rail must WIN clearly (pick_node). A
	 * bare argmax made vcc_node nonzero almost always — a stray
	 * clamp or two anywhere crowned a "VCC node" — which kept
	 * the §7 GND-only fallback below unreachable. */
	int gnd_node = pick_node(gnd_cnt);
	int vcc_node = pick_node(vcc_cnt);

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
	if (!hit && gnd_node && !vcc_node && populated[16]) {
		/* Plan §7: LS parts have no diode to VCC, so a missing VCC
		 * node must not veto a match. Fall back to the GND
		 * signature alone — but only when (span, GND) names
		 * exactly one map, and only when contact 16 is populated
		 * (every map's VCC pin must at least be present on the
		 * die; an unpopulated contact 16 means this is not a
		 * whole, seated part). An ambiguous GND-only signature
		 * still matches nothing. */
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
		/* A qualifying match is the only door into the powered
		 * stages; run_powered_stages itself refuses maps the
		 * fitted gates cannot serve. */
		run_powered_stages(hit, span);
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
	funGpioInitAll(); /* port clocks before any latch preload (§6) */
	gates_master_init(); /* gate latches OFF before output mode,
	                      * before the first scan (plan §6) */
	funAnalogInit();
	/* Plan Rev 6/7: ADC prescaler /8 set explicitly (6 MHz). */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) shadow_remote[i] = CHMODE_HIZ;

	bus_init();
	Delay_Ms(50);

	int boot_power_ok = 1; /* cleared if the slave's VCC gate
	                        * cannot be confirmed OFF at boot */
	printf("\r\n[BOOT] Master ready.  CH32V003 @ 48 MHz, POC build (Stages 0-4, three gates fitted).\r\n");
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
	printf("[BOOT] Power switches fitted: VCC contact 16 (slave PC0), GND contacts 8 (master PD0) / 7 (master PC3). All gates OFF.\r\n");
	/* Gate sanity at boot, fail closed: note whether the
	 * slave's VCC gate reports ON, then ALWAYS send ALL_OFF and
	 * require positive proof — a POLL reply with the VCC bit
	 * clear. No reply, a short reply, or VCC still on all mean
	 * the gate's state is unproven, and an unproven gate
	 * disables scanning entirely: the socket cannot be trusted
	 * unpowered. */
	{
		frame_t g;
		int was_on = bus_cmd(CMD_POLL, NULL, 0, &g) && g.len >= 2 &&
		             (g.payload[1] & POLL_STATUS_VCC_ON);
		if (was_on)
			printf("[BOOT] WARNING: slave reports VCC gate ON at boot - sending ALL_OFF.\r\n");
		bus_cmd(CMD_ALL_OFF, NULL, 0, NULL);
		if (!bus_cmd(CMD_POLL, NULL, 0, &g) || g.len < 2 ||
		    (g.payload[1] & POLL_STATUS_VCC_ON)) {
			printf("[BOOT] BUS ERR - VCC gate cannot be confirmed OFF; scans disabled.\r\n");
			boot_power_ok = 0;
		}
	}

	/* No auto-scan (owner's call): boot only proves the gates
	 * are safe; a scan runs when the button says so. */
	if (boot_power_ok)
		printf("[SCAN] Ready - press the button to start a scan.\r\n");

	int btn_armed = 0; /* set once the button has been seen
	                    * released; a scan needs a fresh
	                    * released -> pressed transition, so a
	                    * button held from boot — or still held
	                    * after a scan — can never retrigger */

	for (;;) {
		/* POLL at ~20 ms cadence reads the button (the reply
		 * carries the U2 PC1 bit) and is also the slave's
		 * watchdog feed (§5). */
		int pressed = -1; /* -1: no answer this pass */
		if (bus_cmd(CMD_POLL, NULL, 0, &f) && f.len >= 1)
			pressed = f.payload[0] & 1;
		if (pressed == 0) {
			btn_armed = 1; /* released: next press is a new press */
		} else if (pressed == 1 && btn_armed && boot_power_ok) {
			/* Debounce: ~30 ms later the press must still be
			 * there. The scan itself is blocking, so presses
			 * during it are never even seen. */
			Delay_Ms(30);
			if (bus_cmd(CMD_POLL, NULL, 0, &f) && f.len >= 1 &&
			    (f.payload[0] & 1)) {
				btn_armed = 0; /* spent until released again */
				do_scan("Button pressed");
			}
		}
		Delay_Ms(20);
	}
}
