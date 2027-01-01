/*
 * slave.c — Lite-16 POC SLAVE (U2, CH32V003F4P6).
 *
 * A dumb pin executor for socket contacts 16..9 plus the UI button
 * on PC1. It speaks the §5 bus protocol on PC6: PING, POLL (button
 * + status), SETCH (apply 8 channel modes), READ (8 ADC values +
 * packed levels), ALL_OFF, SET_GATES, RELTEST (the §7 release
 * test, executed locally — its ~3 us sample point cannot cross
 * a millisecond bus), FETCH (serve a slave-resident Stage 4
 * library image in <= 20-byte chunks; the master assembles it
 * and executes it locally — this chip still never runs a test).
 *
 * ONE power gate is fitted in this POC build: Q9, the VCC switch
 * for contact 16 — CJ2301 (P-channel, active LOW) on PC0, with a
 * 100 kohm pull-up holding it OFF whenever this chip is in reset.
 * The gate latch is preloaded HIGH (OFF) before PC0 becomes an
 * output, before any bus activity (plan §6 bring-up rule).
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
 * The channels only ever pull/drive through 330 ohm; the gate is
 * the only thing here that can power the DUT, and it is driven
 * exclusively by apply_gate() below.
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
#define GATE_VCC_PIN PC0 /* Q9 gate: CJ2301 VCC C16, active LOW,
                          * 100k pull-up = OFF at reset (pinmap-v4) */

static uint8_t cur_mode[NCHAN]; /* shadow, for the watchdog state check */
static uint8_t wd_tripped;      /* sticky: watchdog forced ALL_OFF (POLL status) */
static uint8_t gate_vcc_on;     /* the gate output latch's state (1 = ON) */

/* The ONLY writer of the gate pin after gate_init(). */
static void apply_gate(int on)
{
	funDigitalWrite(GATE_VCC_PIN, on ? FUN_LOW : FUN_HIGH);
	gate_vcc_on = on ? 1 : 0;
}

/*
 * Plan §6 bring-up: the port clocks are already on (funGpioInitAll
 * ran first); preload the output latch to OFF — HIGH for this
 * P-channel gate — BEFORE setting PC0 to output mode. The latch
 * resets to 0, so enabling output mode first would drive the gate
 * LOW and apply VCC before anything else in the system ran.
 */
static void gate_init(void)
{
	funDigitalWrite(GATE_VCC_PIN, FUN_HIGH); /* OFF */
	funPinMode(GATE_VCC_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
	gate_vcc_on = 0;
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
	apply_gate(0); /* VCC off before anything else (plan §6) */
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
				                   (gate_vcc_on ? POLL_STATUS_VCC_ON : 0));
				reply(CMD_POLL, pay, 2);
				break;
			}
			case CMD_SET_GATES:
				if (f.len == 1) {
					/* Only bit0 exists in this build (VCC C16). */
					apply_gate(f.payload[0] & GATE_BIT_VCC16);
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
					 * payload. Silence for master-resident
					 * entries and out-of-range offsets. */
					unsigned idx = f.payload[0];
					uint16_t off = (uint16_t)(f.payload[1] |
					               ((uint16_t)f.payload[2] << 8));
					if (idx < S4_NLIB && S4S_OFF[idx] != 0xFFFF) {
						const uint8_t *img =
							S4S_IMAGE + S4S_OFF[idx];
						uint16_t total = (uint16_t)(img[0] |
						               ((uint16_t)img[1] << 8));
						if (off < total) {
							uint16_t n = (uint16_t)(total - off);
							if (n > BUS_MAX_PAY) n = BUS_MAX_PAY;
							reply(CMD_FETCH, img + off,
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
		 * ALL_OFF (channels Hi-Z AND the VCC gate off). The gate
		 * counts as "not off" even when every channel is Hi-Z:
		 * a powered DUT must never be left behind by a dead bus. */
		if ((!all_hiz() || gate_vcc_on) &&
		    (uint32_t)(bus_now() - last_valid) > BUS_MS(500)) {
			apply_all_off();
			wd_tripped = 1;
		}
	}
}
