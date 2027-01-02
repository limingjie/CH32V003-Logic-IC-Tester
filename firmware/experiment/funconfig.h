#ifndef __FUNCONFIG_H
#define __FUNCONFIG_H

/* Lite-16 experiment firmware (U1, forked master). 48 MHz full
 * speed — the tester does not need the flashlight build's power
 * saving (plan Rev 8). */
#define FUNCONF_USE_PLL           1
#define FUNCONF_USE_HSI           1
#define FUNCONF_USE_HSE           0
#define FUNCONF_SYSTEM_CORE_CLOCK 48000000
#define FUNCONF_SYSTICK_USE_HCLK  1 /* SysTick at 48 MHz: bus bit timing */
/* Console output is ch32fun's SWIO debug printf: printf() writes
 * through the DMDATA debug mailbox, the WCH-LinkE carries it over
 * SWIO, and `minichlink -T` prints it on the host. SystemInit()
 * calls SetupDebugPrintf() when FUNCONF_USE_DEBUGPRINTF is on.
 * There is no UART printf and no other console path. */
#define FUNCONF_USE_DEBUGPRINTF   1
#define FUNCONF_USE_UARTPRINTF    0
/* FUNCONF_DEBUGPRINTF_TIMEOUT is the name the vendored ch32fun.h
 * defines (default there: "#define FUNCONF_DEBUGPRINTF_TIMEOUT
 * 0x100000 // Arbitrary time units, this is around 200ms"). It is
 * pinned explicitly here: _write() waits at most one timeout for
 * the host to drain the mailbox, then marks the stream timed out
 * (status bits 0xc0) and every later printf returns immediately.
 * So with no LinkE attached the master stalls at most ~one timeout
 * on its first print and never blocks on printing again. */
#define FUNCONF_DEBUGPRINTF_TIMEOUT 0x100000
#define FUNCONF_DEBUG_HARDFAULT   0 /* fault handler must not wait for a debugger */

#endif
