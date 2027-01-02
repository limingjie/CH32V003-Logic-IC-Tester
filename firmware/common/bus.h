/*
 * bus.h — Lite-16 inter-chip bus (FIRMWARE-PLAN §5).
 *
 * ONE half-duplex software UART on PC6 of both chips, 57600 8N1 at
 * 48 MHz (833 SysTick cycles/bit). U1 is master and the only
 * initiator; U2 answers only when spoken to, >= 200 us after the
 * master's frame ends. Idle: nobody drives; the line rests high on
 * the listeners' internal pull-ups. TX is a SysTick-timed bit loop
 * with interrupts masked per byte; RX is EXTI falling-edge (start
 * bit) + SysTick sampling. Frame: [0xA5][cmd][len][payload][CRC-8
 * poly 0x07]. Bad CRC = silence; the master retries <= 3 times.
 *
 * Included by both firmwares; everything is static/inline.
 */
#ifndef BUS_H
#define BUS_H

#include <stdint.h>
#include <string.h>
#include "ch32fun.h"

#define BUS_PIN        PC6
#define BUS_BIT_TICKS  833u /* 48 MHz / 57600 = 833.33, error < 0.05% */
#define BUS_SYNC       0xA5
#define BUS_MAX_PAY    20

/* Commands (master -> slave). A response reuses the command code. */
#define CMD_PING      0x01 /* resp: 1 byte, BUS_ACK */
#define CMD_POLL      0x02 /* resp: 2 bytes, see the POLL payload below */
#define CMD_SETCH     0x03 /* payload: 8 channel mode bytes; resp: BUS_ACK */
#define CMD_READ      0x04 /* resp: 8 x uint16 ADC (LE) + 1 packed level byte */
#define CMD_ALL_OFF   0x05 /* all slave channels Hi-Z + gate OFF; resp: BUS_ACK */
#define CMD_SET_GATES 0x06 /* payload: 1 byte bitmask (GATE_BIT_*); resp: BUS_ACK */
#define CMD_RELTEST   0x07 /* payload: 1 byte channel index; resp: 2 bytes
                            * ADC counts (LE) from the slave-local §7
                            * release test (its timing is ~3 us — it
                            * cannot be orchestrated over this bus) */
#define CMD_FETCH     0x08 /* payload: [entry index][offset u16 LE];
                            * resp: up to BUS_MAX_PAY bytes of the
                            * entry's library image (slave flash,
                            * library_slave.h) starting at offset.
                            * No response if the entry is not
                            * slave-resident or offset >= image size.
                            * The master assembles the whole image
                            * (its first 2 bytes are its total length)
                            * and executes it locally — step timing
                            * never crosses the bus. */
#define BUS_ACK     0x5A

/* CMD_POLL response payload:
 *   byte 0: bit0 = button pressed (slave PC1 low)
 *   byte 1: status bits (POLL_STATUS_*) — the slave's self-report.
 *           The master relays it to its SWIO console verbatim in
 *           meaning; the slave itself never prints anything. */
#define POLL_STATUS_HIZ    0x01 /* all slave channels currently Hi-Z */
#define POLL_STATUS_WDTRIP 0x02 /* protocol watchdog forced ALL_OFF since boot */
#define POLL_STATUS_VCC_ON 0x04 /* slave's VCC T1 (contact 16) gate latch is ON (PC0 low) */
#define POLL_STATUS_VCC13_ON 0x08 /* slave's VCC T4 (contact 13) gate latch is ON (PD0 low) */

/* CMD_SET_GATES payload bits: the byte is the complete desired
 * state of the slave's two VCC gates (6-gate design). Q9, the VCC
 * switch for contact 16 / T1 (CJ2301 on U2 PC0, active LOW), and
 * Q2, the VCC switch for contact 13 / T4 (CJ2301 on U2 PD0,
 * active LOW). The third VCC gate (Q1, contact 1 / B1) and all
 * three GND gates live on the master and never cross the bus. */
#define GATE_BIT_VCC16 0x01 /* 1 = VCC contact 16 (T1) ON */
#define GATE_BIT_VCC13 0x02 /* 1 = VCC contact 13 (T4) ON */

/* Channel mode codes (CMD_SETCH payload, channels.h applies them). */
#define CHMODE_HIZ    0
#define CHMODE_DRIVE0 1
#define CHMODE_DRIVE1 2
#define CHMODE_PULLUP 3
#define CHMODE_PULLDN 4

/* CRC-8, poly 0x07, init 0x00 (plan §5). */
static inline uint8_t bus_crc8(const uint8_t *d, int n)
{
	uint8_t crc = 0;
	for (int i = 0; i < n; i++) {
		crc ^= d[i];
		for (int b = 0; b < 8; b++)
			crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07)
			                   : (uint8_t)(crc << 1);
	}
	return crc;
}

/* ------------------------------------------------------------------ */
/* Wire level                                                          */

/* SysTick runs at HCLK = 48 MHz (FUNCONF_SYSTICK_USE_HCLK=1). */
static inline uint32_t bus_now(void) { return SysTick->CNT; }
#define BUS_US(us) ((uint32_t)(us) * 48u)
#define BUS_MS(ms) ((uint32_t)(ms) * 48000u)

static inline void bus_pin_listen(void)
{
	funDigitalWrite(BUS_PIN, FUN_HIGH); /* pull-up while listening */
	funPinMode(BUS_PIN, GPIO_CNF_IN_PUPD);
}

static inline void bus_pin_drive(void)
{
	funDigitalWrite(BUS_PIN, FUN_HIGH); /* idle high before enabling driver */
	funPinMode(BUS_PIN, GPIO_CFGLR_OUT_10Mhz_PP);
}

static volatile uint32_t rx_t0;     /* SysTick count at the start-bit edge */
static volatile int      rx_pending; /* EXTI saw a start bit */

/* Mask/unmask our own EXTI line so our TX edges never self-trigger. */
static inline void bus_exti_mask(int on)
{
	if (on) EXTI->INTENR |= (1u << 6);
	else    EXTI->INTENR &= ~(1u << 6);
	EXTI->INTFR = (1u << 6); /* clear any stale pending */
}

void EXTI7_0_IRQHandler(void) INTERRUPT_DECORATOR;
void EXTI7_0_IRQHandler(void)
{
	if (EXTI->INTFR & (1u << 6)) {
		EXTI->INTFR = (1u << 6);
		if (!rx_pending) {
			rx_t0 = bus_now();
			rx_pending = 1;
			EXTI->INTENR &= ~(1u << 6); /* off until byte is sampled */
		}
	}
}

static inline void bus_init(void)
{
	funGpioInitAll();
	bus_pin_listen();
	/* Route EXTI6 to port C (field value 2) and arm falling edge. */
	AFIO->EXTICR = (AFIO->EXTICR & ~AFIO_EXTICR_EXTI6) | (2u << 12);
	EXTI->FTENR |= (1u << 6);
	EXTI->RTENR &= ~(1u << 6);
	rx_pending = 0;
	bus_exti_mask(1);
	NVIC_EnableIRQ(EXTI7_0_IRQn);
	__enable_irq();
}

/* Transmit n bytes, then release the line back to listen mode. */
static void bus_tx(const uint8_t *d, int n)
{
	bus_exti_mask(0);
	bus_pin_drive();
	DelaySysTick(BUS_US(30)); /* let the level settle high before start */
	for (int i = 0; i < n; i++) {
		uint8_t b = d[i];
		__disable_irq(); /* plan §5: interrupts masked per byte */
		uint32_t t = bus_now();
		funDigitalWrite(BUS_PIN, FUN_LOW); /* start bit */
		for (int bit = 0; bit < 8; bit++) {
			while ((int32_t)(bus_now() - (t + BUS_BIT_TICKS * (uint32_t)(bit + 1))) < 0) { }
			funDigitalWrite(BUS_PIN, (b >> bit) & 1);
		}
		while ((int32_t)(bus_now() - (t + BUS_BIT_TICKS * 9u)) < 0) { }
		funDigitalWrite(BUS_PIN, FUN_HIGH); /* stop bit */
		while ((int32_t)(bus_now() - (t + BUS_BIT_TICKS * 10u)) < 0) { }
		__enable_irq();
	}
	bus_pin_listen();
	bus_exti_mask(1);
}

/* ------------------------------------------------------------------ */
/* Byte pump: call often; turns a pending start bit into a byte.       */

#define BUS_RING 64
static uint8_t  rx_ring[BUS_RING];
static volatile uint8_t rx_head, rx_tail;

static void bus_poll(void)
{
	if (!rx_pending) return;
	uint32_t t0 = rx_t0;
	uint8_t b = 0;
	/* Clear the EXTI flag BEFORE sampling, not in the exit path:
	 * an edge arriving during sampling (or in the exit path) then
	 * stays latched and re-fires the ISR at re-arm, instead of
	 * being wiped by a post-sampling clear, which lost the next
	 * frame's first byte (retry exhaustion then aborted the scan
	 * via bus_fault — the intermittent Stage-0 "freeze"). */
	EXTI->INTFR = (1u << 6);
	for (int bit = 0; bit < 8; bit++) {
		uint32_t at = t0 + BUS_BIT_TICKS * (uint32_t)(bit + 1) + BUS_BIT_TICKS / 2;
		while ((int32_t)(bus_now() - at) < 0) { }
		if (funDigitalRead(BUS_PIN)) b |= (uint8_t)(1u << bit);
	}
	uint32_t stop_at = t0 + BUS_BIT_TICKS * 9u + BUS_BIT_TICKS / 2;
	while ((int32_t)(bus_now() - stop_at) < 0) { }
	rx_pending = 0;
	uint8_t nh = (uint8_t)((rx_head + 1) % BUS_RING);
	if (nh != rx_tail) { rx_ring[rx_head] = b; rx_head = nh; }
	EXTI->INTENR |= (1u << 6);
	/* Re-arm seed: line already low but no start bit latched
	 * (rx_pending still 0) — a byte is in progress whose edge was
	 * lost elsewhere; seed the pending state so it is sampled
	 * rather than dropped. Mirrors the ISR: INTENR stays off
	 * until the byte is sampled. */
	if (!rx_pending && !funDigitalRead(BUS_PIN)) {
		rx_t0 = bus_now();
		rx_pending = 1;
		EXTI->INTENR &= ~(1u << 6);
	}
}

static inline int bus_rx_avail(void) { return rx_head != rx_tail; }

static inline int bus_rx_byte(void)
{
	uint8_t b = rx_ring[rx_tail];
	rx_tail = (uint8_t)((rx_tail + 1) % BUS_RING);
	return b;
}

/* ------------------------------------------------------------------ */
/* Frames                                                              */

typedef struct {
	uint8_t cmd;
	uint8_t len;
	uint8_t payload[BUS_MAX_PAY];
} frame_t;

static void bus_send(uint8_t cmd, const uint8_t *pay, uint8_t len)
{
	uint8_t buf[4 + BUS_MAX_PAY];
	buf[0] = BUS_SYNC;
	buf[1] = cmd;
	buf[2] = len;
	if (len) memcpy(buf + 3, pay, len);
	buf[3 + len] = bus_crc8(buf + 1, 2 + len); /* over cmd,len,payload */
	bus_tx(buf, 4 + len);
}

/*
 * Receive one frame. Returns 1 on a valid frame, 0 on timeout,
 * -1 on a bad-CRC/format frame (caller stays silent, per plan §5).
 * A partial frame that stalls > 5 ms is abandoned (resync).
 */
static int bus_recv(frame_t *f, uint32_t timeout_ms)
{
	uint8_t st = 0, cmd = 0, len = 0, idx = 0;
	uint8_t pay[BUS_MAX_PAY];
	uint32_t deadline = bus_now() + BUS_MS(timeout_ms);
	uint32_t last_byte = bus_now();

	for (;;) {
		bus_poll();
		if (bus_rx_avail()) {
			uint8_t b = (uint8_t)bus_rx_byte();
			last_byte = bus_now();
			switch (st) {
			case 0: if (b == BUS_SYNC) st = 1; break;
			case 1: cmd = b; st = 2; break;
			case 2:
				len = b;
				if (len > BUS_MAX_PAY) return -1;
				idx = 0; st = len ? 3 : 4;
				break;
			case 3:
				pay[idx++] = b;
				if (idx >= len) st = 4;
				break;
			case 4: {
				uint8_t raw[2 + BUS_MAX_PAY];
				raw[0] = cmd; raw[1] = len;
				if (len) memcpy(raw + 2, pay, len);
				if (b != bus_crc8(raw, 2 + len)) return -1;
				f->cmd = cmd; f->len = len;
				if (len) memcpy(f->payload, pay, len);
				return 1;
			}
			}
		}
		if ((int32_t)(bus_now() - deadline) >= 0) return 0;
		if (st != 0 && (int32_t)(bus_now() - last_byte) > (int32_t)BUS_MS(5)) {
			st = 0; /* stalled partial frame: resync */
		}
	}
}

#endif /* BUS_H */
