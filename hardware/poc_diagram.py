#!/usr/bin/env python3
"""POC wiring diagram v3: Lite-16 unpowered pin detection only.
2x CH32V003F4P6, 16x 330R channels, bus wire, button, debug UART.
No MOSFETs, no OLED. Emits poc-wiring.svg."""
import html

W, H = 1680, 1380
s = []
s.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
s.append('<rect width="100%" height="100%" fill="#ffffff"/>')
s.append('<style>text{font-family:DejaVu Sans,Arial,sans-serif} .t{font-size:26px;font-weight:bold} '
         '.h{font-size:17px;font-weight:bold} .n{font-size:14.5px} .sm{font-size:13px} '
         '.mono{font-family:DejaVu Sans Mono,monospace;font-size:13.5px}</style>')

def txt(x, y, t, cls="n", anchor="start", fill="#111"):
    s.append(f'<text x="{x}" y="{y}" class="{cls}" text-anchor="{anchor}" fill="{fill}">{html.escape(t)}</text>')

def line(x1, y1, x2, y2, w=1.6, col="#333"):
    s.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="{w}"/>')

def box(x, y, w, h, fill="#f4f6f8", col="#333"):
    s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" stroke="{col}" stroke-width="1.6" rx="6"/>')

def dot(x, y, col="#2471a3"):
    s.append(f'<circle cx="{x}" cy="{y}" r="4.5" fill="{col}"/>')

def resistor(x, y, label):
    pts = [(x, y), (x+8, y), (x+14, y-9), (x+26, y+9), (x+38, y-9), (x+50, y+9), (x+56, y), (x+64, y)]
    p = " ".join(f"{a},{b}" for a, b in pts)
    s.append(f'<polyline points="{p}" fill="none" stroke="#333" stroke-width="1.8"/>')
    txt(x+32, y-14, label, "sm", "middle", "#555")

def gnd(x, y):
    line(x, y, x, y + 16)
    for i, wdt in enumerate((26, 16, 6)):
        line(x - wdt / 2, y + 16 + i * 7, x + wdt / 2, y + 16 + i * 7, 2.2)

txt(40, 48, "POC wiring — unpowered pin detection only (no MOSFETs, no OLED)", "t")
txt(40, 76, "2× CH32V003F4P6 · 16 channels via 330 Ω · bus on PC6 · button on U2 PC1 · master prints over SWIO via the WCH-LinkE", "n", fill="#444")

order = [("PD4", "A7"), ("PD3", "A4"), ("PD5", "A5"), ("PD2", "A3"),
         ("PD6", "A6"), ("PA1", "A1"), ("PA2", "A0"), ("PC4", "A2")]
u1 = [(i + 1, g, a) for i, (g, a) in enumerate(order)]
u2 = [(16 - i, g, a) for i, (g, a) in enumerate(order)]

ROW = 34
BH = 40 + ROW * 8 + 26  # 338
def mcu(x, y, name, chans, sub):
    box(x, y, 250, BH)
    txt(x + 125, y + 26, name, "h", "middle")
    txt(x + 125, y + 46, sub, "sm", "middle", "#555")
    ys = {}
    for i, (c, g, a) in enumerate(chans):
        yy = y + 78 + i * ROW
        ys[c] = yy
        txt(x + 14, yy + 5, f"{g} ({a})", "mono")
        txt(x + 236, yy + 5, f"contact {c}", "mono", "end")
        line(x + 250, yy, x + 262, yy)
    return ys

y1 = mcu(40, 100, "U1 — MAIN", u1, "contacts 1-8 (left column)")
y2 = mcu(40, 600, "U2 — SLAVE", u2, "contacts 9-16 (right column)")
U1_BOT, U2_BOT = 100 + BH, 600 + BH  # 438, 938

zx, zy, zw, zh = 1290, 120, 300, 520
box(zx, zy, zw, zh, "#fdf6e3")
txt(zx + zw / 2, zy + 28, "ZIF-16 SOCKET", "h", "middle")
txt(zx + zw / 2, zy + 50, "chip pin 1 at top", "sm", "middle", "#555")
contact_y = {}
for i in range(8):
    yy = zy + 90 + i * 56
    lc, rc = i + 1, 16 - i
    contact_y[lc] = yy; contact_y[rc] = yy
    s.append(f'<rect x="{zx+18}" y="{yy-13}" width="34" height="26" fill="#fff" stroke="#333"/>')
    s.append(f'<rect x="{zx+zw-52}" y="{yy-13}" width="34" height="26" fill="#fff" stroke="#333"/>')
    txt(zx + 35, yy + 5, str(lc), "n", "middle")
    txt(zx + zw - 35, yy + 5, str(rc), "n", "middle")
    txt(zx + 62, yy + 5, f"pin {lc}", "sm")
    txt(zx + zw - 62, yy + 5, f"pin {rc}", "sm", "end")

for c, g, a in u1:
    yy0, yy1 = y1[c], contact_y[c]
    line(302, yy0, 700, yy0)
    resistor(700, yy0, "330")
    line(764, yy0, 900, yy0)
    line(900, yy0, 900, yy1)
    line(900, yy1, zx + 18, yy1)

rail_x = zx + zw + 40
for c, g, a in u2:
    yy0, yy1 = y2[c], contact_y[c]
    line(302, yy0, 700, yy0)
    resistor(700, yy0, "330")
    line(764, yy0, rail_x, yy0)
    line(rail_x, yy0, rail_x, yy1)
    line(rail_x, yy1, zx + zw - 18, yy1)

# --- Bus ---
BUS_Y = 1200
line(80, U1_BOT, 80, 500)
line(80, 500, 16, 500)
line(16, 500, 16, BUS_Y)
txt(92, 494, "U1 PC6", "mono")
line(16, BUS_Y, 700, BUS_Y, 2.2, "#2471a3")
dot(16, BUS_Y)
txt(360, BUS_Y - 12, "BUS — one wire, half-duplex", "sm", "middle", "#2471a3")
line(80, U2_BOT, 80, 1030)
txt(92, 990, "U2 PC6", "mono")
line(80, 1030, 300, 1030)
resistor(300, 1030, "1k in U2's leg")
line(364, 1030, 700, 1030)
line(700, 1030, 700, BUS_Y)
dot(700, BUS_Y)

# --- Button on U2 PC1 ---
line(200, U2_BOT, 200, 960)
line(200, 960, 880, 960)
line(880, 960, 880, 990)
s.append('<line x1="864" y1="990" x2="896" y2="990" stroke="#333" stroke-width="2.4"/>')
gnd(880, 1002)
txt(880, 1072, "BUTTON to GND — U2 PC1", "n", "middle")
txt(880, 1092, "(internal pull-up; press = run scan)", "sm", "middle", "#555")

# --- J5 / WCH-LinkE box ---
jx, jy = 1080, 945
box(jx, jy, 520, 230, "#eef5ee")
txt(jx + 260, jy + 28, "WCH-LinkE", "h", "middle")
rows = [
    ("LinkE SWIO", "-> MASTER PD1 (flash master + print stream)"),
    ("LinkE 5V/GND", "-> board 5 V rail and GND (powers the POC)"),
]
for i, (a, b) in enumerate(rows):
    yy = jy + 62 + i * 32
    txt(jx + 18, yy, a, "mono")
    txt(jx + 178, yy, b, "sm")
txt(jx + 18, jy + 62 + 2 * 32 + 10, "Report = master's SWIO printf (ch32fun debug print), read with", "sm")
txt(jx + 18, jy + 62 + 2 * 32 + 30, "minichlink -T. The slave never prints; it only answers the master", "sm")
txt(jx + 18, jy + 62 + 2 * 32 + 50, "on the PC6 bus, and the master relays its status.", "sm")
txt(jx + 18, jy + 62 + 2 * 32 + 78, "Flashing the slave: move SWIO to the slave's PD1, flash, then", "sm")
txt(jx + 18, jy + 62 + 2 * 32 + 98, "move it back to the master. Slave PD1 is unconnected at runtime.", "sm")

txt(40, 1265, "Power: both chips VDD (pin 9) -> 5 V, VSS (pin 7) -> GND, 100 nF across each. PD7/NRST: leave unconnected.", "n")
txt(40, 1310, "Not fitted in this POC: the 9 power MOSFETs + gate resistors, the OLED (U1 PC1/PC2 unconnected), and all gate outputs", "sm", fill="#555")
txt(40, 1332, "(U1 PC0/PC3/PC5/PD0, U2 PC0/PC2/PC3/PC5/PD0) stay unconnected. The PTC may sit in the 5 V feed if you want it.", "sm", fill="#555")
txt(40, 1354, "POC detects, unpowered only: GND pin, VCC pin, NC pins, diode fingerprint. Input/output needs the powered stage — later.", "sm", fill="#555")

s.append('</svg>')
open("/home/hatch/workspace/logic-tester/hardware/poc-wiring.svg", "w").write("\n".join(s))
print("written")
