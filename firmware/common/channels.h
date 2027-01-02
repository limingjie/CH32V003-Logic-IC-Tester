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
#include "pinmap.h"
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

/* ADC counts 0..1023 (10-bit, VDD reference). Call funAnalogInit() first.
 *
 * The register sequence is ch32fun's funAnalogRead(), except that
 * function's EOC wait spins unbounded — the only unbounded wait in
 * either firmware. Here the wait carries a ~1 ms SysTick deadline
 * (a conversion takes 2.3-42 us, so the headroom is ~25-400x):
 * on timeout return 0, a reading callers already tolerate, rather
 * than hang a scan or the slave's command loop. Every ADC read in
 * both firmwares funnels through this function (chan_release_test
 * included), so the deadline covers all of them. */
static inline uint16_t chan_adc(int idx)
{
	ADC1->RSQR3 = CHAN[idx].adc;
	ADC1->CTLR2 |= ADC_SWSTART; /* start sw conversion (auto clears) */
	uint32_t t0 = bus_now();
	while (!(ADC1->STATR & ADC_EOC)) {
		if ((int32_t)(bus_now() - (t0 + BUS_MS(1))) >= 0) return 0;
	}
	return (uint16_t)ADC1->RDATAR;
}

static inline int chan_level(int idx)
{
	return funDigitalRead(CHAN[idx].pin);
}

/*
 * Plan §7 Stage-2 release test, exactly as specified there: drive
 * the pin LOW 10 us, release it to Hi-Z, and sample the node at
 * ~3 us with the shortest sample time on this chip's grid
 * (3 cycles = 0.5 us aperture at the 6 MHz ADC clock; conversion
 * ~2.3 us, started ~2.5 us after release so the aperture straddles
 * the ~3 us point). An LS input sources ~0.36 mA and flies up to
 * its float level (1.4-3.6 V) in well under a microsecond; an
 * HC/CD4000 input leaks <= 1 uA and is still <= ~0.2 V at 3 us.
 * Verdict threshold ~0.5 V (caller's job).
 *
 * §7 also requires converting a grounded channel immediately
 * before each release test to zero the sampling capacitor: the
 * tested channel itself, while it is still driven LOW, serves as
 * that grounded channel (one throwaway conversion), so the
 * capacitor starts the measuring conversion at the node's own
 * release voltage. The ADC sample-time register is switched to
 * 3 cycles for the test and restored afterwards (funAnalogInit
 * set 241 cycles for the static reads).
 */
static inline uint16_t chan_release_test(int idx)
{
	uint32_t saved = ADC1->SAMPTR2;
	ADC1->SAMPTR2 = 0; /* SMP fields (ch 0-9) = 000 -> 3 cycles */
	chan_set(idx, CHMODE_DRIVE0);
	Delay_Us(10);
	(void)chan_adc(idx);       /* zero the sampling capacitor */
	chan_set(idx, CHMODE_HIZ); /* release */
	Delay_Us(2);
	uint16_t v = chan_adc(idx); /* aperture straddles ~3 us */
	ADC1->SAMPTR2 = saved;
	return v;
}

#endif /* CHANNELS_H */
