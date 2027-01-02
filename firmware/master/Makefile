all : flash

TARGET:=main
TARGET_MCU:=CH32V003

# Layout: the vendored minimized ch32fun lives at the repo root
# of logic-tester/ (copied from CH32V003-Segment-LCD, plan Rev 8).
CH32FUN:=../../ch32fun

EXTRA_CFLAGS+=-I../common

# Flash fit (Claude's recipe, 2027-01-01): millicode prologues
# and the points-to-analysis IPA pass. Master only - the slave
# Makefile is untouched. NOTE: these change code generation
# throughout the master; the bus timing and the OLED path need
# a re-bench before this build is trusted on hardware.
EXTRA_CFLAGS+=-msave-restore -fipa-pta

# One binary (main), one definition selecting the build:
#   make          OLED product build — OLED code in, console
#                 printf discarded (the product has no console)
#   make DEBUG=1  SWIO console build — printf live, OLED code
#                 compiled out. DEBUG is the only difference,
#                 and in main.c/oled.h it gates both the debug
#                 output and the OLED code.
ifeq ($(DEBUG),1)
EXTRA_CFLAGS+=-DDEBUG=1
endif

include ../../ch32fun/ch32fun.mk

flash : cv_flash
clean : cv_clean
