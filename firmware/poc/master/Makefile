all : flash

TARGET:=main
TARGET_MCU:=CH32V003

# POC layout: the vendored minimized ch32fun lives at the repo root
# of logic-tester/ (copied from CH32V003-Segment-LCD, plan Rev 8).
CH32FUN:=../../../ch32fun

EXTRA_CFLAGS+=-I../common

# One Makefile, two variants of the same main.c (owner's call: the
# OLED build is merged into the main build — there is no separate
# OLED source file, and the variant is selected by a Makefile
# definition, not by a shim):
#   make          OLED product build (OLED_BUILD on: console
#                 printf compiled out, SSD1306/1315 screens)
#                 -> main_oled.bin
#   make DEBUG=1  SWIO console build (printf live, no OLED code)
#                 -> main.bin
# Switching is safe without a clean: ch32fun.mk's generated
# linker script is a phony prerequisite of the .elf, so every
# make recompiles and relinks with the flags above.
ifeq ($(DEBUG),1)
VARIANT:=main
VARIANT_FILES:=main.bin
else
VARIANT:=main_oled
VARIANT_FILES:=main_oled.bin main_oled.hex
EXTRA_CFLAGS+=-DOLED_BUILD=1
endif

include ../../../ch32fun/ch32fun.mk

all : $(VARIANT_FILES)
build : $(VARIANT_FILES)

# ch32fun names every artifact after the source file (main.*);
# the OLED build's outputs are also copied to the variant's own
# name so the two builds can sit side by side. cv_flash flashes
# main.bin, which always holds the selected variant (see above).
ifneq ($(DEBUG),1)
main_oled.bin : main.bin
	cp main.bin $@
main_oled.hex : main.bin
	cp main.hex $@
endif

flash : cv_flash
clean : cv_clean clean_variant
.PHONY : clean_variant
clean_variant :
	rm -f main_oled.bin main_oled.hex
