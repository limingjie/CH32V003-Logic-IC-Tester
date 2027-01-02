/*
 * main.c — Lite-16 MASTER (U1, CH32V003F4P6).
 *
 * The identification funnel (FIRMWARE-PLAN §7): Stage 0 + Stage 1
 * unpowered (pairwise diode scan over all 16 socket contacts, then
 * a power-map match against the built-in table), and Stages 2 + 3
 * powered through the six
 * MOSFET channels of the 6-gate design (VCC contacts T1/T4 on the
 * slave, B1 here; GND contacts B8/B7/B4 here): the §7 fight-probe
 * classification, then the §7 family-signature release test on
 * the pins classified INPUT (so outputs cannot vote on the
 * family), powered only after a match the fitted gates can
 * serve. Stage 4 (functional identification against a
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
 * is no UART anywhere in this design. The data flow is the owner's
 * relay model: the master dispatches tasks over the PC6 bus, the
 * slave replies with status/data, and the master relays
 * everything to SWIO. The slave never prints.
 */
#include "ch32fun.h"
#include <stdint.h>
#include <string.h>
#include "pinmap.h"
#include "bus.h"
#include "channels.h"
#ifndef DEBUG
#include "oled.h" /* Product build: replaces printf with the
                 * OLED screens; see oled.h. The DEBUG build
                 * (make DEBUG=1) compiles all of this out and
                 * keeps the SWIO console instead. */
static char ui_name[128]; /* Stage 4's v4 name rows, for the
                           * result screen; empty = fingerprint only */
static char ui_func[64];  /* Stage 4's v4 function row for the
                           * result screen (see ui_screen_v4) */
static char ui_snote[24]; /* Stage 4's v4 Schmitt note row
                           * ("SCHMITT NOT TESTABLE" or empty) */
#endif

/* ------------------------------------------------------------------ */
/* Console: ch32fun's SWIO debug printf (see header comment).
 * ch32fun.c provides printf() but ch32fun.h declares only the
 * mini_* helpers, so printf is declared here. Every report line
 * below is the master relaying its own results and the slave's
 * bus replies to SWIO; the slave itself never prints.            */
#ifdef DEBUG
int printf(const char *format, ...);
#endif
int snprintf(char *buffer, unsigned int buffer_len, const char *format, ...);

/* The master IWDG (defined with the gate code below): fed from
 * main-flow progress points across the whole file. */
static void iwdg_feed(void);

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
		if (SLAVE_CONTACTS[i] == contact) {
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
		if (SLAVE_CONTACTS[i] == contact)
			return (uint16_t)(f.payload[2 * i] | (f.payload[2 * i + 1] << 8));
	}
	return 0;
}

/*
 * Resync every channel to Hi-Z, local and shadowed alike.
 * kill_gates=1 also sends CMD_ALL_OFF, whose slave semantics
 * are "channels Hi-Z AND the VCC gates OFF" (bus.h) — what the
 * power paths (power_on / power_off / power_abort, the Stage-0
 * end) want. kill_gates=0 sends a plain CMD_SETCH of all-Hi-Z
 * modes instead and never touches a gate. A powered phase that
 * only needs its channels back (the Stage-3 re-probe) MUST use
 * kill_gates=0: an ALL_OFF there cuts the DUT's VCC mid-session
 * — the 2027-01-01 bench fault ("VCC lost while powered") on
 * every part with an input pin, because the re-probe's channel
 * reset was routed through the gate-killing helper.
 */
static void contacts_hiz(int kill_gates)
{
	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) shadow_remote[i] = CHMODE_HIZ;
	if (kill_gates) {
		bus_cmd(CMD_ALL_OFF, NULL, 0, NULL);
	} else if (!remote_setch()) {
		bus_fault = 1;
	}
}

static void all_contacts_hiz(void)
{
	contacts_hiz(1);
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
	iwdg_feed(); /* per measure: the matrix's progress unit */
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
#ifndef DEBUG
		/* Stage 0 is the long stage: the bar fills by
		 * constant milestones as the census walks the
		 * return contacts — cells 3/7/10/14 at contacts
		 * 4/8/12/16, the counts the old percentage bar
		 * showed at those contacts. The bar is
		 * dirty-checked in oled.h, so a repeated cell
		 * count costs no redraw. */
		if (R == 4) ui_bar(3);
		else if (R == 8) ui_bar(7);
		else if (R == 12) ui_bar(10);
		else if (R == 16) ui_bar(14);
#endif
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

/* Seat geometry: how the part sits in the 16-contact socket.
 * SEAT_STD is the natural seat, pin 1 at B1 (contact 1). The two
 * rotated seats turn a DIP-14 part 180 degrees: SEAT_ROT_T7 has
 * pin 1 at contact 10 (T7), SEAT_ROT_T8 pin 1 at contact 9 (T8).
 * Rotation is what lets the irregular DIP-14 parts share one
 * power pair (VCC T4 / GND B4) in the 6-gate design. */
enum { SEAT_STD = 0, SEAT_ROT_T7, SEAT_ROT_T8 };

typedef struct { const char *name; uint8_t vcc, gnd, span; uint16_t nc; uint8_t seat; } powermap_t;

/* The power maps (6-gate design, owner-adopted 2027-01-01).
 * vcc/gnd are SOCKET CONTACTS. The nc field is a contact bitmask
 * (bit = contact - 1) of contacts that are NC on every part with
 * this map; Stage 1's GND-only fallback uses it to stay unique
 * (see analyze_and_report). Map indices are baked into the
 * Stage-4 library (tools/library_def.py), so the order is part
 * of the format: 0 STD-16, 1 STD-14, 2 DIP-8, 3 rotated 73,
 * 4 rotated 90, 5 CD4049/4050. */
static const powermap_t MAPS[] = {
	{ "Standard DIP-16",  16, 8, 16, 0,      SEAT_STD },
	{ "Standard DIP-14",  16, 7, 14, 0,      SEAT_STD },
	{ "DIP-8 CD40107",    16, 4,  8, 0,      SEAT_STD },
	/* 74HC73 / 74LS73, 74HC77 / 74LS77, 74HC78: VCC pin 4,
	 * GND pin 11 (TI SN74HC73, Hitachi HD74HC77 datasheets).
	 * Rotated (pin 1 at T7): pin 4 lands on contact 13 (T4),
	 * pin 11 on contact 4 (B4). */
	{ "Rotated 73/77/78", 13, 4, 14, 0,      SEAT_ROT_T7 },
	/* 74HC90 / 92 / 93: VCC pin 5, GND pin 10. Rotated the
	 * other way (pin 1 at T8): pin 5 lands on contact 13 (T4),
	 * pin 10 on contact 4 (B4) — the same pair as the 73 seat. */
	{ "Rotated 90/92/93", 13, 4, 14, 0,      SEAT_ROT_T8 },
	/* CD4049B / CD4050B and 74HC4049 / 74HC4050: VDD on pin 1,
	 * VSS on pin 8 (TI SCHS046K / SCHS101D, Nexperia 74HC4049 /
	 * 74HC4050 datasheets), pins 13 and 16 NC. Without the nc
	 * mask, this map's (span 16, GND 8) signature would collide
	 * with Standard DIP-16 in the GND-only fallback below. */
	{ "CD4049 / CD4050",   1, 8, 16, 0x9000, SEAT_STD }, /* contacts 13, 16 */
};
#define NMAPS (sizeof(MAPS) / sizeof(MAPS[0]))

static int pin_to_contact(int pin, int span)
{
	if (span == 16) return pin;
	if (span == 14) return pin <= 7 ? pin : pin + 2;
	return pin <= 4 ? pin : pin + 8; /* span 8 */
}

/* Occupied-contact bitmask (bit = contact - 1) of a seat: the
 * contacts a part in this seat can populate. */
static uint16_t seat_mask(int seat, int span)
{
	if (span == 16) return 0xFFFF;
	if (span == 8)  return 0xF00F; /* contacts 1-4, 13-16 */
	/* span 14: the standard seat and the T7-rotated seat occupy
	 * the same contacts (1-7, 10-16); the T8-rotated seat is
	 * shifted one contact toward the top (2-15). */
	return seat == SEAT_ROT_T8 ? 0x7FFE : 0xFE7F;
}

/* Seat-aware geometry: the powered stages and Stage 4 convert
 * through these, so a part on a rotated seat is driven, read and
 * reported in its own pin numbers. */
static int pin_to_contact_m(const powermap_t *m, int pin)
{
	if (pin < 1 || pin > m->span) return -1;
	switch (m->seat) {
	case SEAT_ROT_T7: return pin <= 7 ? pin + 9 : pin - 7;
	case SEAT_ROT_T8: return pin <= 7 ? pin + 8 : pin - 6;
	default:          return pin_to_contact(pin, m->span);
	}
}

static int contact_to_pin_m(const powermap_t *m, int contact)
{
	if (contact < 1 || contact > 16) return -1;
	if (!((seat_mask(m->seat, m->span) >> (contact - 1)) & 1)) return -1;
	switch (m->seat) {
	case SEAT_ROT_T7: return contact <= 7 ? contact + 7 : contact - 9;
	case SEAT_ROT_T8: return contact <= 8 ? contact + 6 : contact - 8;
	default:          return contact_to_pin(contact, m->span);
	}
}

/* ------------------------------------------------------------------ */
/* Powered stages (Stage 2 + Stage 3).                                */
/*                                                                     */
/* All six of the design's MOSFETs are fitted in this build          */
/* (pinmap-v4.csv, 6-gate design):                                     */
/*   Q9  VCC -> contact 16 (T1), CJ2301, gate = SLAVE PC0 (active      */
/*       LOW, 100k pull-up = OFF at reset) — via CMD_SET_GATES.        */
/*   Q2  VCC -> contact 13 (T4), CJ2301, gate = SLAVE PD0 (active      */
/*       LOW, pull-up = OFF) — via CMD_SET_GATES.                      */
/*   Q1  VCC -> contact 1 (B1),  CJ2301, gate = MASTER PC0 (active     */
/*       LOW, pull-up = OFF).                                          */
/*   Q6  GND -> contact 8 (B8),  CJ2302, gate = MASTER PD0 (active     */
/*       HIGH, 100k pull-down = OFF at reset).                        */
/*   Q5  GND -> contact 7 (B7),  CJ2302, gate = MASTER PC3 (active     */
/*       HIGH, pull-down = OFF).                                       */
/*   Q3  GND -> contact 4 (B4),  CJ2302, gate = MASTER PC5 (active     */
/*       HIGH, pull-down = OFF).                                       */
/* None of the gate pins is a DUT channel on its chip                */
/* (pinmap.h), so gate pins never collide with the channel         */
/* tables. F1 (PTC) is in the 5 V feed. Every contact is               */
/* single-role, so no gate combination can short the rail.             */
/*                                                                     */
/* Safety shape (plan §6): power_on() below is the ONLY function       */
/* that can turn any gate ON, and run_powered_stages() calls it        */
/* only after a Stage-1 match (exact, or the §7 GND-unique             */
/* provisional) on a map the fitted gates can serve. GND on            */
/* first, VCC off first — in every path including faults; the          */
/* single documented exception is the fault path, where the            */
/* master's GND stays on for up to 1 s while the slave's 500 ms        */
/* protocol watchdog guarantees its VCC gates drop. Powered           */
/* time is hard-bounded at 30 s from power_on (Stage 4 included).      */

#define GATE_VCC1_PIN PC0 /* Q1 gate (master, P-ch, active LOW) */
#define GATE_GND8_PIN PD0 /* Q6 gate (master, N-ch, active HIGH) */
#define GATE_GND7_PIN PC3 /* Q5 gate (master, N-ch, active HIGH) */
#define GATE_GND4_PIN PC5 /* Q3 gate (master, N-ch, active HIGH) */

/* Bring-up (plan §6): port clocks are already on (funGpioInitAll
 * ran first); preload every latch OFF — HIGH for the P-channel
 * VCC gate, LOW for the N-channel GND gates — BEFORE setting the
 * pins to output mode. Called once from main(), before the first
 * scan and before any bus use of the gates. */
static void gates_master_init(void)
{
	funDigitalWrite(GATE_VCC1_PIN, FUN_HIGH); /* OFF (P-ch) */
	funDigitalWrite(GATE_GND8_PIN, FUN_LOW);  /* OFF (N-ch) */
	funDigitalWrite(GATE_GND7_PIN, FUN_LOW);  /* OFF (N-ch) */
	funDigitalWrite(GATE_GND4_PIN, FUN_LOW);  /* OFF (N-ch) */
	funPinMode(GATE_VCC1_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	funPinMode(GATE_GND8_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	funPinMode(GATE_GND7_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	funPinMode(GATE_GND4_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
}

/* IWDG CTLR key values (CH32V003 reference manual; the vendored
 * header names only the write-access key, IWDG_WriteAccess_Enable
 * = 0x5555). */
#define IWDG_KEY_RELOAD 0xAAAA /* feed: reload the counter */
#define IWDG_KEY_ENABLE 0xCCCC /* start the watchdog */

/*
 * Plan §5 layer (b) for the master — the same hardware IWDG the
 * slave carries, mirrored exactly. The slave's protections
 * (protocol watchdog, its IWDG) can only drop the SLAVE's gates;
 * the master's own VCC gate (Q1, contact B1 — the CD4049/4050
 * map) is beyond their reach, so a master hang with that gate
 * on had no backstop. This is it: on a hang the IWDG resets the
 * chip, every pin returns to input, and the gates' 100k pulls
 * hold all four master gates off.
 *
 * Timeout arithmetic (the slave's, unchanged): the IWDG counts
 * the internal LSI, ≈ 128 kHz nominal; prescaler /64 gives a
 * 2000 Hz counter clock; reload 1000 gives 0.50 s nominal (a
 * slow LSI, ~100 kHz, stretches it to ≈ 0.64 s; a fast one only
 * fires sooner).
 *
 * Bring-up order (Claude, review of 3fd5533 — the slave's
 * lesson): enable the LSI and wait for RCC_LSIRDY BEFORE the
 * STATR PVU/RVU wait, or on a cold boot the updates never latch
 * and the wait spins forever. Started once from main(), right
 * after gates_master_init() has preloaded the gate latches OFF.
 * Once started, the IWDG cannot be stopped except by reset.
 *
 * Feeding is only from main-flow progress points — the idle
 * button poll (per pass), per Stage-0 measure, per Stage-2
 * census read, per fight verdict, per release-test pin, per
 * Stage-4 pulse / step / candidate, and the power_abort retry
 * loop — never from an interrupt or a timer. Worst computed
 * feed gap on the powered paths is one fight verdict on a
 * slave-side pin (6 probes ≈ 18 bus frames ≈ 40 ms healthy; a
 * dead bus fails the verdict at its first frame, ≈ 36 ms) and
 * one power_abort iteration (≈ 82 ms) — both far under half
 * the 0.50 s nominal timeout.
 */
static void iwdg_start(void)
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

/* The ONLY writers of the master's gate pins after init. Only
 * the fitted contacts do anything; anything else is a no-op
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
	} else if (contact == 4) {
		funDigitalWrite(GATE_GND4_PIN, on ? FUN_HIGH : FUN_LOW);
	}
}

/* The master's own VCC gate (Q1, contact 1 / B1): P-channel,
 * LOW = on. The other two VCC gates are the slave's and are
 * driven over the bus (gates_set_vcc). */
static void gate_vcc1_set(int on)
{
	funDigitalWrite(GATE_VCC1_PIN, on ? FUN_LOW : FUN_HIGH);
}

/* Which contacts the fitted gates can serve — every map in the
 * table qualifies; the check stays as the second door in, so a
 * future map without gates is refused, never powered. */
static int map_servable(const powermap_t *m)
{
	return (m->vcc == 16 || m->vcc == 13 || m->vcc == 1) &&
	       (m->gnd == 8 || m->gnd == 7 || m->gnd == 4);
}

/* Gate source / ref strings for the console lines, per map.
 * Macros, not functions: in the product build printf compiles
 * away, and a static function referenced only from printf calls
 * would warn as unused. */
#define gate_src_vcc(m) ((m)->vcc == 16 ? "U2 PC0" : \
                         (m)->vcc == 13 ? "U2 PD0" : "U1 PC0")
#define gate_src_gnd(m) ((m)->gnd == 8 ? "U1 PD0" : \
                         (m)->gnd == 7 ? "U1 PC3" : "U1 PC5")
#define gate_ref_vcc(m) ((m)->vcc == 16 ? "Q9 (U2 PC0)" : \
                         (m)->vcc == 13 ? "Q2 (U2 PD0)" : "Q1 (U1 PC0)")
#define gate_ref_gnd(m) ((m)->gnd == 8 ? "Q6 (U1 PD0)" : \
                         (m)->gnd == 7 ? "Q5 (U1 PC3)" : "Q3 (U1 PC5)")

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
 * the requested state (POLL_STATUS_VCC_ON / _VCC13_ON). The bus
 * is single-master and the slave speaks only when spoken to, so
 * that reply cannot predate the SET_GATES it confirms. For the
 * master's own VCC gate (contact 1) there is no bus: this chip
 * wrote the latch itself, and the write is the state.
 */
static uint8_t last_poll_status; /* payload[1] of the last POLL
                                  * gates_confirm_vcc received */
static int     last_poll_ok;     /* that POLL was answered at all */

static int gates_confirm_vcc(const powermap_t *m, int want_on)
{
	if (m->vcc == 1) return 1; /* local gate: the write is the state */
	frame_t f;
	if (!bus_cmd(CMD_POLL, NULL, 0, &f) || f.len < 2) {
		last_poll_ok = 0;
		return 0;
	}
	last_poll_ok = 1;
	last_poll_status = f.payload[1];
	uint8_t bit = (m->vcc == 13) ? POLL_STATUS_VCC13_ON : POLL_STATUS_VCC_ON;
	return ((f.payload[1] & bit) != 0) == !!want_on;
}

static int gates_set_vcc(const powermap_t *m, int on)
{
	if (m->vcc == 1) {
		gate_vcc1_set(on);
		return gates_confirm_vcc(m, on);
	}
	/* The payload byte is the slave's complete gate state:
	 * turning one VCC gate on turns the other off. They are
	 * never on together — a map has exactly one VCC contact. */
	uint8_t b = 0;
	if (on) b = (m->vcc == 13) ? GATE_BIT_VCC13 : GATE_BIT_VCC16;
	frame_t f;
	if (!bus_cmd(CMD_SET_GATES, &b, 1, &f) ||
	    f.len < 1 || f.payload[0] != BUS_ACK)
		return 0;
	return gates_confirm_vcc(m, on);
}

/*
 * Fault removal (plan §6 bus-error rule, as implemented): channels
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
		iwdg_feed(); /* the 1 s retry loop must not trip the
		              * master's own IWDG mid-abort */
		if (pwr_map && gates_set_vcc(pwr_map, 0)) { confirmed = 1; break; }
		Delay_Ms(10);
	}
	(void)confirmed; /* its only reader is the console line below */
	if (pwr_map) gate_gnd_set(pwr_map->gnd, 0);
	pwr_active = 0;
	/* Fault-rule removal sequence (see the comment above):
	 * VCC off first — retried for up to 1 s — with GND held
	 * on, then GND released last. */
	printf("[SCAN] %s - power removed under fault rules (VCC %s).\r\n",
	       tag, confirmed ? "off, confirmed"
	                      : "unconfirmed - watchdog backstop");
#ifndef DEBUG
	ui_fault(tag);
#endif
}

/*
 * The "VCC lost" aborts (the post-Stage-3 re-confirm and the
 * Stage-4 re-confirm): before removing power, put the evidence
 * on the console — the phase reached and the POLL status byte
 * behind the failed confirm — so one bench run names the cause
 * class. WDTRIP set means the slave's 500 ms protocol watchdog
 * cut the gate (a master stall starved the bus); WDTRIP clear
 * with the VCC bit clear means the gate was commanded off or
 * never latched; "not answered" means the bus itself failed.
 * The byte is snapshotted first: power_abort's own retries
 * POLL again and would overwrite it.
 */
static void vcc_lost_abort(const char *phase, const char *tag)
{
	int ok = last_poll_ok;
	uint8_t st = last_poll_status;
	(void)phase; /* read only by the console lines below */
	(void)st;
	if (ok)
		printf("  VCC re-confirm FAILED (%s): POLL status 0x%02X"
		       " - HIZ %d, WDTRIP %d, VCC T1 %d, VCC T4 %d.\r\n",
		       phase, st,
		       !!(st & POLL_STATUS_HIZ),
		       !!(st & POLL_STATUS_WDTRIP),
		       !!(st & POLL_STATUS_VCC_ON),
		       !!(st & POLL_STATUS_VCC13_ON));
	else
		printf("  VCC re-confirm FAILED (%s): POLL not answered.\r\n",
		       phase);
	power_abort(tag);
}

/* Normal removal: VCC off first (confirmed), then GND (§6). */
static void power_off(void)
{
	if (!pwr_active) return;
	all_contacts_hiz(); /* §6: channels Hi-Z before power removal */
	if (!gates_set_vcc(pwr_map, 0)) {
		power_abort("BUS ERR - VCC-off unconfirmed during power_off");
		return;
	}
	gate_gnd_set(pwr_map->gnd, 0);
	pwr_active = 0;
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
	if (!gates_set_vcc(m, 1)) {
		power_abort("BUS ERR - VCC gate unconfirmed at power-on");
		return 0;
	}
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
		if (SLAVE_CONTACTS[i] == contact) {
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

/* fam_class is the release-test family verdict, consumed by
 * Stage 4's name composition and reset at the top of
 * run_powered_stages(). There is deliberately no output-drive
 * measurement anywhere in this build: while a channel DRIVES
 * against a DUT output, the channel's ADC reads the MCU side of
 * the 330 ohm, not the DUT pin, so a loaded reading can never
 * classify the DUT's drive strength (see the note at the
 * Stage-3 call site in run_powered_stages()). */

#define FAM_NONE  0
#define FAM_LS    1
#define FAM_CMOS  2
#define FAM_MIXED 3
static int fam_class;
/* Pins the release test flagged output-like (drove HIGH on
 * release) although Stage 3 classified them INPUT — recorded
 * by stage2_family(), consumed by the Stage 4 CD4046B
 * predicate (its pin 13 is a tri-state output sitting Hi-Z).
 * Bit (pin - 1) per DUT pin, like PB(). Reset per scan in
 * run_powered_stages(). */
static uint16_t rel_out_mask;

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
	 * 4.0 V / 0.5 V bounds are this build's guard values: the plan
	 * specifies the check, not the numbers. */
	int vcc_mv = read_mv(m->vcc);
	int gnd_mv = read_mv(m->gnd);
	printf("  Rail: VCC %d.%02d V, GND %d.%02d V.\r\n",
	       vcc_mv / 1000, (vcc_mv % 1000) / 10,
	       gnd_mv / 1000, (gnd_mv % 1000) / 10);
	if (bus_fault) {
		power_abort("BUS ERR - no slave reply (rail check)");
		return;
	}
	if (vcc_mv < 4000 || gnd_mv > 500) {
		power_abort("RAIL FAULT - rail out of bounds");
		return;
	}

	/* Then the read-only census: every channel Hi-Z, read the
	 * whole span, in DUT pin order. The reads run (a dead slave
	 * bus must surface here, as bus_fault, before any probing
	 * starts); the per-pin voltage dump is not printed —
	 * Stage 3's fight lines report every pin's behaviour right
	 * after, and the console build is the tight one (fit pass). */
	for (int pin = 1; pin <= span; pin++) {
		int c = pin_to_contact_m(m, pin);
		iwdg_feed(); /* per census pin read */
		(void)read_mv(c);
	}
	if (bus_fault) {
		power_abort("BUS ERR - no slave reply (census)");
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
	/* Family signature: drive each INPUT pin LOW for 10 us,
	 * release it, and sample the node at ~3 us; the verdict
	 * threshold is 0.50 V (see RELEASE_LS_MV). */
	int ls = 0, cmos = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		int c = pin_to_contact_m(m, pin);
		if (c == m->vcc || c == m->gnd) continue;
		if (pin_class[pin] != PINCLS_INPUT) continue;
		iwdg_feed(); /* per release-test pin */
		int mv = release_test_mv(c);
		if (mv < 0 || bus_fault) {
			power_abort("BUS ERR - no slave reply (release test)");
			return;
		}
		const char *band;
		if (mv >= RELEASE_LS_MV && mv <= RELEASE_LS_MAX_MV) {
			ls++;
			band = "TTL-type input";
		} else if (mv > RELEASE_LS_MAX_MV) {
			rel_out_mask |= (uint16_t)(1u << (pin - 1));
			band = "driven HIGH - output-like";
		} else {
			cmos++;
			band = "CMOS-class input";
		}
		(void)band; /* read only by the console line below */
		printf("  PIN %2d : %d.%02d V at ~3 us -> %s\r\n",
		       pin, mv / 1000, (mv % 1000) / 10, band);
		if (power_expired()) {
			printf("  Power limit %d s - power off.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return;
		}
	}
	if (!pwr_active) return;
	if (ls && !cmos) {
		fam_class = FAM_LS;
		/* The release test proves a current-sourcing
		 * TTL-type input — standard TTL, ALS, S and F
		 * parts source input current too, so they would
		 * read the same. "74LS" is the probable read
		 * (it is what the part is marked and what is
		 * commonly stocked), not a proof of the exact
		 * TTL subfamily. */
		printf("  Family: TTL-type inputs (~0.36 mA class) - probably 74LS.\r\n");
	} else if (cmos && !ls) {
		fam_class = FAM_CMOS;
		/* CMOS inputs leak <= 1 uA class, so a released
		 * node stays near 0 V. The release test cannot
		 * split HC from CD4000, and no other measurement
		 * in this build can either (a loaded drive reads
		 * the MCU side of the 330 ohm, not the DUT pin),
		 * so the CMOS verdict is reported plain. */
		printf("  Family: CMOS class (74HC/CD4000).\r\n");
	} else if (ls && cmos) {
		fam_class = FAM_MIXED;
		printf("  Family: mixed (%d TTL-type, %d CMOS).\r\n", ls, cmos);
	} else {
		fam_class = FAM_NONE;
		printf("  Family: no input signature.\r\n");
	}
}

/* §7 fight-probe thresholds — the plan's exact figures. */
#define FIGHT_HIGH_MV 2200 /* before driving 0: fight iff node ABOVE ~2.2 V */
#define FIGHT_LOW_MV   800 /* before driving 1: fight iff node BELOW ~0.8 V */
#define FIGHT_SETTLE_US 200 /* the plan waits ~20 us for the node to
                             * settle against the weak pull; the
                             * Stage-0 bench lesson was that generous
                             * settle never changed a verdict's kind,
                             * so this build waits 200 us. The thresholds
                             * above are the plan's, unchanged. */

/* Release the pin, pull it TOWARD the value about to be driven,
 * wait, ADC-read (plan §7 Stage 3). Returns millivolts. The pin
 * is never actually driven — the probe IS the test.
 * The first conversion after the channel switch is DISCARDED:
 * the ADC sampling capacitor arrives holding the previous
 * channel's voltage, and on a weakly pulled node one conversion
 * may not charge it fully — the same physics the release test's
 * zeroing conversion exists for (channels.h). The throwaway
 * conversion leaves the capacitor at this node's voltage, so
 * the kept conversion starts from the node itself. (For a
 * slave contact the two READCH round trips play the same
 * roles: the first converts — and is dropped — the second is
 * believed.) */
static int fight_probe_mv(int contact, int toward_one)
{
	set_contact(contact, toward_one ? CHMODE_PULLUP : CHMODE_PULLDN);
	Delay_Us(FIGHT_SETTLE_US);
	(void)read_mv(contact); /* first conversion after the switch: dropped */
	int mv = read_mv(contact);
	set_contact(contact, CHMODE_HIZ);
	return mv;
}

static int med3(int a, int b, int c)
{
	if (a > b) { int t = a; a = b; b = t; }
	if (b > c) { int t = b; b = c; c = t; }
	if (a > b) { int t = a; a = b; b = t; }
	return b;
}

/*
 * One pin's fight verdict: 3 probe rounds, majority rule, per
 * direction. A round votes "holds HIGH" when its pull-down
 * probe stays above FIGHT_HIGH_MV and "holds LOW" when its
 * pull-up probe stays below FIGHT_LOW_MV; two of three rounds
 * carry the verdict. A single corrupted conversion — sampling-
 * capacitor carryover is the known suspect — can no longer
 * flip a pin on its own (the 74HC14 bench miss: one output pin
 * of an otherwise clean run classified INPUT on one probe).
 * wrong). Returns 0 on success, -1 on bus fault; the median
 * probe voltages go to *med_v0 / *med_v1 (kept for the
 * caller's optional use; the console fit trim no longer
 * prints them).
 */
static int fight_verdict(int contact, int pin,
                         int *holds_high, int *holds_low,
                         int *med_v0, int *med_v1)
{
	(void)pin; /* was read only by the trimmed console line */
	iwdg_feed(); /* per fight verdict (both Stage-3 passes) */
	int v0[3], v1[3];
	int nh = 0, nl = 0;
	for (int r = 0; r < 3; r++) {
		v0[r] = fight_probe_mv(contact, 0);
		if (bus_fault) return -1;
		v1[r] = fight_probe_mv(contact, 1);
		if (bus_fault) return -1;
		if (v0[r] > FIGHT_HIGH_MV) nh++;
		if (v1[r] < FIGHT_LOW_MV) nl++;
	}
	*holds_high = nh >= 2;
	*holds_low = nl >= 2;
	*med_v0 = med3(v0[0], v0[1], v0[2]);
	*med_v1 = med3(v1[0], v1[1], v1[2]);
	return 0;
}

static void stage3_classify(const powermap_t *m, int span,
                            int *n_in, int *n_out, uint8_t *pin_class)
{
	*n_in = 0;
	*n_out = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		int c = pin_to_contact_m(m, pin);
		if (c == m->vcc) {
			pin_class[pin] = PINCLS_POWER;
			continue;
		}
		if (c == m->gnd) {
			pin_class[pin] = PINCLS_POWER;
			continue;
		}
		/* The fight verdict (3 rounds, majority, per
		 * direction): holding the node ABOVE 2.2 V against
		 * the pull-down is driving HIGH; holding it BELOW
		 * 0.8 V against the pull-up is driving LOW. */
		int hh, hl, mv0, mv1;
		(void)mv0; /* read only by the console lines below */
		(void)mv1;
		if (fight_verdict(c, pin, &hh, &hl, &mv0, &mv1) != 0) {
			power_abort("BUS ERR - no slave reply (classification)");
			return;
		}
		if (hh || hl) {
			(*n_out)++;
			pin_class[pin] = PINCLS_OUTPUT;
			continue;
		}
		/* No drive-back on either probe: the pin follows the
		 * pulls. Stage 0 arbitrates the label: a pin WITH diode
		 * structure that follows pulls is an input; a pin with
		 * none is not bonded to the die (NC). A disabled
		 * tri-state output also lands on one of these two —
		 * its enable pin floated through every probe above,
		 * nothing drove it — which is what the enable-aware
		 * re-probe after this loop repairs. */
		if (populated[c]) {
			(*n_in)++;
			pin_class[pin] = PINCLS_INPUT;
		} else {
			pin_class[pin] = PINCLS_NC;
		}
		if (power_expired()) {
			printf("  Power limit %d s - power off.\r\n",
			       PWR_LIMIT_MS / 1000);
			power_off();
			return;
		}
	}

#ifndef DEBUG
	if (pwr_active) ui_bar(16);
#endif

	/* Enable-aware re-probe (tri-state parts): with every other
	 * pin floating, a tri-state part's outputs can never be
	 * enabled, so a 74HC125 classifies every output INPUT (or
	 * NC) above and no library entry matches — the bench hole
	 * of 2027-01-01 (the probe's idle state is unchanged since
	 * the powered stages were built; the part was simply never
	 * benched). Re-probe the follows-pulls pins (INPUT and NC)
	 * with the INPUT-classified pins driven LOW as a group,
	 * then HIGH as a group. Every tri-state part in the library
	 * enables on one of the two levels — its OE pins are
	 * genuine inputs, so they are in the driven group — and an
	 * output that then drives fights its probe and is
	 * reclassified below. A genuine input cannot fight however
	 * the group sits, and an unbonded pin follows every pull,
	 * so no correct verdict from the first pass can change;
	 * the host sim proves both directions over the whole model
	 * set (tools/sim_stage4.py, honest_classify). Outputs a
	 * group pass cannot reach (open-collector parts needing
	 * mixed per-pin levels: 47, 156, 266) stay INPUT and are
	 * still carried by the Stage-4 tri-state rule. */
	if (pwr_active && *n_in > 0) {
		for (int lvl = 0; lvl <= 1 && pwr_active; lvl++) {
			int grouped = 0;
			for (int pin = 1; pin <= span; pin++) {
				if (pin_class[pin] != PINCLS_INPUT) continue;
				set_contact(pin_to_contact_m(m, pin),
				            lvl ? CHMODE_DRIVE1 : CHMODE_DRIVE0);
				grouped = 1;
			}
			if (bus_fault) {
				power_abort("BUS ERR - no slave reply (classification)");
				return;
			}
			if (!grouped) break;
			for (int pin = 1; pin <= span && pwr_active; pin++) {
				if (pin_class[pin] != PINCLS_INPUT &&
				    pin_class[pin] != PINCLS_NC)
					continue;
				int c = pin_to_contact_m(m, pin);
				int was = pin_class[pin];
				int hh, hl, mv0, mv1;
				(void)mv0; /* read only by the console line below */
				(void)mv1;
				if (fight_verdict(c, pin, &hh, &hl, &mv0, &mv1) != 0) {
					power_abort("BUS ERR - no slave reply (classification)");
					return;
				}
				if (hh || hl) {
					if (was == PINCLS_INPUT) (*n_in)--;
					(*n_out)++;
					pin_class[pin] = PINCLS_OUTPUT;
				} else if (was == PINCLS_INPUT) {
					/* Still an input: restore its group
					 * drive (the probe left it Hi-Z) so
					 * the rest of the pass sees the
					 * full group driven. */
					set_contact(c, lvl ? CHMODE_DRIVE1 : CHMODE_DRIVE0);
				}
				if (power_expired()) {
					printf("  Power limit %d s - power off.\r\n",
					       PWR_LIMIT_MS / 1000);
					power_off();
					return;
				}
			}
			/* Channels back to Hi-Z between group levels —
			 * channels ONLY (contacts_hiz(0)): an ALL_OFF
			 * here would cut the VCC gate mid-session. */
			contacts_hiz(0);
		}
#ifndef DEBUG
		if (pwr_active) ui_bar(17);
#endif
	}
}

/* ------------------------------------------------------------------ */
/* Stage 4 — functional identification (data-driven library, in the   */
/* spirit of FIRMWARE-PLAN §8). An entry is a header {kind, base      */
/* number, console label, power-map index, expected INPUT mask,       */
/* expected OUTPUT mask (DUT pin numbers), Q pin list, tri-state      */
/* flag} plus a step stream. Steps are stored PK1-packed (one shared  */
/* (mask, values) dictionary + a byte stream per entry; the packer    */
/* is tools/gen_library.py, the authoring source is                   */
/* tools/library_def.py) and decoded one at a time into a step_t:     */
/* SET drives listed input pins to levels, PULSE_N pulses one pin,    */
/* EXPECT reads listed pins and compares, EXPECT_Z requires listed    */
/* pins to be high-impedance (follow a weak pull up AND down), COUNT  */
/* clocks a pin and verifies a 4-bit count sequence and its modulus.  */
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
/* Tri-state rule (74HC125/126): a tri-state output that Stage 3     */
/* could not enable classifies as INPUT (Stage 3's enable-aware     */
/* re-probe now drives the enables and recovers most of them as     */
/* OUTPUT; outputs reachable only under mixed per-pin levels — the  */
/* open-collector 47/156/266 — still land here), so exact mask      */
/* equality would reject the very parts the entries describe.       */
/* A tri-state entry matches   */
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

/* A decoded step (the engine's working form). The library stores
 * steps PK1-packed (see the generated data below); s4_decode()
 * expands one packed step into this struct, and s4_exec_step()
 * consumes it exactly as it consumed the old 10-byte structs. */
typedef struct {
	uint8_t  op;
	uint8_t  pin;     /* OP_PULSE_N / OP_COUNT: clock pin (DUT no.) */
	uint8_t  cnt;     /* OP_PULSE_N: pulses; OP_COUNT: max pulses */
	uint8_t  dir;     /* OP_COUNT: 0 = up, 1 = down */
	uint8_t  exp_mod; /* OP_COUNT: expected modulus; 0 = steps only */
	uint16_t mask;    /* OP_SET / OP_EXPECT / OP_EXPECT_Z: pins */
	uint16_t values;  /* OP_SET / OP_EXPECT: levels */
} step_t;

enum { EK_COUNTER, EK_NAND_TWIN, EK_AND08, EK_OR32, EK_XOR86,
       EK_NOR02, EK_INV, EK_BUF125, EK_BUF126, EK_PART, EK_CD };

typedef struct {
	uint8_t     kind;
	const char *base;    /* "193", "00", ... — no family prefix */
	const char *label;   /* candidate-line description */
	uint8_t     map_idx; /* index into MAPS[] */
	uint16_t    in_mask, out_mask; /* DUT pin numbers, bit = pin-1 */
	uint8_t     q[4];    /* COUNT: QA, QB, QC, QD pin numbers */
	uint8_t     tristate;
	const uint8_t *steps; /* PK1 stream (S4_BLOB, or a fetched copy) */
	const uint32_t *dict; /* pair dictionary for steps: S4_DICT for
	                       * master-resident entries, the fetched
	                       * pair table for slave-resident ones */
	/* Name facts (S4_NFLG / S4_TSTRS, audited in
	 * tools/library_def.py): the raw material both name
	 * composers generate from — see s4_compose_name(). */
	uint8_t     ls_exists;     /* a TTL (74LS-class) version exists */
	uint8_t     cmos_exists;   /* a CMOS version exists (0: LS-only) */
	uint8_t     has_twin_x;    /* a cross-series twin exists */
	uint8_t     has_twin_s;    /* a same-series second number exists */
	uint8_t     schmitt_split; /* same-series twin splits on Schmitt */
	uint8_t     clocks;        /* counters: clock inputs 1/2; else 0 */
	const char *twin_x;  /* cross-series twin number (74-numbered
	                      * entries; a CD entry's is its own base) */
	const char *twin_s;  /* same-series second number, or NULL */
} libentry_t;

/* The step tables and the library index live in the generated
 * block below (PK1 packing for the steps themselves; a tuple
 * index — unique (in, out) mask pairs plus per-entry kind /
 * map / tri-state flags — for the rows; PK3 records on the
 * slave for the non-resident entries: see tools/gen_library.py).
 * The tables' design notes (counter discrimination, the staggered
 * quad-gate rounds, the tri-state Z proofs) are in the Stage-4
 * header comment above and in tools/library_def.py. */

/* ==== GENERATED LIBRARY DATA — do not edit by hand.
 * Source: tools/library_def.py, packed by tools/gen_library.py
 * (format PK1 + tuple index + PK3 slave store: see
 * gen_library.py). Regenerate with:
 *   (cd firmware && python3 tools/gen_library.py) */
#define NLIB 143
#define S4_NRES 0
static const uint32_t S4_DICT[] = {
};
static const uint8_t S4_BLOB[] = {

};
static const uint8_t S4_STRS[] = {

};
/* Packed index: S4_TUP holds the unique (in_mask,
 * out_mask) pairs; S4_TIDX[i] selects entry i's pair;
 * S4_FLAGS[i] = kind | map<<4 | tristate<<7. Entries
 * are emitted residents-first: entry i is master-
 * resident iff i < S4_NRES, and S4_MOFF / S4_QPACK
 * are indexed directly by i for those rows (stream
 * offset into S4_BLOB; packed COUNT Q pins). */
static const uint16_t S4_TUP[] = {
	0x6719, 0x1866, 0x1B1B, 0x04A4, 0x0DB6, 0x1209, 0x1515, 0x0AAA,
	0x003F, 0x7F40, 0x7637, 0x0948, 0x037F, 0x7C00, 0x7E3F, 0x0140,
	0x1919, 0x6666, 0x3E00, 0x417F, 0x1E0F, 0x01B0, 0x7E0F, 0x0170,
	0x0C00, 0x737F, 0x007F, 0x7F00, 0x171F, 0x08A0, 0x1C9F, 0x0320,
	0x1B1B, 0x00A0, 0x0C3F, 0x0080, 0x7800, 0x077F, 0x7F0F, 0x0070,
	0x7007, 0x0F78, 0x6E37, 0x1148, 0x1F8B, 0x0030, 0x0183, 0x1E3C,
	0x6F7F, 0x1000, 0x352D, 0x4A52, 0x7F43, 0x003C, 0x077F, 0x7800,
	0x7F4F, 0x0030, 0x6A2B, 0x1554, 0x1803, 0x07BC, 0x19B3, 0x060C,
	0x0F1E, 0x1001, 0x1FB3, 0x000C, 0x1FB3, 0x0004, 0x060C, 0x19B3,
	0x07BC, 0x1803, 0x1E00, 0x617F, 0x6161, 0x1E1E, 0x7000, 0x0F7F,
	0x0600, 0x797F, 0x7779, 0x0806, 0x4007, 0x3F78, 0x6007, 0x1F78,
	0x5B1D, 0x2462, 0x4307, 0x3C78, 0x3078, 0x4F07, 0x6C7C, 0x0303,
	0x6C7C, 0x1301, 0x5A2D, 0x2552, 0x1F8F, 0x0030, 0x1E1F, 0x2160,
	0x1E1F, 0x6160, 0x703F, 0x0F40, 0x4949, 0x3636, 0x3D3D, 0x4242,
	0x1F89, 0x0036, 0x7C1F, 0x0360, 0x641B, 0x0044, 0x680B, 0x1774,
	0x7E7F, 0x0100, 0x5F7F, 0x2000, 0x417F, 0x3E00, 0x617F, 0x1E00,
	0x7000, 0x0E5F, 0x0003, 0x1D34, 0x1F7C, 0x6003, 0x7F7E, 0x0001,
	0x007E, 0x7F01, 0x363E, 0x4941, 0x607F, 0x1F00, 0x2277, 0x1980,
	0x0837, 0x3180, 0x2067, 0x0D80, 0x2061, 0x0D80, 0x2007, 0x0D80,
	0x01BF, 0x1E00, 0x2554, 0x4A2A, 0x0063, 0x0014,
};
static const uint8_t S4_TIDX[] = {
	0x00, 0x00, 0x00, 0x01, 0x01, 0x01, 0x01, 0x02, 0x03, 0x01, 0x01, 0x04,
	0x05, 0x06, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x0D, 0x0E,
	0x0E, 0x0F, 0x10, 0x10, 0x11, 0x12, 0x13, 0x14, 0x14, 0x14, 0x05, 0x15,
	0x16, 0x06, 0x06, 0x17, 0x18, 0x19, 0x1A, 0x1B, 0x06, 0x1C, 0x07, 0x05,
	0x05, 0x0D, 0x0D, 0x1D, 0x1D, 0x1D, 0x1D, 0x1E, 0x1F, 0x20, 0x0F, 0x0F,
	0x1F, 0x1F, 0x1F, 0x1F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x14, 0x26,
	0x27, 0x28, 0x28, 0x29, 0x29, 0x2A, 0x2B, 0x2C, 0x2C, 0x2C, 0x2D, 0x2D,
	0x2E, 0x2F, 0x30, 0x2A, 0x31, 0x01, 0x03, 0x01, 0x02, 0x1F, 0x32, 0x04,
	0x33, 0x34, 0x35, 0x04, 0x14, 0x36, 0x19, 0x08, 0x37, 0x38, 0x39, 0x0A,
	0x00, 0x3A, 0x3B, 0x09, 0x09, 0x3C, 0x3D, 0x3D, 0x1F, 0x20, 0x20, 0x0F,
	0x20, 0x3E, 0x3F, 0x40, 0x41, 0x42, 0x43, 0x44, 0x3D, 0x45, 0x45, 0x34,
	0x46, 0x47, 0x48, 0x47, 0x49, 0x4A, 0x4B, 0x4C, 0x4D, 0x4D, 0x4E,
};
static const uint8_t S4_FLAGS[] = {
	0x00, 0x00, 0x00, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16, 0x97, 0x98, 0x09,
	0x09, 0x09, 0x09, 0x09, 0x09, 0x89, 0x19, 0x09, 0x0A, 0x0A, 0x0A, 0x19,
	0x19, 0x19, 0x19, 0x19, 0x19, 0x09, 0x09, 0x09, 0x09, 0x89, 0x09, 0x09,
	0x19, 0x09, 0x09, 0x19, 0x09, 0x09, 0x89, 0x09, 0x09, 0x89, 0x89, 0x89,
	0x89, 0x89, 0x09, 0x89, 0x89, 0x89, 0x89, 0x19, 0x1A, 0x1A, 0x1A, 0x1A,
	0x1A, 0x1A, 0x1A, 0x1A, 0x1A, 0x1A, 0x1A, 0x1A, 0x1A, 0x0A, 0x0A, 0x0A,
	0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A, 0x0A,
	0x0A, 0x8A, 0x8A, 0x8A, 0x8A, 0x99, 0x99, 0x99, 0x99, 0x99, 0x19, 0x09,
	0x09, 0x09, 0x09, 0x09, 0x09, 0x09, 0x09, 0x09, 0x09, 0x19, 0x09, 0x19,
	0x00, 0x89, 0x09, 0x89, 0x09, 0x09, 0x09, 0x09, 0x1A, 0x1A, 0x1A, 0x1A,
	0x1A, 0x0A, 0x0A, 0x0A, 0x1A, 0x0A, 0x8A, 0x0A, 0x8A, 0x0A, 0x0A, 0x0A,
	0x0A, 0x39, 0x39, 0x39, 0x49, 0x49, 0x49, 0x19, 0x59, 0x59, 0xAA,
};
/* Name facts: S4_NFLG[i] = ls_exists | cmos_exists<<1
 * | twin_x<<2 | twin_s<<3 | schmitt_split<<4 |
 * clocks<<5, from the audited tables in
 * tools/library_def.py. S4_TSTRS is sparse: in
 * index order, one string per stored twin (twin_x
 * for 74-numbered entries only — a CD entry's
 * twin_x is its own base — then twin_s); a row's
 * NFLG bits say how many strings it contributed. */
static const uint8_t S4_NFLG[] = {
	0x47, 0x47, 0x23, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03,
	0x03, 0x07, 0x07, 0x03, 0x07, 0x03, 0x03, 0x03, 0x06, 0x06, 0x06, 0x03,
	0x03, 0x06, 0x03, 0x03, 0x03, 0x03, 0x07, 0x07, 0x03, 0x03, 0x03, 0x03,
	0x03, 0x07, 0x07, 0x03, 0x03, 0x07, 0x07, 0x07, 0x03, 0x03, 0x03, 0x07,
	0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x03, 0x1A, 0x02, 0x02, 0x02,
	0x0A, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x06, 0x02, 0x06,
	0x06, 0x06, 0x06, 0x02, 0x02, 0x02, 0x02, 0x02, 0x06, 0x06, 0x06, 0x06,
	0x02, 0x02, 0x02, 0x06, 0x02, 0x0B, 0x03, 0x03, 0x03, 0x03, 0x01, 0x03,
	0x03, 0x03, 0x07, 0x02, 0x03, 0x03, 0x03, 0x03, 0x01, 0x03, 0x03, 0x03,
	0x23, 0x03, 0x03, 0x03, 0x03, 0x03, 0x06, 0x06, 0x02, 0x06, 0x06, 0x02,
	0x06, 0x02, 0x02, 0x06, 0x06, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02, 0x02,
	0x02, 0x03, 0x03, 0x03, 0x03, 0x01, 0x03, 0x03, 0x06, 0x06, 0x02,
};
static const uint8_t S4_TSTRS[] = {
	0x34, 0x30, 0x31, 0x39, 0x33, 0x00, 0x34, 0x30, 0x31, 0x39, 0x32, 0x00,
	0x34, 0x30, 0x31, 0x36, 0x30, 0x00, 0x34, 0x30, 0x31, 0x36, 0x31, 0x00,
	0x34, 0x30, 0x31, 0x37, 0x35, 0x00, 0x34, 0x30, 0x37, 0x35, 0x00, 0x34,
	0x30, 0x36, 0x33, 0x00, 0x34, 0x35, 0x35, 0x36, 0x00, 0x34, 0x30, 0x31,
	0x36, 0x32, 0x00, 0x34, 0x30, 0x31, 0x36, 0x33, 0x00, 0x34, 0x30, 0x31,
	0x37, 0x34, 0x00, 0x34, 0x30, 0x37, 0x36, 0x00, 0x34, 0x30, 0x31, 0x39,
	0x34, 0x00, 0x34, 0x30, 0x32, 0x35, 0x37, 0x00, 0x34, 0x30, 0x39, 0x33,
	0x00, 0x34, 0x30, 0x37, 0x30, 0x00, 0x33, 0x38, 0x00, 0x34, 0x30, 0x31,
	0x38, 0x32, 0x00, 0x34, 0x30, 0x31, 0x30, 0x32, 0x00, 0x34, 0x30, 0x31,
	0x30, 0x33, 0x00, 0x34, 0x30, 0x34, 0x39, 0x00, 0x34, 0x30, 0x35, 0x30,
	0x00,
};
static const uint16_t S4_MOFF[] = {
};
static const uint32_t S4_QPACK[] = {
};
/* ==== END GENERATED LIBRARY DATA ==== */

/* Unpack index row idx into a working entry. Rows are emitted
 * residents-first: master-resident rows (idx < S4_NRES) resolve
 * against S4_DICT / S4_BLOB / S4_STRS and carry their COUNT Q
 * pins in S4_QPACK; slave rows come back with steps == NULL and
 * are completed by s4_fetch(). */
static void lib_get(unsigned idx, libentry_t *e)
{
	e->in_mask = S4_TUP[2 * S4_TIDX[idx]];
	e->out_mask = S4_TUP[2 * S4_TIDX[idx] + 1];
	{
		uint8_t fl = S4_FLAGS[idx];
		e->kind = (uint8_t)(fl & 0xF);
		e->map_idx = (uint8_t)((fl >> 4) & 7);
		e->tristate = (uint8_t)((fl >> 7) & 1);
	}
	{
		uint8_t nf = S4_NFLG[idx];
		e->ls_exists = (uint8_t)(nf & 1);
		e->cmos_exists = (uint8_t)((nf >> 1) & 1);
		e->has_twin_x = (uint8_t)((nf >> 2) & 1);
		e->has_twin_s = (uint8_t)((nf >> 3) & 1);
		e->schmitt_split = (uint8_t)((nf >> 4) & 1);
		e->clocks = (uint8_t)((nf >> 5) & 3);
	}
	/* Twin strings (sparse S4_TSTRS): in index order, each
	 * row contributed its twin_x string (74-numbered rows
	 * only — a CD row's twin_x is its own base number and
	 * is never stored) and its twin_s string, as its NFLG
	 * bits record. Walk to this row's strings. */
	e->twin_x = NULL;
	e->twin_s = NULL;
	{
		const uint8_t *p = S4_TSTRS;
		for (unsigned k = 0; k <= idx; k++) {
			uint8_t nf = S4_NFLG[k];
			int wx = (nf & 4) &&
			         ((S4_FLAGS[k] & 0xF) != EK_CD);
			int ws = (nf & 8) != 0;
			if (k == idx) {
				if (wx) e->twin_x = (const char *)p;
				if (ws) e->twin_s = (const char *)
					(wx ? p + strlen((const char *)p) + 1
					    : p);
				break;
			}
			if (wx) p += strlen((const char *)p) + 1;
			if (ws) p += strlen((const char *)p) + 1;
		}
	}
	e->base = NULL;
	e->label = NULL;
	e->steps = NULL;
	e->dict = NULL;
	for (int j = 0; j < 4; j++) e->q[j] = 0;
	if (idx >= S4_NRES) return;    /* slave-resident */
	e->dict = S4_DICT;
	{
		uint32_t qp = S4_QPACK[idx];
		for (int j = 0; j < 4; j++)
			e->q[j] = (uint8_t)((qp >> (5 * j)) & 0x1F);
	}
	/* Strings: S4_STRS holds one (base, label) pair per
	 * master-resident row, in index order — walk. */
	const uint8_t *p = S4_STRS;
	for (unsigned k = 0; k < idx; k++) {
		p += strlen((const char *)p) + 1;
		p += strlen((const char *)p) + 1;
	}
	e->steps = S4_BLOB + S4_MOFF[idx];
	e->base = (const char *)p;
	e->label = (const char *)p + strlen((const char *)p) + 1;
}

/* Slave-resident entries: the entry's image — pair table,
 * COUNT Q pins, strings and PK1 stream — lives in the slave's
 * flash as a compact PK3 record and is expanded by the slave
 * into this image format, then fetched ONCE over CMD_FETCH
 * into RAM; execution is local, so step timing never crosses
 * the bus. A failed fetch skips the entry (the caller says so);
 * a fetched entry is indistinguishable from a master-resident
 * one downstream. Image layout: [total u16][npairs u8]
 * [qpack u32][pairs u32 x n][base NUL][label NUL][stream]. */
#define FETCH_IMG_MAX 320
#define FETCH_MAX_PAIRS 56
static uint8_t  fetch_img[FETCH_IMG_MAX];
static uint32_t fetch_pairs[FETCH_MAX_PAIRS];

static int s4_fetch(unsigned idx, libentry_t *e)
{
	uint16_t total = 0, got = 0;
	while (total == 0 || got < total) {
		uint8_t req[3];
		req[0] = (uint8_t)idx;
		req[1] = (uint8_t)(got & 0xFF);
		req[2] = (uint8_t)(got >> 8);
		frame_t f;
		if (!bus_cmd(CMD_FETCH, req, 3, &f) || f.len == 0) return 0;
		if (got + f.len > FETCH_IMG_MAX) return 0;
		memcpy(fetch_img + got, f.payload, f.len);
		got = (uint16_t)(got + f.len);
		if (total == 0) {
			total = (uint16_t)(fetch_img[0] | (fetch_img[1] << 8));
			if (total < 7 || total > FETCH_IMG_MAX) return 0;
		}
	}
	uint8_t np = fetch_img[2];
	if (np > FETCH_MAX_PAIRS) return 0;
	{
		uint32_t qp = (uint32_t)fetch_img[3] |
		              ((uint32_t)fetch_img[4] << 8) |
		              ((uint32_t)fetch_img[5] << 16) |
		              ((uint32_t)fetch_img[6] << 24);
		for (int j = 0; j < 4; j++)
			e->q[j] = (uint8_t)((qp >> (5 * j)) & 0x1F);
	}
	const uint8_t *p = fetch_img + 7;
	for (int i = 0; i < np; i++, p += 4)
		fetch_pairs[i] = (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
		                 ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
	e->base = (const char *)p;
	p += strlen((const char *)p) + 1;
	e->label = (const char *)p;
	p += strlen((const char *)p) + 1;
	e->steps = p;
	e->dict = fetch_pairs;
	return 1;
}

/* --- Stage-4 engine ------------------------------------------------ */

static const powermap_t *s4_map; /* the applied map: the engine
                               * converts DUT pins through its seat */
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
	set_contact(pin_to_contact_m(s4_map, pin),
	            level ? CHMODE_DRIVE1 : CHMODE_DRIVE0);
	s4_level[pin] = (uint8_t)(level != 0);
	return bus_fault ? -1 : 0;
}

static int s4_read(int pin)
{
	return read_mv(pin_to_contact_m(s4_map, pin)) >= S4_LOGIC_MV;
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
		iwdg_feed(); /* per pulse (PULSE_N and COUNT share this) */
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
	int c = pin_to_contact_m(s4_map, pin);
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
			set_contact(pin_to_contact_m(s4_map, pin), CHMODE_HIZ);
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
	(void)idx; /* read only by the console failure lines below */
	switch (s->op) {
	case OP_SET:
		for (int pin = 1; pin <= 16; pin++) {
			if (!(s->mask & PB(pin))) continue;
			if (s4_drive(pin, (s->values & PB(pin)) != 0) < 0) {
				printf("      step %d SET pin %d: refused/fault\r\n", idx, pin);
				return -1;
			}
		}
		return bus_fault ? -1 : 1;
	case OP_PULSE_N:
		if (s4_pulse(s->pin, s->cnt) < 0) {
			printf("      step %d PULSE pin %d: fault\r\n", idx, s->pin);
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
				printf("      step %d EXPECT pin %d: %d, want %d\r\n",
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
				printf("      step %d EXPZ pin %d: driven\r\n",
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
				printf("      step %d COUNT p%d: Q %d, want %d\r\n",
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
			printf("      step %d COUNT: no wrap in %d (mod %d)\r\n",
			       idx, s->cnt, mod);
			return 0;
		}
		return 1; /* steps-only mode: every step incremented right */
	}
	default:
		return 1;
	}
}

/* PK1 decoder (format: tools/gen_library.py). Expands the packed
 * step at *p into *s and returns the cursor past it. A tag byte
 * outside the defined set decodes as OP_END, so a corrupt stream
 * stops the entry instead of wandering. */
static const uint8_t *s4_decode(const uint8_t *p, const uint32_t *dict,
                                step_t *s)
{
	uint8_t t = *p++;
	memset(s, 0, sizeof(*s));
	if (t == 0) { s->op = OP_END; return p; }
	switch (t >> 5) {
	case 1: case 2: case 3: { /* SET / EXPECT / EXPECT_Z */
		unsigned idx = t & 0x1F;
		if (idx == 0x1F) idx = 0x1F + *p++;
		uint32_t pair = dict[idx];
		s->op = (uint8_t)((t >> 5) == 1 ? OP_SET :
		                  (t >> 5) == 2 ? OP_EXPECT : OP_EXPECT_Z);
		s->mask   = (uint16_t)(pair >> 16);
		s->values = (uint16_t)(pair & 0xFFFFu);
		return p;
	}
	case 4: /* PULSE_N */
		s->op = OP_PULSE_N;
		s->pin = (uint8_t)((t & 0x0F) + 1);
		s->cnt = *p++;
		return p;
	case 5: /* COUNT */
		s->op = OP_COUNT;
		s->pin = (uint8_t)((t & 0x0F) + 1);
		s->dir = (uint8_t)((t >> 4) & 1);
		s->exp_mod = *p++;
		s->cnt = *p++;
		return p;
	default:
		s->op = OP_END;
		return p;
	}
}

static int s4_run_entry(const libentry_t *e)
{
	s4_drive_ok = (uint16_t)(e->in_mask & s4_cls_in);
	s4_probe_ok = e->out_mask;
	s4_modulus = 0;
	memset(s4_level, 0, sizeof(s4_level));
	const uint8_t *p = e->steps;
	for (int i = 1; ; i++) {
		step_t st;
		p = s4_decode(p, e->dict, &st);
		if (st.op == OP_END) break;
		iwdg_feed(); /* per Stage-4 step */
		int r = s4_exec_step(e, &st, i);
		if (r <= 0) {
			s4_release_entry(e);
			return r;
		}
		if (power_expired()) {
			printf("  Power limit %d s - power off.\r\n",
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

/* The name generator (Claude's PROPOSED-CHANGES sections
 * 2-5, on the section-8 vehicle): every name is GENERATED
 * from the entry's audited name facts (lib_get unpacks
 * S4_NFLG / S4_TSTRS, authored in tools/library_def.py)
 * plus the Stage-3 family verdict — no name is a stored
 * string. ui_screen_v4() in oled.h builds the OLED rows
 * from the same facts and the same rules. The core idea:
 * a name asserts exactly the candidate set the evidence
 * supports.
 *   - 74X<code>: a 74-series number, family slot open
 *     (the proposal writes the scheme "74x"; the OLED
 *     font's range is 0x20..0x5F and the panel folds
 *     lowercase to the same glyph, so the emitted byte
 *     is 'X' and both surfaces show 74X).
 *   - A candidate set spanning two series names both
 *     (74HC<b>/CD<tx> under CMOS, 74X<b>/CD<tx> when the
 *     family is open).
 *   - A verdict the candidate set cannot satisfy is a
 *     conflict, not a name: TTL-type on a part with no TTL
 *     version gives "<b> (TTL-TYPE?)"; CMOS on an LS-only
 *     part gives "<b> (CMOS?)".
 * No drive measurement plays a part: while a channel
 * drives, its ADC reads the MCU side of the 330 ohm, not
 * the DUT pin, so nothing in this build can confirm HC
 * over CD4000 — a single-number CMOS match stays
 * class-hedged, never a bare 74HC number. */
/* The console name generator is console-build only: in
 * the product build its output feeds nothing but the
 * discarded printfs below (printf is a no-op macro there),
 * while the OLED rows are generated independently by
 * ui_screen_v4() in oled.h from the same facts. */
#ifdef DEBUG
static void s4_name_core(const libentry_t *e, char *buf, unsigned n)
{
	if (fam_class == FAM_LS) {
		if (!e->ls_exists) {
			snprintf(buf, n, "%s (TTL-TYPE?)", e->base);
			return;
		}
		if (e->has_twin_s)
			snprintf(buf, n, "74LS%s/%s", e->base, e->twin_s);
		else
			snprintf(buf, n, "74LS%s", e->base);
		return;
	}
	if (fam_class == FAM_CMOS) {
		if (!e->cmos_exists) {
			snprintf(buf, n, "%s (CMOS?)", e->base);
			return;
		}
		if (e->kind == EK_CD) {
			if (e->has_twin_s)
				snprintf(buf, n, "CD%s/%s", e->base,
				         e->twin_s);
			else if (e->has_twin_x)
				snprintf(buf, n, "74HC%s/CD%s", e->base,
				         e->base);
			else
				snprintf(buf, n, "CD%sB", e->base);
		} else if (e->has_twin_x)
			snprintf(buf, n, "74HC%s/CD%s", e->base,
			         e->twin_x);
		else if (e->has_twin_s)
			snprintf(buf, n, "74HC-class %s/%s", e->base,
			         e->twin_s);
		else
			snprintf(buf, n, "74HC-class %s", e->base);
		return;
	}
	/* Family indeterminate: the 74X scheme. */
	if (e->kind == EK_CD) {
		if (e->has_twin_s)
			snprintf(buf, n, "CD%s/%s", e->base, e->twin_s);
		else if (e->has_twin_x)
			snprintf(buf, n, "74X%s/CD%s", e->base, e->base);
		else
			snprintf(buf, n, "CD%s", e->base);
	} else if (e->has_twin_x)
		snprintf(buf, n, "74X%s/CD%s", e->base, e->twin_x);
	else if (e->has_twin_s)
		snprintf(buf, n, "74X%s/%s", e->base, e->twin_s);
	else
		snprintf(buf, n, "74X%s", e->base);
}

static void s4_compose_name(const libentry_t *e, char *buf, unsigned n)
{
	/* The two structural twins keep their prose forms:
	 * their candidate sets are fixed by kind, and the
	 * Schmitt caveat is part of the sentence. */
	if (e->kind == EK_NAND_TWIN) {
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS00 / 74LS132 (Schmitt split not available)");
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class 00 / 132 (NAND; Schmitt split not available)");
		else
			snprintf(buf, n, "74X00 / 74X132 (Schmitt split not available)");
		return;
	}
	if (e->kind == EK_INV) {
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS04 / 74LS14 (Schmitt split not available)");
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)");
		else
			snprintf(buf, n, "hex inverter, 74X04 / 74X14 / CD40106 / CD4069 / CD4584 (family indet.)");
		return;
	}
	{
		char core[48];
		s4_name_core(e, core, sizeof(core));
		if (fam_class == FAM_LS)
			/* LS names and the TTL conflict stand alone */
			snprintf(buf, n, "%s", core);
		else if (fam_class == FAM_CMOS) {
			if (!e->cmos_exists)
				snprintf(buf, n, "%s", core); /* conflict */
			else if (e->kind == EK_COUNTER && e->has_twin_x)
				snprintf(buf, n, "%s", core); /* pair names both */
			else if (e->kind == EK_COUNTER)
				snprintf(buf, n, "%s (CMOS; HC not confirmed)",
				         core);
			else
				snprintf(buf, n, "%s (%s)", core, e->label);
		} else
			snprintf(buf, n, "%s (family indet.)", core);
	}
}
#endif /* DEBUG: console name generator */

static void stage4_identify(const powermap_t *m, int span,
                            const uint8_t *pin_class)
{
	printf("[SCAN] Stage 4: functional identification\r\n");
#ifndef DEBUG
	ui_note("STAGE 4: FUNCTIONAL ID");
	/* No bar calls in Stage 4: the caller set the bar to
	 * 18 cells after the VCC re-confirm, and it stays
	 * there until the result ending fills it. */
#endif
#ifndef DEBUG
	ui_name[0] = 0;
	ui_func[0] = 0;
	ui_snote[0] = 0;
#endif
	s4_map = m;
	s4_cls_in = 0;
	s4_cls_out = 0;
	for (int pin = 1; pin <= span; pin++) {
		if (pin_class[pin] == PINCLS_INPUT)       s4_cls_in  |= PB(pin);
		else if (pin_class[pin] == PINCLS_OUTPUT) s4_cls_out |= PB(pin);
	}

	int eligible = 0, identified = 0;
	for (unsigned i = 0; i < NLIB && pwr_active; i++) {
		iwdg_feed(); /* per Stage-4 candidate (fetch included) */
		libentry_t ent;
		const libentry_t *e = &ent;
		lib_get(i, &ent);
		if (&MAPS[e->map_idx] != m) continue;   /* wrong power map */
		if (!s4_pattern_match(e)) continue;     /* wrong pin pattern:
		                                         * not one pin driven */
		eligible++;
		if (e->steps == NULL && !s4_fetch(i, &ent)) {
			printf("  Candidate %u: fetch failed.\r\n", i);
			continue;
		}
		int r = s4_run_entry(e);
		if (bus_fault) {
			power_abort("BUS ERR - no slave reply (Stage 4)");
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
			if (!gates_confirm_vcc(m, 1)) {
				vcc_lost_abort("Stage 4, entry identified",
				               "BUS ERR - VCC lost in Stage 4; ID discarded");
				return;
			}
#ifdef DEBUG
			char name[128];
			s4_compose_name(e, name, sizeof(name));
#endif
#ifndef DEBUG
			/* Result screen v4: ui_screen_v4 GENERATES
			 * the OLED name rows and the function row
			 * from the entry's name facts (the same
			 * generator rules as the console name
			 * above), the family verdict and the
			 * confirmed modulus. s4_modulus was reset
			 * at the start of the winning
			 * s4_run_entry(), so it holds exactly this
			 * entry's confirmed modulus, or 0 if it
			 * recorded none. */
			{
				ui_facts_t fcts;
				fcts.ls_exists = e->ls_exists;
				fcts.cmos_exists = e->cmos_exists;
				fcts.has_twin_x = e->has_twin_x;
				fcts.has_twin_s = e->has_twin_s;
				fcts.schmitt_split = e->schmitt_split;
				fcts.clocks = e->clocks;
				fcts.twin_x = e->twin_x;
				fcts.twin_s = e->twin_s;
				ui_screen_v4(e->kind, e->base, e->label,
				             fam_class, s4_modulus, &fcts,
				             ui_name, sizeof(ui_name),
				             ui_func, sizeof(ui_func),
				             ui_snote, sizeof(ui_snote));
			}
#endif
			if (e->kind == EK_COUNTER && s4_modulus)
				printf("  Identified: %s (COUNT modulus %d confirmed).\r\n",
				       name, s4_modulus);
			else
				printf("  Identified: %s.\r\n", name);
			identified = 1;
			break;
		}
	}
	if (!pwr_active) return;
	/* CD4046B possible match. The 4046 has no library entry
	 * (its PLL function is not testable on this hardware),
	 * but its classification fingerprint is unique: on the
	 * Standard DIP-16 map, pins 1/2/4 classify OUTPUT and
	 * pins 3/5/9/10/14 INPUT. Pin 13 (PC2 out) is a tri-state
	 * output that sits Hi-Z, so Stage 3 may classify it
	 * INPUT; it is accepted as an output only when the
	 * release test flagged it output-like (rel_out_mask),
	 * or when Stage 3 did classify it OUTPUT. The R/C
	 * timing pins 6/7/11/12 read semi-driven and pin 15 is
	 * a Zener tap, so the match rests ONLY on the stable
	 * pins above; the sim (sim_stage4) guards the
	 * uniqueness against every library entry as the library
	 * grows. There is deliberately no pattern-match
	 * precondition on the offer: eligibility compares the
	 * FULL masks, don't-care pins included, and a real 4046
	 * whose timing pins classify as I/O matches no entry
	 * exactly — gating on it vetoed the offer on exactly
	 * the parts it exists for (bench, 2027-01-02). */
	int possible_4046 = 0;
	if (!identified && m == &MAPS[0]) {
		static const uint8_t sig_out[] = { 1, 2, 4 };
		static const uint8_t sig_in[]  = { 3, 5, 9, 10, 14 };
		possible_4046 = 1;
		for (unsigned i = 0;
		     i < sizeof(sig_out) / sizeof(sig_out[0]); i++)
			if (pin_class[sig_out[i]] != PINCLS_OUTPUT)
				possible_4046 = 0;
		if (pin_class[13] != PINCLS_OUTPUT &&
		    !(pin_class[13] == PINCLS_INPUT &&
		      (rel_out_mask & PB(13))))
			possible_4046 = 0;
		for (unsigned i = 0;
		     i < sizeof(sig_in) / sizeof(sig_in[0]); i++)
			if (pin_class[sig_in[i]] != PINCLS_INPUT)
				possible_4046 = 0;
	}
	if (possible_4046) {
		printf("[SCAN] Stage 4: Possible: CD4046B (fingerprint only; PLL not testable).\r\n");
#ifndef DEBUG
		snprintf(ui_name, sizeof(ui_name), "POSSIBLE CD4046B");
		/* "PLL - FINGERPRINT ONLY" is 22 chars; the row
		 * holds 21, so the space after the dash is the
		 * one sacrificed. */
		snprintf(ui_func, sizeof(ui_func),
		         "PLL -FINGERPRINT ONLY");
#endif
	} else if (!eligible)
		printf("[SCAN] Stage 4: no candidates.\r\n");
	else if (!identified)
		printf("[SCAN] Stage 4: no match.\r\n");
}

#ifndef DEBUG
/* Per-pin letters for the OLED result screen's pin map, in DUT
 * pin order (index 1..span): V/G from the applied map, I/O from
 * the Stage-3 classes, X for a pin Stage 3 called NC, '-' for a
 * pin outside the part's span. The drawing shows the part in its
 * own pin order whatever seat it sits in. */
static void ui_letters(const powermap_t *m, int span,
                       const uint8_t *pin_class, char letters[17])
{
	for (int pin = 1; pin <= 16; pin++) {
		if (pin > span) { letters[pin] = '-'; continue; }
		int c = pin_to_contact_m(m, pin);
		if (c == m->vcc)      { letters[pin] = 'V'; continue; }
		if (c == m->gnd)      { letters[pin] = 'G'; continue; }
		letters[pin] = pin_class[pin] == PINCLS_INPUT  ? 'I' :
		               pin_class[pin] == PINCLS_OUTPUT ? 'O' : 'X';
	}
}
#endif

static void run_powered_stages(const powermap_t *m, int span)
{
	/* Servable-map gate: the fitted gates reach exactly the VCC
	 * contacts {T1, T4, B1} and the GND contacts {B8, B7, B4} —
	 * every map in the table. Any other map is refused here and
	 * never powered — this check, on top of the Stage-1 match
	 * requirement, is the whole list of ways in. There is no
	 * other caller of power_on(). */
	if (!map_servable(m)) {
		printf("[SCAN] Stage 2: SKIPPED - \"%s\" not servable.\r\n",
		       m->name);
		printf("[SCAN] No power applied.\r\n");
		return;
	}

	printf("[SCAN] Stage 2: power up (GND first, then VCC)\r\n");
#ifndef DEBUG
	ui_note("STAGE 2: POWER ON");
#endif
	fam_class = FAM_NONE; /* per-scan state for Stages 3/4 */
	rel_out_mask = 0;
	if (!power_on(m)) return; /* the abort path already removed power */
	stage2_census(m, span);
	if (pwr_active) {
		uint8_t pin_class[17] = { 0 };
		int n_in = 0, n_out = 0;
		printf("[SCAN] Stage 3: pin classification (fight probe)\r\n");
#ifndef DEBUG
		ui_note("STAGE 3: PIN CLASS");
#endif
		stage3_classify(m, span, &n_in, &n_out, pin_class);
		/* No loaded-drive measurement here: it was removed.
		 * While a channel drives against a DUT output, the
		 * channel ADC reads the MCU side of the 330 ohm, not
		 * the DUT pin, so the values never classified
		 * anything — and removing the step reclaims ~580 B
		 * of flash (Claude, Stage 4 review + 16K fit pass). */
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
			if (!gates_confirm_vcc(m, 1)) {
				vcc_lost_abort("after Stage 3 + family test",
				               "BUS ERR - VCC lost while powered; discarded");
			} else {
#ifndef DEBUG
				ui_bar(18);
#endif
				/* Stage 4 in the same powered session, gated
				 * by the re-confirmed rail like everything
				 * else above. */
				stage4_identify(m, span, pin_class);
				if (pwr_active) {
					printf("[SCAN] Result: %d inputs, %d outputs, power map \"%s\".\r\n",
					       n_in, n_out, m->name);
#ifndef DEBUG
					{
						char letters[17];
						ui_letters(m, span, pin_class, letters);
						/* The result header wants the
						 * power pins as DUT pins (the
						 * map stores contacts) and the
						 * family in words for the
						 * fingerprint line. */
						ui_bar(19);
						ui_result(ui_name[0] ? ui_name : NULL,
						          ui_name[0] ? ui_func : NULL,
						          ui_name[0] ? ui_snote : NULL,
						          fam_class == FAM_LS ? "TTL-TYPE" :
						          fam_class == FAM_CMOS ? "CMOS" :
						          fam_class == FAM_MIXED ? "MIXED" : "UNKNOWN",
						          contact_to_pin_m(m, m->vcc),
						          contact_to_pin_m(m, m->gnd),
						          span == 16 ? "DIP-16" :
						          span == 14 ? "DIP-14" : "DIP-8",
						          span,
						          letters, n_in, n_out);
					}
#endif
					power_off();
				}
			}
		}
	}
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

/* Contact -> DUT pin for the console log: the matched map's seat
 * geometry when there is one (Appendix C: log pin numbers are
 * the DUT's own — on a rotated seat the span geometry would name
 * the wrong pins), else the plain span geometry. */
static int log_pin(const powermap_t *m, int contact, int span)
{
	return m ? contact_to_pin_m(m, contact) : contact_to_pin(contact, span);
}

static void analyze_and_report(void)
{
	pop_count = 0;
	uint16_t pop_mask = 0;
	for (int c = 1; c <= 16; c++) {
		populated[c] = (uint8_t)(gnd_mask[c] || vcc_mask[c] ||
		                         gnd_cnt[c] || vcc_cnt[c]);
		if (populated[c]) {
			pop_count++;
			pop_mask |= (uint16_t)(1u << (c - 1));
		}
	}

	if (bus_fault) {
		printf("[SCAN] BUS ERR - no slave response.\r\n");
		return;
	}
	if (pop_count == 0) {
		printf("[SCAN] Result: NO CHIP (socket empty).\r\n");
#ifndef DEBUG
		/* End on the result screen like every other no-hit
		 * ending; returning here without it would leave
		 * the OLED on the Stage-0 progress screen forever,
		 * indistinguishable from a freeze. The census saw
		 * nothing at all, so the screen says exactly
		 * that — not the generic no-match skeleton. */
		ui_bar(19);
		ui_result_nopower("NO CHIP INSERTED", "SOCKET EMPTY",
		                  NULL, NULL,
		                  "INSERT CHIP", "PRESS BUTTON TO TEST");
#endif
		return;
	}

	/* Package span: the smallest seat shape containing every
	 * populated contact. Span 14 has two seat shapes (standard
	 * and T8-rotated); either one containing the census means a
	 * DIP-14 part — the map match below decides which seat. */
	int span = 16;
	if (!(pop_mask & ~seat_mask(SEAT_STD, 8))) span = 8;
	else if (!(pop_mask & ~seat_mask(SEAT_STD, 14)) ||
	         !(pop_mask & ~seat_mask(SEAT_ROT_T8, 14))) span = 14;

	/* Common nodes: each rail must WIN clearly (pick_node). A
	 * bare argmax made vcc_node nonzero almost always — a stray
	 * clamp or two anywhere crowned a "VCC node" — which kept
	 * the §7 GND-only fallback below unreachable. */
	int gnd_node = pick_node(gnd_cnt);
	int vcc_node = pick_node(vcc_cnt);

	/* The map match is computed here, before anything prints,
	 * so every pin number below can use the matched map's seat
	 * geometry (see log_pin). One pass collects both kinds of
	 * candidate; a candidate must fit the census — right span,
	 * right GND contact, and the populated set inside the map's
	 * seat. That seat fit is what splits the two rotated maps,
	 * which share (span 14, VCC T4, GND B4): a signature that
	 * fits both seats matches nothing.
	 *
	 * Exact candidates also need the VCC node on the map's VCC
	 * contact. Fallback candidates (plan §7: LS parts have no
	 * diode to VCC, so a missing VCC node must not veto a match)
	 * instead need the map's NC contacts unpopulated — the
	 * CD4049/CD4050 map shares (span 16, GND 8) with Standard
	 * DIP-16, but on a 4049/4050 contacts 13 and 16 are NC
	 * while a standard part populates both — and the map's own
	 * VCC contact populated (the VCC pin must at least be
	 * present on the die; this per-map check replaces the old
	 * global "contact 16 populated" gate, which a T8-rotated
	 * part — contact 16 outside its seat — could never pass).
	 * Either kind matches only when it is unique. */
	const powermap_t *hit = NULL;
	int provisional = 0;
	if (gnd_node) {
		const powermap_t *exact = NULL, *fb = NULL;
		int n_exact = 0, n_fb = 0;
		for (unsigned i = 0; i < NMAPS; i++) {
			const powermap_t *mp = &MAPS[i];
			if (mp->span != span || mp->gnd != gnd_node ||
			    (pop_mask & ~seat_mask(mp->seat, mp->span)))
				continue;
			if (mp->vcc == vcc_node) { exact = mp; n_exact++; }
			if (!(mp->nc & pop_mask) && populated[mp->vcc]) {
				fb = mp;
				n_fb++;
			}
		}
		if (vcc_node) {
			if (n_exact == 1) hit = exact;
		} else if (n_fb == 1) {
			hit = fb;
			provisional = 1;
		}
	}

	/* Representative clamp lines (Appendix C: a few, then summary). */
	for (int i = 0; i < ev_n; i++) {
		int pr = log_pin(hit, ev[i].r, span);
		int px = log_pin(hit, ev[i].x, span);
		if (pr < 0 || px < 0) continue;
		printf("  Return %d (%s): pin %d clamps @ %d.%02d V -> pin %d rail\r\n",
		           pr, ev[i].test ? "GND" : "VCC", px,
		           ev[i].mv / 1000, (ev[i].mv % 1000) / 10, pr);
	}
	if (gnd_node)
		printf("  %s-rail common node : pin %d  (%d of %d pins)\r\n",
		           "Lower", log_pin(hit, gnd_node, span), gnd_cnt[gnd_node], pop_count - 1);
	else
		printf("  %s-rail common node : none (0 of %d pins)\r\n",
		           "Lower", pop_count - 1);
	if (vcc_node)
		printf("  %s-rail common node : pin %d  (%d of %d pins)\r\n",
		           "Upper", log_pin(hit, vcc_node, span), vcc_cnt[vcc_node], pop_count - 1);
	else
		printf("  %s-rail common node : none (0 of %d pins)\r\n",
		           "Upper", pop_count - 1);
	printf("  Populated contacts     : %d (DIP-%d span)\r\n", pop_count, span);

	/* Empty (NC / unoccupied) contacts inside the seat, as DUT pins. */
	{
		uint16_t scope = hit ? seat_mask(hit->seat, hit->span)
		                     : seat_mask(SEAT_STD, span);
		int any = 0;
		printf("  Empty contacts         : ");
		for (int c = 1; c <= 16; c++) {
			if (((scope >> (c - 1)) & 1) && !populated[c]) {
				printf(any ? ", pin %d" : "pin %d", log_pin(hit, c, span));
				any = 1;
			}
		}
		(void)any; /* read only by the console lines above/below */
		printf(any ? "\r\n" : "none\r\n");
	}

	printf("[SCAN] Stage 1: power map match\r\n");
#ifndef DEBUG
	ui_note("STAGE 1: MAP MATCH");
#endif
	if (gnd_node)
		printf("  %s detected on PIN %d\r\n", "GND", log_pin(hit, gnd_node, span));
	else
		printf("  GND node: none found\r\n");
	if (vcc_node)
		printf("  %s detected on PIN %d\r\n", "VCC", log_pin(hit, vcc_node, span));
	else
		printf("  VCC node: none found\r\n");

	if (hit) {
		if (provisional)
			printf("  Map = \"%s\" - GND-only (TTL-type).\r\n", hit->name);
		else
			printf("  Map = \"%s\" - exact match.\r\n", hit->name);
		/* A qualifying match is the only door into the powered
		 * stages; run_powered_stages itself refuses maps the
		 * fitted gates cannot serve. */
		run_powered_stages(hit, span);
	} else {
		/* Approved rule: the full dump appears only on NO MATCH. */
		printf("  NO MATCH - unknown power map. Full Stage-0 counts:\r\n");
		printf("    contact : GND/VCC clamps : populated\r\n");
		for (int c = 1; c <= 16; c++) {
			printf("    %7d : %10d / %10d : %s\r\n", c,
			           gnd_cnt[c], vcc_cnt[c], populated[c] ? "yes" : "no");
		}
		/* Mis-seat hints, both-nodes rule only: on a DIP-14
		 * span, a found power pair that is a rotated family's
		 * power pins in the standard seat — VCC pin 4 /
		 * GND pin 11 (contacts 4/13) for 73/77/78, VCC pin 5 /
		 * GND pin 10 (contacts 5/12) for 90/92/93 — means the
		 * part is a rotated-seat part inserted standard;
		 * reseating it on its pin-1 mark lands it on the
		 * rotated map. Each pair is unique to its family and
		 * no map matches in this seat, so the hint is a
		 * statement, not a guess. The both-nodes rule is
		 * the settled form, permanently (owner decision,
		 * 2027-01-02): a GND-only variant was declined,
		 * so an LS mis-seat — which shows no VCC node —
		 * falls through to the P1 ending by design. */
		int reseat = 0;
		if (span == 14 && vcc_node == 4 && gnd_node == 13)
			reseat = 7;
		else if (span == 14 && vcc_node == 5 && gnd_node == 12)
			reseat = 8;
		if (reseat == 7) {
			printf("  Power pair = 73/77/78 in standard seat (VCC pin 4, GND pin 11).\r\n");
			printf("[SCAN] Result: RESEAT - pin 1 at T7 (73/77/78).\r\n");
		} else if (reseat == 8) {
			printf("  Power pair = 90/92/93 in standard seat (VCC pin 5, GND pin 10).\r\n");
			printf("[SCAN] Result: RESEAT - pin 1 at T8 (90/92/93).\r\n");
		} else {
			/* The chip is there — the census populated
			 * contacts — but no power map matched: the
			 * ending states the two census facts (count,
			 * span) and nothing more. No family claim:
			 * Stage 2 never ran. */
			printf("[SCAN] Result: CHIP PRESENT - no power map (%d contacts, DIP-%d span).\r\n",
			       pop_count, span);
		}
#ifndef DEBUG
		ui_bar(19);
		if (reseat == 7)
			ui_result_nopower("RESEAT: PIN 1 AT T7",
			                  "73/77/78 TYPE", NULL, NULL,
			                  "NO POWER APPLIED",
			                  "CHECK SEATING / TYPE");
		else if (reseat == 8)
			ui_result_nopower("RESEAT: PIN 1 AT T8",
			                  "90/92/93 TYPE", NULL, NULL,
			                  "NO POWER APPLIED",
			                  "CHECK SEATING / TYPE");
		else {
			char pkg[16], pop[24];
			snprintf(pkg, sizeof(pkg), "DIP-%d", span);
			snprintf(pop, sizeof(pop), "%d CONTACTS POPULATED",
			         pop_count);
			ui_result_nopower("CHIP PRESENT", "NO POWER MAP FOUND",
			                  pkg, pop,
			                  "CHECK SEATING / TYPE", NULL);
		}
#endif
	}
}

static void do_scan(const char *trigger)
{
	(void)trigger; /* read only by the console line below */
#ifndef DEBUG
	ui_scan_start();
	ui_bar(0);
#endif
	printf("\r\n[SCAN] %s - identifying.\r\n", trigger);
	printf("[SCAN] Stage 0: unpowered census\r\n");
#ifndef DEBUG
	ui_note("STAGE 0: CENSUS");
#endif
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
	iwdg_start();        /* master IWDG: backstop for this chip's
	                      * own gates (see iwdg_start above) */
	funAnalogInit();
	/* Plan Rev 6/7: ADC prescaler /8 set explicitly (6 MHz). */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	chan_all_hiz();
	for (int i = 0; i < NCHAN; i++) shadow_remote[i] = CHMODE_HIZ;

	bus_init();
	Delay_Ms(50);
#ifndef DEBUG
	oled_init();
	ui_splash();
#endif

	int boot_power_ok = 1; /* cleared if the slave's VCC gates
	                        * cannot be confirmed OFF at boot */
	printf("\r\n[BOOT] Master ready.\r\n");
	frame_t f;
	if (bus_cmd(CMD_PING, NULL, 0, &f) && f.len >= 1 && f.payload[0] == BUS_ACK) {
		printf("PING -> ACK\r\n");
		/* Relay the slave's own status report to SWIO (the slave
		 * never prints; the master relays everything it says). */
		frame_t p;
		if (bus_cmd(CMD_POLL, NULL, 0, &p) && p.len >= 1) {
			/* Raw bytes, decoded like the VCC-lost line:
			 * payload[0] bit0 = button, payload[1] = the
			 * POLL_STATUS_* bits (bus.h). */
			printf("[BOOT] Slave POLL: btn %d, status 0x%02X.\r\n",
			       p.payload[0] & 1,
			       p.len >= 2 ? p.payload[1] : 0);
		} else {
			printf("[BOOT] Slave: POLL failed.\r\n");
		}
	} else {
		printf("NO RESPONSE (check PC6 wire / slave power).\r\n");
	}
	/* Gate sanity at boot, fail closed: note whether either of
	 * the slave's VCC gates reports ON, then ALWAYS send
	 * ALL_OFF and require positive proof — a POLL reply with
	 * both VCC bits clear. No reply, a short reply, or a VCC
	 * still on all mean the gates' state is unproven, and an
	 * unproven gate disables scanning entirely: the socket
	 * cannot be trusted unpowered. (The master's own gates are
	 * this chip's latches, preloaded OFF in gates_master_init
	 * before any output mode was enabled.) */
	iwdg_feed(); /* boot checks done; the idle loop feeds per pass */
	{
		frame_t g;
		int was_on = bus_cmd(CMD_POLL, NULL, 0, &g) && g.len >= 2 &&
		             (g.payload[1] & (POLL_STATUS_VCC_ON | POLL_STATUS_VCC13_ON));
		if (was_on)
			printf("[BOOT] WARNING: slave VCC gate ON at boot.\r\n");
		bus_cmd(CMD_ALL_OFF, NULL, 0, NULL);
		if (!bus_cmd(CMD_POLL, NULL, 0, &g) || g.len < 2 ||
		    (g.payload[1] & (POLL_STATUS_VCC_ON | POLL_STATUS_VCC13_ON))) {
			printf("[BOOT] BUS ERR - VCC gates not OFF; scans disabled.\r\n");
			boot_power_ok = 0;
		}
	}

	/* No auto-scan (owner's call): boot only proves the gates
	 * are safe; a scan runs when the button says so. */
	if (boot_power_ok)
		printf("[SCAN] Ready.\r\n");

	int btn_armed = 0; /* set once the button has been seen
	                    * released; a scan needs a fresh
	                    * released -> pressed transition, so a
	                    * button held from boot — or still held
	                    * after a scan — can never retrigger */

	for (;;) {
		iwdg_feed(); /* idle poll pass: POLL + delays are ~50 ms */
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
