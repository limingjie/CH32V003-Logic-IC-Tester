#!/usr/bin/env python3
"""Generate schematic-v4.svg — Lite-16 (PLAN-V4) review schematic.
Hand-drawn SVG in the v3 visual language: labelled blocks, generous
spacing, orthogonal wires, nothing overlapping. Allocation follows
hardware/pinmap-v4.csv + SCHEMATIC-V4-NOTES.md exactly (all-ADC
revision, fan-out channel order). The tester is STANDALONE (OLED-only);
the PC link header is a dev console only.
Run: python3 schematic_v4.py"""
W, H = 3400, 3200
BLUE = "#2563eb"; GREEN = "#059669"; RED = "#dc2626"; PURPLE = "#7c3aed"
BLACK = "#111111"; GRAY = "#666666"; LIGHT = "#f4f4f5"
F = "DejaVu Sans Mono, monospace"
S = []

def add(s): S.append(s)
def line(x1, y1, x2, y2, color=BLACK, w=2.5, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    add(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{w}"{d}/>')
def wire(pts, color=BLACK, w=2.5):
    p = " ".join(f"{x},{y}" for x, y in pts)
    add(f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="{w}"/>')
def rect(x, y, w, h, fill="white", color=BLACK, sw=2.5, rx=0, dash=None):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{color}" stroke-width="{sw}"{d}/>')
def text(x, y, s, size=19, color=BLACK, anchor="start", bold=False):
    wt = ' font-weight="bold"' if bold else ""
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    add(f'<text x="{x}" y="{y}" font-family="{F}" font-size="{size}" fill="{color}" text-anchor="{anchor}"{wt}>{s}</text>')
def dot(x, y, color=BLACK, r=5):
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')
def zigzag_h(x1, x2, y, color=BLACK, amp=10, peaks=6, w=2.5):
    pts = [(x1, y)]
    seg = (x2 - x1) / (peaks * 2)
    for i in range(1, peaks * 2):
        pts.append((x1 + seg * i, y - amp if i % 2 == 1 else y + amp))
    pts.append((x2, y))
    wire(pts, color, w)
def zigzag_v(x, y1, y2, color=BLACK, amp=9, peaks=6, w=2.5):
    pts = [(x, y1)]
    seg = (y2 - y1) / (peaks * 2)
    for i in range(1, peaks * 2):
        pts.append((x - amp if i % 2 == 1 else x + amp, y1 + seg * i))
    pts.append((x, y2))
    wire(pts, color, w)
def gnd(x, y, color=BLACK):
    line(x, y, x, y + 16, color)
    line(x - 16, y + 16, x + 16, y + 16, color)
    line(x - 10, y + 24, x + 10, y + 24, color)
    line(x - 4, y + 32, x + 4, y + 32, color)
def arrow_up(x, y, color=BLACK, size=12):
    add(f'<polygon points="{x},{y} {x - size/2},{y + size} {x + size/2},{y + size}" fill="{color}"/>')
def arrow_right(x, y, color=BLACK, size=12):
    add(f'<polygon points="{x},{y} {x - size},{y - size/2} {x - size},{y + size/2}" fill="{color}"/>')
def cap_v(x, y_top, label, sub=None, lx=None):
    """Capacitor from a rail point (x, y_top) down to GND; label right."""
    line(x, y_top, x, y_top + 26)
    line(x - 26, y_top + 26, x + 26, y_top + 26, BLACK, 3)
    line(x - 26, y_top + 38, x + 26, y_top + 38, BLACK, 3)
    line(x, y_top + 38, x, y_top + 52)
    gnd(x, y_top + 52)
    text((lx if lx else x + 38), y_top + 38, label, 14.5)
    if sub: text((lx if lx else x + 38), y_top + 62, sub, 12.5, GRAY)
def fet_v(x, cy, kind, color=BLACK):
    """Vertical MOSFET, gate on the left, flow top->bottom (after
    channel_v3.py). 'P': source top, arrow points down toward channel.
    'N': source bottom, arrow points down away from channel.
    Returns (top, bottom, gate) connection points."""
    line(x - 70, cy, x - 20, cy, color)
    line(x - 20, cy - 24, x - 20, cy + 24, color)
    for a, b in [(-24, -9), (-4, 4), (9, 24)]:
        line(x, cy + a, x, cy + b, color)
    line(x, cy - 70, x, cy - 24, color)
    line(x, cy + 24, x, cy + 70, color)
    if kind == "P":
        add(f'<polygon points="{x},{cy - 34} {x - 7},{cy - 48} {x + 7},{cy - 48}" fill="{color}"/>')
    else:
        add(f'<polygon points="{x},{cy + 48} {x - 7},{cy + 34} {x + 7},{cy + 34}" fill="{color}"/>')
    return (x, cy - 70), (x, cy + 70), (x - 70, cy)

add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
rect(0, 0, W, H, fill="white", color="white", sw=0)
text(40, 58, "Digital Logic IC Tester — Lite-16 (PLAN-V4)", 40, BLACK, bold=True)
text(40, 100, "2 × CH32V003F4P6 · 16 resistor channels (330 Ω, every contact ADC-readable) · 9-MOSFET power matrix · DIP-16 ZIF · standalone, OLED-only · Source: hardware/pinmap-v4.csv", 19, GRAY)

# ================================================================ DISPLAY + PROG box (top-left)
rect(40, 130, 1460, 330)
text(60, 168, "DISPLAY + PROGRAMMING", 21, BLACK, bold=True)
rect(70, 195, 660, 118)
text(88, 228, "J4 · OLED — SSD1306 module (I2C)", 16, BLACK, bold=True)
text(88, 258, "GND · +5V · SCL ← U1 PC2 (pin 12) · SDA ← U1 PC1 (pin 11)", 14.5)
text(88, 286, "on-module pull-ups assumed · R20/R21 4.7 kΩ = DNP footprints", 13.5, GRAY)
text(770, 232, "OLED is the only display.", 16, BLACK, bold=True)
text(770, 262, "Standalone unit — the test library", 15)
text(770, 290, "lives in MCU flash. No PC needed.", 15)
rect(70, 340, 660, 92)
text(88, 374, "J2 · PROG-MAIN", 16, BLACK, bold=True)
text(88, 404, "SWIO ← U1 PD1 (pin 18) · GND · +5V · WCH-Link", 14.5)
rect(770, 340, 660, 92)
text(788, 374, "J3 · PROG-SLAVE", 16, BLACK, bold=True)
text(788, 404, "SWIO ← U2 PD1 (pin 18) · GND · +5V · WCH-Link", 14.5)

# ================================================================ POWER box (top-right)
rect(1560, 130, 1800, 330)
text(1580, 168, "POWER", 21, BLACK, bold=True)
rect(1600, 205, 220, 100)
text(1710, 248, "J6", 19, BLACK, "middle", bold=True)
text(1710, 278, "USB 5V IN", 15, BLACK, "middle")
line(1820, 255, 1900, 255)
zigzag_h(1900, 2060, 255)
text(1980, 232, "F1 · PTC 500 mA hold", 14, GRAY, "middle")
text(1980, 292, "1206L050 (example)", 12.5, GRAY, "middle")
line(2060, 255, 2200, 255)
dot(2200, 255, RED)
line(2200, 255, 3300, 255, RED, 4)
text(2214, 240, "DUT_VCC = +5V rail", 16, RED, bold=True)
cap_v(2450, 255, "C1 · 10 µF bulk")
cap_v(2750, 255, "C6 · 100 nF")
text(1580, 372, "Rail feeds: U1 VDD · U2 VDD · every CJ2301 source · OLED (J4) · programming headers J2/J3.", 15)
text(1580, 402, "Each MCU has its own 100 nF at VDD (C4 on U1, C5 on U2 — shown in the MCU boxes).", 15)
text(1580, 432, "No current-limiter IC: F1 is the hard backstop; the pre-power scan is the primary protection.", 15, GRAY)

# ================================================================ MCU / socket band
BAND_Y = 500; BOX_H = 1020
def row(i): return 644 + i * 88

# ---- U1 MAIN box
rect(40, BAND_Y, 780, BOX_H)
rect(40, BAND_Y, 780, 52, fill=LIGHT, color=BLACK)
text(56, BAND_Y + 36, "U1 · MAIN — CH32V003F4P6", 22, BLACK, bold=True)
text(56, 580, "contacts 1–8 · left column B1–B8 · every channel on an ADC pin", 14.5, GRAY)
text(56, 606, "VDD (pin 9) ← +5V · VSS (pin 7) → GND · C4 100 nF decoupling at VDD", 14.5, GRAY)
# I2C stubs up to J4
for sx, lab in [(200, "PC1 · SDA ↑ J4"), (330, "PC2 · SCL ↑ J4")]:
    line(sx, 460, sx, BAND_Y)
    arrow_up(sx, 460)
    text(sx + 12, 492, lab, 13.5, GRAY)
# SWIO stub up to J2
line(560, 460, 560, BAND_Y)
arrow_up(560, 460)
text(572, 492, "PD1 · SWIO ↑ J2", 13.5, GRAY)

# ---- ZIF socket
rect(1500, BAND_Y, 400, BOX_H)
rect(1500, BAND_Y, 400, 52, fill=LIGHT, color=BLACK)
add(f'<path d="M 1645 {BAND_Y} A 55 24 0 0 0 1755 {BAND_Y}" fill="white" stroke="{BLACK}" stroke-width="2.5"/>')
text(1700, BAND_Y + 36, "J1 · DIP-16 ZIF", 21, BLACK, "middle", bold=True)
text(1700, 580, "part pin 1 at B1 (top-left)", 13.5, GRAY, "middle")
text(1700, 604, "B = left column · T = right column", 13.5, GRAY, "middle")

# ---- U2 SLAVE box
rect(2580, BAND_Y, 780, BOX_H)
rect(2580, BAND_Y, 780, 52, fill=LIGHT, color=BLACK)
text(2596, BAND_Y + 36, "U2 · SLAVE — CH32V003F4P6", 22, BLACK, bold=True)
text(2596, 580, "contacts 9–16 · right column T8–T1 · every channel on an ADC pin", 14.5, GRAY)
text(2596, 606, "VDD (pin 9) ← +5V · VSS (pin 7) → GND · C5 100 nF decoupling at VDD", 14.5, GRAY)
# SWIO stub out the right edge
line(3360, 1420, 3386, 1420)
arrow_right(3398, 1420)
text(3348, 1410, "PD1 · SWIO → J3", 13.5, GRAY, "end")

# ---- channel data: (contact, B/T, gpio, tssop pin, adc, resistor)
U1_CH = [(1, "B1", "PD4", 1, "A7", "R1"), (2, "B2", "PD3", 20, "A4", "R2"),
         (3, "B3", "PD5", 2, "A5", "R3"), (4, "B4", "PD2", 19, "A3", "R4"),
         (5, "B5", "PD6", 3, "A6", "R5"), (6, "B6", "PA1", 5, "A1", "R6"),
         (7, "B7", "PA2", 6, "A0", "R7"), (8, "B8", "PC4", 14, "A2", "R8")]
U2_CH = [(16, "T1", "PD4", 1, "A7", "R16"), (15, "T2", "PD3", 20, "A4", "R15"),
         (14, "T3", "PD5", 2, "A5", "R14"), (13, "T4", "PD2", 19, "A3", "R13"),
         (12, "T5", "PD6", 3, "A6", "R12"), (11, "T6", "PA1", 5, "A1", "R11"),
         (10, "T7", "PA2", 6, "A0", "R10"), (9, "T8", "PC4", 14, "A2", "R9")]
VCC_C = {1, 4, 5, 16}; GND_C = {7, 8, 12, 13}
TAGS = {1: [("VCC · Q1", RED)], 4: [("VCC · Q2", RED), ("GND · Q3", BLACK)],
        5: [("VCC · Q4", RED)], 16: [("VCC · Q9", RED)],
        7: [("GND · Q5", BLACK)], 8: [("GND · Q6", BLACK)],
        13: [("GND · Q8", BLACK)], 12: [("GND · Q7", BLACK)]}

for i, (c, bt, gpio, pin, adc, r) in enumerate(U1_CH):
    y = row(i)
    text(800, y + 6, f"C{c} · {gpio} · pin {pin} · ADC {adc}", 16, BLACK, "end")
    line(820, y, 1090, y, BLUE)
    zigzag_h(1090, 1210, y, BLUE)
    text(1150, y - 16, f"{r} · 330 Ω", 13.5, GRAY, "middle")
    line(1210, y, 1500, y, BLUE)
    dc = RED if c in VCC_C else (BLACK if c in GND_C else BLUE)
    dot(1500, y, dc)
    text(1522, y + 7, f"{c}", 19, BLACK, bold=True)
    text(1560, y + 7, bt, 15, GRAY)
    for j, (tg, tc) in enumerate(TAGS.get(c, [])):
        text(1522, y + 32 + j * 22, tg, 13, tc)
for i, (c, bt, gpio, pin, adc, r) in enumerate(U2_CH):
    y = row(i)
    dc = RED if c in VCC_C else (BLACK if c in GND_C else GREEN)
    dot(1900, y, dc)
    text(1878, y + 7, f"{c}", 19, BLACK, "end", bold=True)
    text(1840, y + 7, bt, 15, GRAY, "end")
    for j, (tg, tc) in enumerate(TAGS.get(c, [])):
        text(1878, y + 32 + j * 22, tg, 13, tc, "end")
    line(1900, y, 2190, y, GREEN)
    zigzag_h(2190, 2310, y, GREEN)
    text(2250, y - 16, f"{r} · 330 Ω", 13.5, GRAY, "middle")
    line(2310, y, 2580, y, GREEN)
    text(2600, y + 6, f"C{c} · {gpio} · pin {pin} · ADC {adc}", 16, BLACK)

# ---- support zone inside MCU boxes (divider + NRST fragment + gate list)
def support(bx, rst_ref, cap_ref, gate_lines, extra_lines=()):
    line(bx + 300, 1330, bx + 764, 1330, GRAY, 1.5)
    # NRST fragment: node wire with pull-up resistor to +5V tick, cap to GND
    nx, ny = bx + 130, 1438
    text(bx + 30, 1396, "PD7 · NRST (pin 4)", 14.5, BLACK)
    line(bx + 30, ny, nx, ny)
    dot(nx, ny)
    line(nx, ny - 66, nx, ny)
    zigzag_v(nx, ny - 66, ny - 100)
    line(nx, ny - 100, nx, ny - 108)
    line(nx - 30, ny - 108, nx + 30, ny - 108, BLACK, 3.5)
    text(nx + 40, ny - 102, "+5V", 13.5)
    text(nx + 16, ny - 78, f"{rst_ref} · 10 kΩ", 13, GRAY)
    line(nx, ny, nx, ny + 22)
    line(nx - 24, ny + 22, nx + 24, ny + 22, BLACK, 3)
    line(nx - 24, ny + 30, nx + 24, ny + 30, BLACK, 3)
    line(nx, ny + 30, nx, ny + 37)
    gnd(nx, ny + 37)
    text(nx + 34, ny + 28, f"{cap_ref} · 100 nF", 13, GRAY)
    tx = bx + 300
    text(tx, 1372, "GATE OUTPUTS ↓ to MOSFET matrix", 14.5, BLACK, bold=True)
    lines = list(gate_lines) + list(extra_lines)
    for k, gl in enumerate(lines):
        text(tx, 1400 + k * 26, gl, 14.5)

support(40, "R18", "C2", [
    "PC0 (pin 10) → Q1 · VCC C1",
    "PC5 (pin 15) → Q4 · VCC C5",
    "PD0 (pin 8)  → Q6 · GND C8",
    "PC3 (pin 13) → Q5 · GND C7",
])
support(2580, "R19", "C3", [
    "PC0 (pin 10) → Q9 · VCC C16",
    "PD0 (pin 8)  → Q8 · GND C13",
    "PC5 (pin 15) → Q7 · GND C12",
    "PC2 (pin 12) → PWR4_GND · C4",
    "PC3 (pin 13) → PWR4_VCC · C4",
])

# ================================================================ UART bus strip
rect(40, 1580, 3320, 320)
text(560, 1618, "SOFTWARE UART BUS — multidrop · PC6 = TX · PC7 = RX on both chips (bit-banged; no hardware UART used)", 19, BLACK, bold=True)
text(560, 1650, "Slave TX joins through R17 1 kΩ and tri-states when idle · J5 is a dev console only — not needed for standalone use.", 14.5, GRAY)
line(700, 1720, 2700, 1720, PURPLE, 3)
line(700, 1780, 2700, 1780, PURPLE, 3)
text(706, 1706, "BUS_TX", 14, PURPLE)
text(706, 1818, "BUS_RX", 14, PURPLE)
# U1 taps
line(300, 1520, 300, 1720, PURPLE); dot(300, 1720, PURPLE)
text(314, 1696, "U1 PC6 · TX", 14, PURPLE)
line(440, 1520, 440, 1780, PURPLE); dot(440, 1780, PURPLE)
text(454, 1696, "U1 PC7 · RX", 14, PURPLE)
# J5 debug header
rect(1480, 1812, 440, 80)
text(1700, 1844, "J5 · DEBUG UART", 15, BLACK, "middle", bold=True)
text(1700, 1872, "TX · RX · GND · 5V TTL — dev console, optional", 12.5, BLACK, "middle")
line(1640, 1720, 1640, 1812, PURPLE)
line(1780, 1780, 1780, 1812, PURPLE); dot(1780, 1780, PURPLE)
# U2 taps
line(2980, 1520, 2980, 1580, PURPLE)
zigzag_v(2980, 1580, 1680, PURPLE)
line(2980, 1680, 2980, 1720, PURPLE); dot(2980, 1720, PURPLE)
text(2994, 1696, "U2 PC6 · TX", 14, PURPLE)
text(2994, 1640, "R17 · 1 kΩ", 13, GRAY)
line(3110, 1520, 3110, 1780, PURPLE); dot(3110, 1780, PURPLE)
text(3124, 1696, "U2 PC7 · RX", 14, PURPLE)
# SW1 TEST button (U2 PC1)
line(3260, 1520, 3260, 1690, BLACK)
add(f'<circle cx="3260" cy="1706" r="16" fill="white" stroke="{BLACK}" stroke-width="2.5"/>')
line(3260, 1722, 3260, 1744, BLACK)
gnd(3260, 1744)
text(3260, 1668, "SW1 · TEST button", 14.5, BLACK, "middle", bold=True)
text(3348, 1830, "← U2 PC1 (pin 11), internal pull-up", 13, GRAY, "end")
text(3348, 1856, "short press = TEST · long press = NEXT", 13, GRAY, "end")

# ================================================================ MOSFET matrix band
rect(40, 1960, 3320, 580)
text(60, 1998, "POWER SWITCHING — MOSFET MATRIX (SOT-23: pin 1 = G, 2 = S, 3 = D)", 21, BLACK, bold=True)
text(180, 2040, "VCC SWITCHES — CJ2301 P-channel · gate LOW = on", 16, RED, bold=True)
text(1660, 2040, "GND SWITCHES — CJ2302 N-channel · gate HIGH = on", 16, BLACK, bold=True)
RAIL_Y = 2080; FET_Y = 2200; GND_Y = 2320
line(180, RAIL_Y, 1470, RAIL_Y, RED, 3.5)
text(1482, RAIL_Y + 5, "DUT_VCC", 14.5, RED, bold=True)
line(1380, GND_Y, 3140, GND_Y, BLACK, 3.5)
text(3152, GND_Y + 6, "GND", 15, BLACK, bold=True)

PFETS = [(300, "Q1", "← U1 PC0", "drain → contact C1 (B1)"),
         (630, "Q2", "← PWR4_VCC (U2 PC3)", "drain → contact C4 (B4)"),
         (960, "Q4", "← U1 PC5", "drain → contact C5 (B5)"),
         (1290, "Q9", "← U2 PC0", "drain → contact C16 (T1)")]
for x, ref, gate, drain in PFETS:
    tp, bp, gp = fet_v(x, FET_Y, "P")
    line(x, RAIL_Y, x, tp[1], RED); dot(x, RAIL_Y, RED)
    line(x, bp[1], x, GND_Y, RED); dot(x, GND_Y, RED)
    line(gp[0], FET_Y, x - 120, FET_Y); dot(x - 120, FET_Y)
    zigzag_v(x - 120, RAIL_Y, FET_Y, BLACK)
    dot(x - 120, RAIL_Y, RED)
    text(x - 136, 2148, "100 kΩ", 13, GRAY, "end")
    text(x - 150, FET_Y - 14, gate, 14.5, BLACK, "end")
    text(x, 2358, f"{ref} · CJ2301 (P-ch)", 15, BLACK, "middle", bold=True)
    text(x, 2384, drain, 14, BLACK, "middle")
text(312, 2112, "S", 14, GRAY)
text(312, 2292, "D", 14, GRAY)
text(196, 2192, "G", 14, GRAY)

NFETS = [(1780, "Q3", "← PWR4_GND (U2 PC2)", "contact C4 (B4)", "GND → C4 (B4)", False),
         (2090, "Q5", "← (U1 PC3)", "contact C7 (B7)", "GND → C7 (B7)", False),
         (2400, "Q6", "← U1 PD0", "contact C8 (B8)", "GND → C8 (B8)", False),
         (2710, "Q7", "← U2 PC5", "contact C12 (T5)", "GND → C12 (T5)", False),
         (3020, "Q8", "← U2 PD0", "contact C13 (T4)", "GND → C13 (T4)", False)]
for x, ref, gate, contact, sub, dnp in NFETS:
    col = GRAY if dnp else BLACK
    tp, bp, gp = fet_v(x, FET_Y, "N", col)
    line(x, tp[1], x, RAIL_Y, col); dot(x, RAIL_Y, col)
    text(x, RAIL_Y - 14, contact, 14, col, "middle")
    line(x, bp[1], x, GND_Y, col); dot(x, GND_Y, col)
    line(gp[0], FET_Y, x - 120, FET_Y, col); dot(x - 120, FET_Y, col)
    zigzag_v(x - 120, FET_Y, GND_Y, col)
    text(x - 136, 2256, "100 kΩ", 13, GRAY, "end")
    text(x - 150, FET_Y - 14, gate, 14.5, col, "end")
    cap = f"{ref} · CJ2302 (N-ch)" + (" · DNP — do not populate" if dnp else "")
    text(x, 2358, cap, 15, col, "middle", bold=True)
    text(x, 2384, sub, 14, col, "middle")
text(1792, 2112, "D", 14, GRAY)
text(1792, 2292, "S", 14, GRAY)

text(1700, 2466, "Gate pulls: every CJ2301 gate pulls UP to DUT_VCC, every CJ2302 gate pulls DOWN to GND (100 kΩ each) — the whole matrix is OFF before firmware runs.", 15, GRAY, "middle")
text(1700, 2496, "Contact 4 (Q2 + Q3, both gates on U2): PC3 LOW + PC2 LOW = VCC - PC3 HIGH + PC2 HIGH = GND - PC3 HIGH + PC2 LOW = OFF (the power-up state, set by the gate pulls) - PC3 LOW + PC2 HIGH is FORBIDDEN - the slave executor vetoes it and changes the role only through OFF (break-before-make).", 15, GRAY, "middle")

# ================================================================ census + notes
rect(40, 2600, 1500, 540)
text(60, 2640, "POWER CENSUS — B/T socket positions", 19, BLACK, bold=True)
text(60, 2676, "B1–B8 = left column, top→bottom · T1–T8 = right column, top→bottom (T1 = contact 16)", 13.5, GRAY)
dot(72, 2718, RED)
text(92, 2725, "VCC · CJ2301 P-ch:  B1 → Q1 · B4 → Q2 · B5 → Q4 · T1 → Q9", 15.5)
dot(72, 2764, BLACK)
text(92, 2771, "GND · CJ2302 N-ch:  B4 → Q3 · B7 → Q5 · B8 → Q6 · T5 → Q7 · T4 → Q8", 15.5)
text(60, 2820, "B4 is dual-role: VCC via Q2 (74x73 / 74x77), GND via Q3 (DIP-8 CD40107) — both gates on U2: PWR4_VCC (PC3), PWR4_GND (PC2).", 15.5)
text(60, 2860, "All other contacts (B2, B3, B6, T2, T3, T6, T7, T8) are data-only — no MOSFET.", 15.5)
text(60, 2920, "Why so few? Under pin-1-aligned insertion every standard VCC lands on one of", 15.5, GRAY)
text(60, 2956, "four contacts, every standard GND on one of four — 9 power MOSFETs cover", 15.5, GRAY)
text(60, 2992, "the whole 74HC + 74LS + CD4000 DIP-16-and-smaller census.", 15.5, GRAY)
text(60, 3052, "Parts: 16 × 330 Ω (R1–R16) · 9 × 100 kΩ gate pulls · CJ2301/CJ2302 SOT-23.", 15.5, GRAY)
text(60, 3088, "Socket J1: DIP-16 ZIF, 0.3-inch body, parts inserted pin-1-aligned.", 15.5, GRAY)

rect(1600, 2600, 1760, 540)
text(1620, 2640, "NOTES", 19, BLACK, bold=True)
NOTES = [
    "1. Standalone unit: the test library lives in MCU flash and the OLED is the only display.",
    "2. Every contact is ADC-readable — voltage measurement, current signature from the drop",
    "   across its own 330 Ω, and the pre-power pull-signature scan all run on all 16 contacts.",
    "3. The pre-power scan and firmware interlock run BEFORE any MOSFET closes; the delivered",
    "   rail is then verified on the DUT's own power pin (it sits on an ADC channel).",
    "4. PTC F1 (500 mA) is the hard backstop — there is no current-limiter IC in this design.",
    "5. Internal pull-up/pull-down are OFF while measuring (a pull would shift the reading",
    "   through the 330 Ω); pulls are used only for the scan and open-pin checks.",
    "6. Channel order = F4P6 perimeter fan-out A7, A4, A5, A3, A6, A1, A0, A2 on both MCUs,",
    "   so PCB traces run straight. Firmware must use pinmap-v4.csv, not an A0→B1 assumption.",
    "7. Contact 4's gate pins are both on U2 — PWR4_VCC (U2 PC3) drives Q2, PWR4_GND (U2 PC2) drives Q3.",
    "   Gate pulls make OFF the power-up state; the slave executor vetoes the forbidden state and",
    "   changes role only via OFF. Co-locating the pair (owner's consolidation) removes the cross-MCU",
    "   reset race, so the BAT54 diode proposal is retired as redundant.",
]
for i, n in enumerate(NOTES):
    text(1620, 2680 + i * 33, n, 15.5)

add("</svg>")
open("schematic-v4.svg", "w").write("\n".join(S))
print("schematic-v4.svg written")
