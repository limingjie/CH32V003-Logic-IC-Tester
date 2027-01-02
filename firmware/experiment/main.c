/*
 * ==================================================================
 * EXPERIMENT FIRMWARE — FROZEN BENCH INSTRUMENT.
 *
 * This file is a fork of firmware/master/main.c at 49bc172 (the
 * four-item set: master IWDG, empty-socket result screen,
 * SCHMITT_EXP trim, progress-bar rebalance), made on the
 * schmitt-experiment branch, with the SCHMITT_EXP charge-dosing
 * experiment compiled in UNCONDITIONALLY. It is NOT maintained
 * in step with master: fixes that land in master do not flow
 * here, and nothing here flows back. If the experiment does not
 * work out, the whole branch is deleted and the main line never
 * carried it.
 *
 * Cut down from the fork point, in this order:
 *  (a) console narration reduced to the minimal operator set —
 *      boot lines, fault/refusal lines, the Identified line,
 *      the [SX] data lines and the per-scan Result lines; all
 *      stage detail (Stage-0 census dump, per-pin lines,
 *      family lines, Stage-4 step failures) removed.
 *  (b) the Stage-4 library index is limited to the three
 *      Schmitt-split entries (00/132 twin, hex-inverter union,
 *      CD4011/4093 twin) — the only verdicts the experiment can
 *      act on; every other part simply fingerprints. The slave
 *      is NOT modified and serves any index, so fetches use the
 *      entries' original slave indices (see EXP_SLAVE_IDX).
 * The CD4046 possible-match block is gone with (b): it could
 * only fire on the Standard DIP-16 map, and none of the three
 * kept entries sits on that map, so it was unreachable here.
 * The design record is schmitt_exp_model.py, alongside this
 * file. Build: this directory's Makefile (console-style,
 * always — printf live over SWIO, no OLED variant exists).
 *
 * DIAGNOSTIC VARIANT (2027-01-02): the binary search is
 * replaced by a fixed dose ladder ([SXD] lines) after the
 * search reported "no clean flip" on every trial of every
 * part benched, the plain 74HC04 included. The ladder reuses
 * the search's probe sequence unchanged and fixes nothing —
 * its rungs exist to show whether the dose moves the pin at
 * all, and what the output does while it moves.
 *
 * READBACK V2 (2027-01-02): the ladder's verdict was that
 * the v1 readback (plain read_mv: 241-cycle sampling, the
 * output read ~85 us after release) overwhelmed the dosed
 * node it measured — dose 0 already read flipped, the
 * counted dose had no visible effect, and two different
 * DUTs agreed to ~20 mV. The probe's readback, and only
 * the readback, is therefore rebuilt to the §7 fast
 * discipline (exp_fast_mv): 3-cycle sampling, the sampling
 * capacitor zeroed on the grounded GND contact, and the
 * output read first. The dose sequence is unchanged.
 *
 * DOSE V3 (2027-01-02): the v2 ladder still flipped at
 * dose 0, with a code-verified true analog Hi-Z release —
 * so the artifact sits in the dose delivery itself (see
 * the section comment at exp_dose). The dose is now
 * register-direct and cycle-counted (exp_dose), rungs
 * 0..128 cycles; the readback stays v2.
 * ==================================================================
 */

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
 * serve. Stage 4 (functional identification against the
 * data-driven library — 143 entries covering 159 part
 * numbers, all of it slave-resident; see the Stage-4 section
 * below) runs last, in the same powered session. See the
 * powered-stages section below for the safety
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
static char ui_snote[22]; /* Stage 4's Schmitt note row, when the
                           * identified entry carries one */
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
/* Master hardware IWDG (plan §5 layer (b)) — the slave's backstop,    */
/* mirrored. Claude's six-gate review found the gap this closes: Q1    */
/* (VCC -> contact 1 / B1) is a MASTER gate, so a hung master can      */
/* hold VCC on the CD4049/4050 map beyond any watchdog's reach —       */
/* the slave's protocol and hardware watchdogs clear only the          */
/* slave's own gates, and the 30 s powered cap is software running     */
/* on the hung chip. (The pre-6-gate comfort — "a hung master          */
/* leaves only GND on" — died with the 6-gate design: B1 is a VCC      */
/* contact now.) The IWDG turns a master hang into a reset. At          */
/* reset the boot preload (gates_master_init: latches OFF before       */
/* output mode) drops Q1/Q3/Q5/Q6 at once, and the slave's             */
/* protocol watchdog clears its VCC gates within ~500 ms of the        */
/* bus going silent, so a mid-session reset removes all power          */
/* inside that bound, currents limited meanwhile by the 330 ohm        */
/* channels and F1.                                                    */
/*                                                                     */
/* Configuration is the slave's proven one: the LSI is ≈ 128 kHz       */
/* on the CH32V003, prescaler /64 gives a 2000 Hz counter clock,       */
/* reload 1000 gives 0.50 s nominal. At the LSI's tolerance            */
/* extremes a slow LSI (~100 kHz) stretches the timeout to             */
/* ≈ 0.64 s and a fast one (+25%, ≈ 160 kHz) shortens it to            */
/* ≈ 0.40 s — the feed audit below is checked against the fast         */
/* corner, not the nominal. Bring-up order is the slave's lesson       */
/* (Claude, review of 3fd5533): enable the LSI and wait for             */
/* RCC_LSIRDY BEFORE the STATR PVU/RVU wait, or a cold boot can        */
/* hang with the watchdog never started.                               */
/*                                                                     */
/* Feeding is from the main control flow only — never an               */
/* interrupt, never a blind periodic feed — at points that prove       */
/* real progress: once per idle-loop pass, once per Stage-0            */
/* measurement, per Stage-2 census read, per Stage-3 verdict in        */
/* both passes, per family-test pin, per Stage-4 candidate /           */
/* fetch chunk / step / pulse, and per power_abort retry (the          */
/* powered session's only long loop). Longest gaps between             */
/* feeds, from the bus and ADC constants (byte = 10 bit-times at       */
/* 833 ticks/bit; slave turnaround 300 us): a SETCH round trip         */
/* ≈ 3.3 ms, a READ ≈ 4.6 ms. Nominal worst cases: one Stage-0         */
/* measurement ≈ 14 ms; one slave-side fight verdict (6 probes)        */
/* ≈ 96 ms; one COUNT pulse on slave pins (2 SETCH + 4 READ)           */
/* ≈ 25 ms — hence the per-pulse feed inside s4_pulse. Patho-          */
/* logical gaps stay bounded because every bus consumer checks         */
/* bus_fault and bails to the (feeding) abort path: the worst          */
/* single step under total bus failure is ≈ 150–300 ms (the             */
/* boot block, including the console printf's one-time no-host         */
/* stall), inside the ≈ 400 ms fast-LSI corner. Once started,          */
/* the IWDG cannot be stopped except by reset.                         */

/* IWDG CTLR key values (CH32V003 reference manual; the vendored
 * header names only the write-access key, IWDG_WriteAccess_Enable
 * = 0x5555). Same values as the slave's. */
#define IWDG_KEY_RELOAD 0xAAAA /* feed: reload the counter */
#define IWDG_KEY_ENABLE 0xCCCC /* start the watchdog */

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
	iwdg_feed(); /* Stage 0's feed point: one measurement is the
	              * longest uninterruptible unit of the census
	              * (≈ 14 ms nominal) */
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
		/* Progress (100 units over a whole scan, weighted by
		 * the stages' real durations — see the allocation
		 * note at ui_progress in oled.h): Stage 0 owns
		 * 0..74, advanced once per return contact. */
		ui_progress((R * 74) / 16, 100);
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

static int contact_to_pin_m(const powermap_t *m, int contact) __attribute__((unused)); /* used only by the retained product-build screen code (#ifndef DEBUG); this fork builds console-only */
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
		iwdg_feed(); /* the removal loop is real progress and
		              * outlasts the IWDG timeout: feed it */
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
	ui_progress(100, 100); /* a fault ends the scan: bar complete */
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

/* Pins the release test found "driven HIGH - output-like"
 * (release reading above RELEASE_LS_MAX_MV) although Stage 3
 * classified them INPUT, as a bit mask over DUT pins (bit
 * pin-1, the PB() convention of the Stage-4 section). Such a
 * pin is an output whose driver follows its inputs or sits
 * Hi-Z under the probe conditions, so the fight probe sees
 * an input while the release test sees the driven node —
 * the CD4046B's pin 13 (PC2 OUT, Hi-Z when its two inputs
 * sit equal) is the case on record. Recorded by
 * stage2_family(), read by the Stage-4 CD4046B predicate;
 * reset per scan beside fam_class. */
static uint16_t rel_out_mask __attribute__((unused)); /* still recorded by the Stage-2 release test; its only reader was the CD4046 predicate, removed with the index cut in this fork */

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
		iwdg_feed();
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
			band = "driven HIGH - output-like";
			/* Not a family vote (the pin is not an
			 * input at all), but the fact is Stage-4
			 * evidence: record it in rel_out_mask. */
			rel_out_mask |= (uint16_t)(1u << (pin - 1));
		} else {
			cmos++;
			band = "CMOS-class input";
		}
		(void)band; /* read only by the console line below */
		iwdg_feed(); /* one release test is one progress unit */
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
	} else if (cmos && !ls) {
		fam_class = FAM_CMOS;
		/* CMOS inputs leak <= 1 uA class, so a released
		 * node stays near 0 V. The release test cannot
		 * split HC from CD4000, and no other measurement
		 * in this build can either (a loaded drive reads
		 * the MCU side of the 330 ohm, not the DUT pin),
		 * so the CMOS verdict is reported plain. */
	} else if (ls && cmos) {
		fam_class = FAM_MIXED;
	} else {
		fam_class = FAM_NONE;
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
 * In the console build, any non-unanimous round set is logged
 * with its counts, so the next bench run shows whether a miss
 * was noise (rounds disagree) or systematic (all rounds
 * wrong). Returns 0 on success, -1 on bus fault; the median
 * probe voltages go to *med_v0 / *med_v1 for the console line.
 */
static int fight_verdict(int contact, int pin,
                         int *holds_high, int *holds_low,
                         int *med_v0, int *med_v1)
{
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
	(void)pin; /* read only by the rounds-disagree log line,
	 * removed with the narration in this fork */
	return 0;
}

static void stage3_classify(const powermap_t *m, int span,
                            int *n_in, int *n_out, uint8_t *pin_class)
{
	*n_in = 0;
	*n_out = 0;
	for (int pin = 1; pin <= span && pwr_active; pin++) {
		int c = pin_to_contact_m(m, pin);
#ifndef DEBUG
		/* Stage 3 owns units 77..93 of 100: pass 1 advances
		 * per pin (77..87), the re-probe per verdict
		 * (87..93) — the old one-unit-for-the-stage step
		 * was the bar's slowest crawl. */
		ui_progress(77 + ((pin - 1) * 10) / span, 100);
#endif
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
		iwdg_feed(); /* one verdict (6 probes, ≈ 96 ms worst on a
		              * slave pin) is Stage 3's feed unit */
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
	ui_progress(87, 100); /* pass 1 done; re-probe owns 87..93 */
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
		int rp_done = 0; /* re-probe verdicts so far (progress) */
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
			iwdg_feed(); /* the group is driven: progress */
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
				iwdg_feed(); /* re-probe verdict: same feed unit */
#ifndef DEBUG
				rp_done++;
				ui_progress(87 + (rp_done * 6) / (2 * span), 100);
#endif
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
} libentry_t;

/* The library index lives in the reduced block below (see its
 * own header): in this fork it holds only the three
 * Schmitt-split entries, all slave-resident — their step
 * streams are PK3 records on the slave, fetched whole over
 * CMD_FETCH. The full library's design notes are in the
 * Stage-4 header comment above and in tools/library_def.py. */

/* ==== LIBRARY INDEX — REDUCED FOR THIS FORK (hand-kept).
 * The master's generated 143-entry index (tools/gen_library.py)
 * is cut to the three Schmitt-split entries; the rows below are
 * those entries' generated rows, copied verbatim (tuple values
 * renumbered into the small S4_TUP). EXP_SLAVE_IDX preserves
 * the original emitted indices because the UNMODIFIED slave
 * serves CMD_FETCH from its own full table: local row i is
 * fetched from the slave as entry EXP_SLAVE_IDX[i].
 *   local 0 = slave  3: 00/132 twin        (NAND_TWIN, map 1)
 *   local 1 = slave  8: hex-inverter union (INV, map 1)
 *   local 2 = slave 56: CD4011/4093 twin   (CD, map 1)        */
#define NLIB 3
#define S4_NRES 0
static const uint32_t S4_DICT[] = {
};
static const uint8_t S4_BLOB[] = {

};
static const uint8_t S4_STRS[] = {

};
static const uint16_t S4_TUP[] = {
	0x1B1B, 0x04A4, 0x1515, 0x0AAA, 0x19B3, 0x060C,
};
static const uint8_t S4_TIDX[] = {
	0x00, 0x01, 0x02,
};
static const uint8_t S4_FLAGS[] = {
	0x11, 0x16, 0x1A,
};
static const uint16_t S4_MOFF[] = {
};
static const uint32_t S4_QPACK[] = {
};
static const uint8_t EXP_SLAVE_IDX[NLIB] = { 3, 8, 56 };
/* ==== END LIBRARY INDEX ==== */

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
		iwdg_feed(); /* one fetched chunk is one progress unit */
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
		iwdg_feed(); /* a pulse on slave pins is ≈ 25 ms of
		              * bus round trips inside a COUNT step:
		              * the per-pulse feed is what keeps the
		              * longest Stage-4 step inside the IWDG
		              * timeout (see the IWDG section) */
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
 * is a no-match), -1 = bus fault / refused drive. This fork
 * prints no per-step failure detail (narration cut); the
 * return value carries the verdict. */
static int s4_exec_step(const libentry_t *e, const step_t *s, int idx)
{
	(void)idx; /* read only by the console failure lines below */
	switch (s->op) {
	case OP_SET:
		for (int pin = 1; pin <= 16; pin++) {
			if (!(s->mask & PB(pin))) continue;
			if (s4_drive(pin, (s->values & PB(pin)) != 0) < 0) {
				return -1;
			}
		}
		return bus_fault ? -1 : 1;
	case OP_PULSE_N:
		if (s4_pulse(s->pin, s->cnt) < 0) {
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
		iwdg_feed(); /* one executed step is one progress unit */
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

/* Compose the honest name: family from Stage 3, the twin caveats
 * where static vectors cannot split a pair, and class wording
 * (never a bare 74-number) when the family evidence does not
 * support one. No drive measurement plays a part here: while a
 * channel drives, its ADC reads the MCU side of the 330 ohm, not
 * the DUT pin, so nothing in this build can confirm HC over
 * CD4000 — a CMOS match is always class-hedged, never a bare
 * 74HC number. */
static void s4_compose_name(const libentry_t *e, char *buf, unsigned n)
{
	switch (e->kind) {
	case EK_COUNTER:
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS%s", e->base);
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class %s (CMOS; HC not confirmed)", e->base);
		else
			snprintf(buf, n, "74-series %s (family indet.)", e->base);
		break;
	case EK_NAND_TWIN:
		/* 00 / 132 share the quad layout and one truth table;
		 * only the 132's Schmitt inputs differ, and nothing
		 * available to this build separates them — the twin
		 * verdict, exactly as for 04 / 14 below. */
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS00 / 74LS132 (Schmitt split not available)");
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class 00 / 132 (NAND; Schmitt split not available)");
		else
			snprintf(buf, n, "quad NAND (family indet.)");
		break;
	case EK_INV:
		/* 04 / 14 / 40106 share this layout and one truth table,
		 * and nothing available to this build separates them:
		 * the release test sees only "CMOS", and no drive
		 * measurement can classify (the ADC reads the MCU
		 * side of the 330 ohm while driving). The full
		 * union is listed. */
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS04 / 74LS14 (Schmitt split n/a)");
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "hex inverter, CMOS (74HC04 / 74HC14 / CD40106 / CD4069 / CD4584)");
		else
			snprintf(buf, n, "hex inverter (family indet.)");
		break;
	case EK_CD:
		if (fam_class == FAM_CMOS) {
			snprintf(buf, n, "CD%sB (%s)", e->base, e->label);
			break;
		}
		/* a TTL-type match on a CD-only layout has no real
		 * part; fall through to the generic wording */
	default: /* numbered gates and buffers */
		if (fam_class == FAM_LS)
			snprintf(buf, n, "74LS%s", e->base);
		else if (fam_class == FAM_CMOS)
			snprintf(buf, n, "74HC-class %s (%s)", e->base, e->label);
		else
			snprintf(buf, n, "%s (family indet.)", e->label);
		break;
	}
}

/* ------------------------------------------------------------------ */
/* SCHMITT_EXP — charge-dosing experiment. In this fork the           */
/* section is compiled in UNCONDITIONALLY: the mainline master        */
/* carries no experiment flag and no experiment code at all.          */
/*                                                                    */
/* Question: can timed charge dosing through the existing 330 ohm     */
/* channels separate Schmitt from plain CMOS inputs, upgrading the    */
/* 00/132 twin and hex-inverter union verdicts? The routine MEASURES  */
/* and REPORTS only — it never changes a printed verdict.             */
/*                                                                    */
/* Method: on one gate of the identified part (the twin's gate 1:     */
/* input pin 1, other input pin 2 held HIGH, output pin 3; the        */
/* union's inverter 1: input pin 1, output pin 2), reset the input    */
/* to one rail with a strong drive, then dose it toward the other     */
/* rail with the channel's weak internal pull for a timed number of   */
/* SysTick cycles (48 per us), release to Hi-Z, and read the output   */
/* and the pin voltage. A binary search over the dose finds the       */
/* rising flip dose (VT+) and the falling flip dose (VT-); the gap    */
/* VT+ - VT- is the hysteresis: ~0 V for a plain input, ~1 V for a    */
/* Schmitt input. The pin voltage read at the flip dose is the        */
/* primary measure; the dose counts are the cross-check (both         */
/* directions share one tau = R_pull x C_pin on the same pin).        */
/*                                                                    */
/* Scope and safety: CMOS verdicts only (a TTL-type input's own       */
/* current swamps the dose — refused, in words, below); the gate      */
/* must sit entirely on master contacts (the dosing is cycle-timed    */
/* locally; both bench verdicts are DIP-14 standard-seat parts, so    */
/* gate 1 qualifies); every drive goes through the channel's 330      */
/* ohm like the step engine's, the output pin is only ever read,      */
/* and the routine runs inside the scan's powered session under       */
/* the same 30 s cap (checked between trials). The parameter          */
/* arithmetic lives in schmitt_exp_model.py, alongside.               */
/*                                                                    */
/* DIAGNOSTIC VARIANT (2027-01-02): the search above is NOT what   */
/* this build runs. Every benched part — the plain 74HC04         */
/* included — failed both searches at the endpoint checks, so     */
/* the mechanism itself is in question (the pull never moves the  */
/* node / the flip is lost in the readback / the dose is far      */
/* shorter than intended). schmitt_exp_run() therefore runs a     */
/* fixed ladder of doses through the SAME exp_probe() sequence    */
/* and prints the raw pin and output levels per rung ([SXD]): the */
/* rungs discriminate the mechanism before anything is fixed.     */
/*                                                                    */
/* READBACK V2 (2027-01-02): the first ladder's verdict was that  */
/* the v1 readback overwhelmed the node — dose 0 already read at  */
/* the opposite rail with the output already flipped, the counted */
/* dose had no visible effect, and a 74HC04 and a 74HC132 agreed  */
/* to ~20 mV (a tester-side artifact). The dose sequence below is */
/* unchanged; only the readback is rebuilt, to the §7 fast        */
/* discipline of chan_release_test() (exp_fast_mv): 3-cycle       */
/* sampling, capacitor zeroed on the grounded GND contact, the    */
/* output — a stiff driven node, and the rung's verdict — read    */
/* first, the pin second as telemetry.                            */
/*                                                                    */
/* DOSE V3 (2027-01-02): the v2 ladder STILL flipped at dose 0,   */
/* with the release code-verified as a true analog Hi-Z — so the  */
/* artifact is in the dose delivery, not the release or the       */
/* readback. Two defects compound there: entering pull mode       */
/* through chan_set()/funPinMode costs ~1 us of register work     */
/* around the counted delay (at tau ~0.2-0.5 us — C_node is only   */
/* ~5-10 pF — that is ~2 tau of dose before the count starts),    */
/* and the pull-mode entry writes OUTDR while the pin is still    */
/* the reset's strong output, slamming the pad to the dose rail   */
/* at full strength for the mode-store gap (see exp_dose). The    */
/* dose is therefore delivered register-direct by exp_dose():     */
/* precomputed CFGLR values, OUTDR preset while the pin sits in   */
/* Hi-Z, the count in single SysTick cycles, rungs 0..128. The    */
/* v2 readback is unchanged.                                      */

#define EXP_DOSE_MAX 128u /* SysTick cycles (~2.7 us): the ladder
                           * top rung under register-direct
                           * dosing. The flip action is expected
                           * at a fraction of tau (tau ~0.2-0.5 us
                           * = 10-25 cycles), so the old
                           * 2048-cycle top rung — sized for the
                           * chan_set() dose mechanism — would
                           * sit far past saturation. */

/* The reporting is deliberately terse ([SXD] tag, one line per
 * rung): direction, dose, the pin voltage read back after the
 * release, the raw output level, and the flip verdict on
 * exp_probe's 2500 mV rule. No summary statistics — with the
 * search gone there is nothing to summarise, and the raw rungs
 * are the evidence the next step gets decided on. */
static void sx_note(const char *s)
{
	printf("[SX] %s\r\n", s);
}

/* Readback v2: one fast read of a master-side contact, built
 * exactly the way chan_release_test() reads (channels.h): the
 * ADC sample-time register is switched to 3 cycles (0.5 us
 * aperture at the 6 MHz ADC clock, ~2.3 us per conversion),
 * the sampling capacitor is zeroed by a throwaway conversion
 * on a grounded channel — the applied map's GND contact,
 * strapped to ground by its MOSFET for the whole powered
 * session — immediately before the measuring conversion, and
 * the 241-cycle configuration funAnalogInit() set is restored
 * on exit, so the scan stages around the experiment see the
 * ADC exactly as they expect it. One read completes in ~5 us.
 * An off-master contact (never the case for the experiment's
 * gates — schmitt_exp_run refuses those) falls back to the
 * plain read_mv(). */
static int exp_fast_mv(int contact)
{
	int li = chan_index_of_contact(contact);
	int gi = chan_index_of_contact(s4_map->gnd);
	if (li < 0 || gi < 0) return read_mv(contact);
	uint32_t saved = ADC1->SAMPTR2;
	ADC1->SAMPTR2 = 0; /* SMP fields (ch 0-9) = 000 -> 3 cycles */
	(void)chan_adc(gi); /* zero the sampling capacitor */
	uint16_t v = chan_adc(li);
	ADC1->SAMPTR2 = saved;
	return (int)((uint32_t)v * 5000u / 1023u);
}

/* Dose v3: register-direct, cycle-counted. Delivers one
 * rung's weak-pull dose to a master-local channel (idx = the
 * channel index of the dosed contact; the experiment only
 * doses master contacts, so the channel is always local).
 *
 * Everything that costs time is prepared BEFORE the timed
 * section: the port pointer and the pin's 4-bit CFGLR field
 * shift are resolved, and both full config-register values
 * are precomputed from the register's current contents —
 * dose_cfg with the field = IN_PUPD, rel_cfg with it =
 * IN_ANALOG.
 *
 * The OUTDR preset needs care, and its ordering is the
 * second half of the fix. OUTDR is the output data
 * register: writing it while the pin is an output drives
 * the pad. The old chan_set() pull-mode entry did exactly
 * that — it changed OUTDR from the reset drive's level to
 * the pull direction while the pin was still OUT_PP, so
 * the pad slammed to the dose rail at FULL strength for
 * the whole funPinMode read-modify-write that followed;
 * through 330 ohm into ~10 pF that is a complete charge
 * in nanoseconds, at every dose including 0, before the
 * counted dose even began. Here the pin is first released
 * to analog Hi-Z — the node holds the reset rail on its
 * own capacitance, the same assumption the §7 release test
 * samples at ~3 us — and OUTDR is written while the pin
 * is an input, where it drives nothing and only arms the
 * pull direction for the IN_PUPD store.
 *
 * The timed section itself is two stores and a deadline
 * wait, nothing else:
 *     t0 = SysTick->CNT;  port->CFGLR = dose_cfg;
 *     while ((int32_t)(SysTick->CNT - (t0 + dose)) < 0) ;
 *     port->CFGLR = rel_cfg;
 * Estimated overhead: the pull engages with the dose store
 * (~2-3 cycles after t0 is read) and ends when the release
 * store lands (~4-6 cycles after the deadline passes: one
 * poll iteration plus the store), so the delivered dose
 * is the counted cycles plus roughly +2..+6 cycles of
 * slop. Dose 0 is engage-and-release back-to-back — the
 * minimum this mechanism can deliver, on the order of
 * 5-10 cycles of pull: at tau ~10-25 cycles that is a
 * fraction of one tau, where the old mechanism's minimum
 * deliverable dose was ~2 tau. */
static void exp_dose(int idx, int rising, uint32_t dose)
{
	uint8_t pin = CHAN[idx].pin;
	GPIO_TypeDef *port = GpioOf(pin);
	uint32_t shift = 4u * (uint32_t)(pin & 0xfu);
	uint32_t cur = port->CFGLR;
	uint32_t dose_cfg = (cur & ~(0xfu << shift)) |
	                    ((uint32_t)GPIO_CNF_IN_PUPD << shift);
	uint32_t rel_cfg  = (cur & ~(0xfu << shift)) |
	                    ((uint32_t)GPIO_CNF_IN_ANALOG << shift);
	/* Release first, then preset OUTDR (see above). */
	port->CFGLR = rel_cfg;
	funDigitalWrite(pin, rising ? FUN_HIGH : FUN_LOW);
	/* --- timed section: two stores and the deadline --- */
	uint32_t t0 = SysTick->CNT;
	port->CFGLR = dose_cfg;
	while ((int32_t)(SysTick->CNT - (t0 + dose)) < 0) { }
	port->CFGLR = rel_cfg;
}

static int exp_probe(int c_in, int c_out, int rising,
                     uint32_t dose, int *mv_out, int *out_mv_out)
{
	/* Reset to the start rail (strong drive, saturating:
	 * 330 ohm x 40 pF = 13 ns against a 10 us pulse), dose
	 * with the weak pull — v3: register-direct and
	 * cycle-counted (exp_dose) — release, then read back
	 * with the v2 fast discipline (exp_fast_mv): the
	 * OUTPUT first — a DUT output is a stiff driven node
	 * the ADC cannot disturb, and its level is the rung's
	 * verdict — and the pin second, as telemetry (it has
	 * floated a few us longer by then; the value is
	 * evidence about the node, never the verdict). The
	 * ladder also wants the raw output level, so it is
	 * exported alongside the pin's. */
	set_contact(c_in, rising ? CHMODE_DRIVE0 : CHMODE_DRIVE1);
	Delay_Us(10);
	exp_dose(chan_index_of_contact(c_in), rising, dose);
	int out_mv = exp_fast_mv(c_out);
	int mv = exp_fast_mv(c_in);
	if (mv_out) *mv_out = mv;
	if (out_mv_out) *out_mv_out = out_mv;
	/* Both target gates invert: the output falls at VT+,
	 * rises at VT-. */
	return rising ? (out_mv < 2500) : (out_mv > 2500);
}

/* The ladder: fixed doses instead of the search — 0, 8, 16,
 * 32, 64 and EXP_DOSE_MAX cycles, the maximum run 3x for
 * stability — one [SXD] line per rung with the raw evidence
 * (pin mV after the release, raw output mV, flip verdict).
 * Dose 0 is NOT a true zero: under register-direct dosing
 * it is engage-and-release back-to-back, the minimum the
 * mechanism can deliver (~5-10 cycles of pull) — but where
 * the old mechanism's minimum was ~2 tau, this one is a
 * fraction of one tau, so the control rung is meaningful
 * again: the pin must sit near the reset rail and the
 * output must NOT flip; if even that rung misbehaves, the
 * fault is in the reset/read path, not in the dose. */
static void exp_ladder(int c_in, int c_out, int rising)
{
	static const uint32_t doses[] = { 0u, 8u, 16u, 32u, 64u,
	                                  EXP_DOSE_MAX, EXP_DOSE_MAX,
	                                  EXP_DOSE_MAX };
	int rep = 0;
	for (unsigned i = 0; i < sizeof(doses) / sizeof(doses[0]); i++) {
		if (power_expired()) {
			sx_note("aborted: power limit");
			return;
		}
		iwdg_feed(); /* one ladder rung is progress */
		int mv = 0, out_mv = 0;
		int flip = exp_probe(c_in, c_out, rising, doses[i],
		                     &mv, &out_mv);
		char suf[8] = "";
		if (doses[i] == EXP_DOSE_MAX) {
			rep++;
			snprintf(suf, sizeof(suf), " x%d", rep);
		}
		printf("[SXD] %s dose %lu%s pin %d mV out %d mV %s\r\n",
		       rising ? "UP" : "DN", (unsigned long)doses[i],
		       suf, mv, out_mv, flip ? "FLIP" : "noflip");
	}
}

static void schmitt_exp_run(const libentry_t *e)
{
	int pin_in, pin_hold, pin_out;
	if (e->kind == EK_NAND_TWIN) {
		pin_in = 1; pin_hold = 2; pin_out = 3;
	} else if (e->kind == EK_INV) {
		pin_in = 1; pin_hold = 0; pin_out = 2;
	} else {
		return;
	}
	sx_note("dose-ladder diagnostic (verdict unchanged)");
	if (fam_class != FAM_CMOS) {
		sx_note("refused: not CMOS (TTL current swamps dose)");
		return;
	}
	int c_in = pin_to_contact_m(s4_map, pin_in);
	int c_out = pin_to_contact_m(s4_map, pin_out);
	int c_hold = pin_hold ? pin_to_contact_m(s4_map, pin_hold) : 0;
	if (c_in > 8 || c_out > 8 || (pin_hold && c_hold > 8)) {
		sx_note("skipped: gate not on master contacts");
		return;
	}
	printf("[SXD] ladder gate in %d hold %d out %d\r\n",
	       pin_in, pin_hold, pin_out);
	if (pin_hold) set_contact(c_hold, CHMODE_DRIVE1);
	exp_ladder(c_in, c_out, 1);
	exp_ladder(c_in, c_out, 0);
	set_contact(c_in, CHMODE_HIZ);
	if (pin_hold) set_contact(c_hold, CHMODE_HIZ);
}
static void stage4_identify(const powermap_t *m, int span,
                            const uint8_t *pin_class)
{
#ifndef DEBUG
	ui_note("STAGE 4: FUNCTIONAL ID");
	/* Stage 4 owns units 96..100, advanced per candidate
	 * below and completed at the end of the stage — the old
	 * code granted the final unit at stage ENTRY, so the
	 * bar sat full through all of Stage 4. */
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

	for (unsigned i = 0; i < NLIB && pwr_active; i++) {
		iwdg_feed(); /* one candidate examined is progress */
		libentry_t ent;
		const libentry_t *e = &ent;
		lib_get(i, &ent);
#ifndef DEBUG
		ui_progress(96 + (int)((i * 3u) / NLIB), 100);
#endif
		if (&MAPS[e->map_idx] != m) continue;   /* wrong power map */
		if (!s4_pattern_match(e)) continue;     /* wrong pin pattern:
		                                         * not one pin driven */
		if (e->steps == NULL && !s4_fetch(EXP_SLAVE_IDX[i], &ent)) {
			printf("  Candidate %u: fetch failed.\r\n", EXP_SLAVE_IDX[i]);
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
			char name[128];
			s4_compose_name(e, name, sizeof(name));
#ifndef DEBUG
			/* Result screen v4: ui_screen_v4 builds the
			 * OLED name rows (family + IC code only; a
			 * mixed candidate set combines on one line,
			 * the hex-inverter union's two aside)
			 * and the function row from the entry, the
			 * family verdict and the confirmed modulus.
			 * The console name above (and its sim mirror)
			 * is untouched. s4_modulus was reset at the
			 * start of the winning s4_run_entry(), so it
			 * holds exactly this entry's confirmed
			 * modulus, or 0 if it recorded none. */
			ui_screen_v4(e->kind, e->base, e->label, fam_class,
			             s4_modulus, ui_name, sizeof(ui_name),
			             ui_func, sizeof(ui_func),
			             ui_snote, sizeof(ui_snote));
#endif
			if (e->kind == EK_COUNTER && s4_modulus)
				printf("  Identified: %s (COUNT modulus %d confirmed).\r\n",
				       name, s4_modulus);
			else
				printf("  Identified: %s.\r\n", name);
			/* Charge-dosing experiment: measures and
			 * reports only, in this same powered
			 * session; the verdict above stands. */
			if (e->kind == EK_NAND_TWIN || e->kind == EK_INV)
				schmitt_exp_run(e);
			break;
		}
	}
	if (!pwr_active) return;
#ifndef DEBUG
	ui_progress(100, 100); /* Stage 4 done: bar complete */
#endif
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

#ifndef DEBUG
	ui_note("STAGE 2: POWER ON");
	ui_progress(77, 100);
#endif
	fam_class = FAM_NONE; /* per-scan state for Stages 3/4 */
	rel_out_mask = 0;
	if (!power_on(m)) return; /* the abort path already removed power */
	stage2_census(m, span);
	if (pwr_active) {
		uint8_t pin_class[17] = { 0 };
		int n_in = 0, n_out = 0;
#ifndef DEBUG
		ui_note("STAGE 3: PIN CLASS");
		/* No boundary unit here any more: Stage 3 advances
		 * the bar per verdict inside stage3_classify
		 * (77..93) — one unit for the whole stage was the
		 * old bar's slowest step. */
#endif
		stage3_classify(m, span, &n_in, &n_out, pin_class);
#ifndef DEBUG
		ui_progress(93, 100); /* Stage 3 done (no-op if a fault
		                       * screen already completed the bar) */
#endif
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
#ifndef DEBUG
			ui_progress(95, 100); /* family verdict done */
#endif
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
				/* Stage 4 in the same powered session, gated
				 * by the re-confirmed rail like everything
				 * else above. */
#ifndef DEBUG
				ui_progress(96, 100); /* rail re-confirmed */
#endif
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
		/* Empty socket: a normal scan outcome, and it must
		 * END like one. This early return predates the OLED
		 * (initial import): on the console build the line
		 * below was the whole ending, but the product build
		 * never drew a result screen for this branch — the
		 * no-hit branch further down got ui_result() when
		 * the screens landed, this one was never routed
		 * through it — so the OLED stayed on the Stage-0
		 * progress screen forever and the tester looked
		 * frozen mid-scan (the button loop underneath was
		 * alive all along). Route it through the same
		 * no-match ending: the Result line on the console,
		 * the no-power result screen on the OLED. */
		printf("[SCAN] No chip detected (empty socket).\r\n");
		printf("[SCAN] Result: NO MATCH (no power applied).\r\n");
#ifndef DEBUG
		ui_progress(100, 100); /* scan over: bar complete */
		ui_result(NULL, NULL, NULL, NULL, -1, -1, NULL, 0, NULL, 0, 0);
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
	 * geometry. One pass collects both kinds of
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
		}
	}


#ifndef DEBUG
	ui_note("STAGE 1: MAP MATCH");
	ui_progress(75, 100);
#endif

	if (hit) {
		/* A qualifying match is the only door into the powered
		 * stages; run_powered_stages itself refuses maps the
		 * fitted gates cannot serve. */
		run_powered_stages(hit, span);
	} else {
		printf("[SCAN] Result: NO MATCH (no power applied).\r\n");
#ifndef DEBUG
		ui_progress(100, 100); /* scan over: bar complete */
		ui_result(NULL, NULL, NULL, NULL, -1, -1, NULL, 0, NULL, 0, 0);
#endif
	}
}

static void do_scan(const char *trigger)
{
	(void)trigger; /* read only by the console line below */
#ifndef DEBUG
	ui_scan_start();
#endif
	printf("\r\n[SCAN] %s - identifying.\r\n", trigger);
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
	funAnalogInit();
	/* Plan Rev 6/7: ADC prescaler /8 set explicitly (6 MHz). */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	iwdg_init(); /* plan §5 layer (b): hardware watchdog on,
	              * ≈ 500 ms nominal — started only after the
	              * gate latches were preloaded OFF above, so a
	              * watchdog reset always lands on safe gates */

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
	printf("[BOOT] DIAGNOSTIC build: [SXD] dose ladder, dose v3 (register-direct), readback v2 (S7 fast sampling, output first).\r\n");
	frame_t f;
	if (!bus_cmd(CMD_PING, NULL, 0, &f) || f.len < 1 ||
	    f.payload[0] != BUS_ACK)
		printf("NO RESPONSE (check PC6 wire / slave power).\r\n");
	/* Gate sanity at boot, fail closed: note whether either of
	 * the slave's VCC gates reports ON, then ALWAYS send
	 * ALL_OFF and require positive proof — a POLL reply with
	 * both VCC bits clear. No reply, a short reply, or a VCC
	 * still on all mean the gates' state is unproven, and an
	 * unproven gate disables scanning entirely: the socket
	 * cannot be trusted unpowered. (The master's own gates are
	 * this chip's latches, preloaded OFF in gates_master_init
	 * before any output mode was enabled.) */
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
	iwdg_feed(); /* the boot block above is the audit's bounded
	              * gap (≈ 300 ms worst, see the IWDG section) */

	int btn_armed = 0; /* set once the button has been seen
	                    * released; a scan needs a fresh
	                    * released -> pressed transition, so a
	                    * button held from boot — or still held
	                    * after a scan — can never retrigger */

	for (;;) {
		iwdg_feed(); /* once per pass: a live idle loop is the
		              * progress the watchdog exists to see */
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
