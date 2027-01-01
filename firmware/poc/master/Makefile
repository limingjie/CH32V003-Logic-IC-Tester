all : flash

TARGET:=main
TARGET_MCU:=CH32V003

# POC layout: the vendored minimized ch32fun lives at the repo root
# of logic-tester/ (copied from CH32V003-Segment-LCD, plan Rev 8).
CH32FUN:=../../../ch32fun

EXTRA_CFLAGS+=-I../common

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

include ../../../ch32fun/ch32fun.mk

flash : cv_flash
clean : cv_clean
