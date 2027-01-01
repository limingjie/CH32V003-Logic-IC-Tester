/*
 * slave.c — Lite-16 POC SLAVE (U2, CH32V003F4P6).
 *
 * A dumb pin executor for socket contacts 16..9 plus the UI button
 * on PC1. It speaks the §5 bus protocol on PC6 and does exactly
 * five things: PING, POLL (button + status), SETCH (apply 8 channel
 * modes), READ (8 ADC values + packed levels), ALL_OFF.
 *
 * Safety rule (plan §5, protocol layer): if no valid frame of any
 * kind arrives for 500 ms, force ALL_OFF — every channel Hi-Z.
 * A bad-CRC frame gets silence, never a reply.
 *
 * POC scope: no MOSFETs, no gates, no OLED. Nothing here can power
 * the DUT; the channels only ever pull/drive through 330 ohm.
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

#define BUTTON_PIN PC1 /* press = LOW, internal pull-up (plan App. A) */

static uint8_t cur_mode[NCHAN]; /* shadow, for the watchdog state check */
static uint8_t wd_tripped;      /* sticky: watchdog forced ALL_OFF (POLL status) */

static void apply_all_off(void)
{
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
	funGpioInitAll(); /* port clocks before any funPinMode (chan_set) */
	funAnalogInit();
	/* Plan Rev 6/7: set the ADC prescaler explicitly to /8
	 * (6 MHz from 48 MHz HCLK); funAnalogInit leaves HCLK/2. */
	RCC->CFGR0 = (RCC->CFGR0 & ~RCC_ADCPRE) | RCC_ADCPRE_DIV8;

	apply_all_off();
	funPinMode(BUTTON_PIN, GPIO_CNF_IN_PUPD);
	funDigitalWrite(BUTTON_PIN, FUN_HIGH); /* pull-up */
	bus_init();

	frame_t f;
	uint32_t last_valid = bus_now(); /* watchdog epoch (protocol layer) */

	for (;;) {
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
				                   (wd_tripped ? POLL_STATUS_WDTRIP : 0));
				reply(CMD_POLL, pay, 2);
				break;
			}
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

		/* Protocol watchdog: 500 ms without a valid frame -> ALL_OFF. */
		if (!all_hiz() &&
		    (uint32_t)(bus_now() - last_valid) > BUS_MS(500)) {
			apply_all_off();
			wd_tripped = 1;
		}
	}
}
