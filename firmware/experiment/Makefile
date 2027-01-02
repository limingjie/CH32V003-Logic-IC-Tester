all : flash

TARGET:=main
TARGET_MCU:=CH32V003

# Experiment firmware (frozen bench instrument — see the banner
# in main.c). Layout as for the master build: the vendored
# minimized ch32fun lives at the repo root of logic-tester/.
CH32FUN:=../../ch32fun

EXTRA_CFLAGS+=-I../common

# Console-style build, always: printf live over SWIO, no OLED.
# There is no product variant of this firmware and no DEBUG
# switch to flip — the experiment only ever runs on the bench
# console, so the define is baked in here.
EXTRA_CFLAGS+=-DDEBUG=1

include ../../ch32fun/ch32fun.mk

flash : cv_flash
clean : cv_clean
