all : flash

TARGET:=main
TARGET_MCU:=CH32V003

# POC layout: the vendored minimized ch32fun lives at the repo root
# of logic-tester/ (copied from CH32V003-Segment-LCD, plan Rev 8).
CH32FUN:=../../../ch32fun

EXTRA_CFLAGS+=-I../common

include ../../../ch32fun/ch32fun.mk

flash : cv_flash
clean : cv_clean
