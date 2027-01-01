/*
 * channels.h — apply a bus channel mode to a local pin, read it back.
 * Shared by master (for its own 8 contacts) and slave.
 *
 * Mode codes are the bus.h CHMODE_* values. ADC reads work in the
 * pull modes too: the ADC mux samples the pad regardless of the
 * digital input buffer, which is exactly what Stage 0 needs
 * (weak pull applied, node voltage measured on the same pin).
 */
#ifndef CHANNELS_H
#define CHANNELS_H

#include "ch32fun.h"
#include "pinmap_poc.h"
#include "bus.h" /* CHMODE_* */

/* Set OUTDR before switching mode so a driven pin never glitches. */
static inline void chan_set(int idx, uint8_t mode)
{
	uint8_t pin = CHAN[idx].pin;
	switch (mode) {
	case CHMODE_DRIVE0:
		funDigitalWrite(pin, FUN_LOW);
		funPinMode(pin, GPIO_CFGLR_OUT_10Mhz_PP);
		break;
	case CHMODE_DRIVE1:
		funDigitalWrite(pin, FUN_HIGH);
		funPinMode(pin, GPIO_CFGLR_OUT_10Mhz_PP);
		break;
	case CHMODE_PULLUP:
		funDigitalWrite(pin, FUN_HIGH); /* OUTDR=1 selects pull-up */
		funPinMode(pin, GPIO_CNF_IN_PUPD);
		break;
	case CHMODE_PULLDN:
		funDigitalWrite(pin, FUN_LOW); /* OUTDR=0 selects pull-down */
		funPinMode(pin, GPIO_CNF_IN_PUPD);
		break;
	case CHMODE_HIZ:
	default:
		funPinMode(pin, GPIO_CNF_IN_ANALOG); /* lowest leakage, ADC-ready */
		break;
	}
}

static inline void chan_all_hiz(void)
{
	for (int i = 0; i < NCHAN; i++) chan_set(i, CHMODE_HIZ);
}

/* ADC counts 0..1023 (10-bit, VDD reference). Call funAnalogInit() first. */
static inline uint16_t chan_adc(int idx)
{
	return (uint16_t)funAnalogRead(CHAN[idx].adc);
}

static inline int chan_level(int idx)
{
	return funDigitalRead(CHAN[idx].pin);
}

#endif /* CHANNELS_H */
