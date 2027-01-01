#ifndef __FUNCONFIG_H
#define __FUNCONFIG_H

/* Lite-16 POC slave (U2). Same clock setup as the master:
 * 48 MHz, SysTick at HCLK for the bus bit timing (plan Rev 8). */
#define FUNCONF_USE_PLL           1
#define FUNCONF_USE_HSI           1
#define FUNCONF_USE_HSE           0
#define FUNCONF_SYSTEM_CORE_CLOCK 48000000
#define FUNCONF_SYSTICK_USE_HCLK  1
#define FUNCONF_USE_DEBUGPRINTF   0
#define FUNCONF_USE_UARTPRINTF    0
#define FUNCONF_NULL_PRINTF       1
#define FUNCONF_DEBUG_HARDFAULT   0

#endif
