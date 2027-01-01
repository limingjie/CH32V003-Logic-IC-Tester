/*
 * main_oled.c — OLED build variant of the POC master (Phase 3).
 *
 * Same firmware as main.c, compiled with OLED_BUILD: the SWIO
 * console printf is replaced by the OLED log + screens in
 * oled.h (SSD1306/SSD1315 on I2C PC1/PC2, per FIRMWARE-PLAN
 * Rev 8 §4). Build with:  make -f Makefile.oled
 * The default bench build (Makefile, main.c) is untouched.
 */
#define OLED_BUILD 1
#include "main.c"
