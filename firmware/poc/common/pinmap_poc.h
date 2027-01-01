/*
 * pinmap_poc.h — POC channel tables (Lite-16 unpowered detection).
 *
 * One table per chip, in the fan-out order settled for Lite-16
 * (ADC channels A7,A4,A5,A3,A6,A1,A0,A2). SLAVE_BUILD selects U2's
 * half. `pin` is the ch32fun pin constant, `adc` the ADC channel
 * number for funAnalogRead(), `contact` the ZIF socket contact.
 *
 *   U1 MASTER: contacts 1..8   (left column,  B1..B8)
 *   U2 SLAVE : contacts 16..9  (right column, T1..T8)
 */
#ifndef PINMAP_POC_H
#define PINMAP_POC_H

#include <stdint.h>
#include "ch32fun.h"

typedef struct {
	uint8_t pin;     /* ch32fun pin constant (PA1, PD4, ...) */
	uint8_t adc;     /* ADC channel number 0..7 */
	uint8_t contact; /* socket contact 1..16 */
} chan_t;

#define NCHAN 8

/* Contact served by channel index i, per chip (fan-out order).
 * The master uses POC_SLAVE_CONTACTS to decode CMD_READ replies. */
static const uint8_t POC_MASTER_CONTACTS[NCHAN] __attribute__((unused)) = { 1, 2, 3, 4, 5, 6, 7, 8 };
static const uint8_t POC_SLAVE_CONTACTS[NCHAN]  __attribute__((unused)) = { 16, 15, 14, 13, 12, 11, 10, 9 };

#ifdef SLAVE_BUILD
static const chan_t CHAN[NCHAN] = {
	{ PD4, 7, 16 }, { PD3, 4, 15 }, { PD5, 5, 14 }, { PD2, 3, 13 },
	{ PD6, 6, 12 }, { PA1, 1, 11 }, { PA2, 0, 10 }, { PC4, 2,  9 },
};
#else
static const chan_t CHAN[NCHAN] = {
	{ PD4, 7, 1 }, { PD3, 4, 2 }, { PD5, 5, 3 }, { PD2, 3, 4 },
	{ PD6, 6, 5 }, { PA1, 1, 6 }, { PA2, 0, 7 }, { PC4, 2, 8 },
};
#endif

/* Index (0..7) of the local channel serving a socket contact, or -1. */
static inline int chan_index_of_contact(int contact)
{
	for (int i = 0; i < NCHAN; i++)
		if (CHAN[i].contact == contact) return i;
	return -1;
}

#endif /* PINMAP_POC_H */
