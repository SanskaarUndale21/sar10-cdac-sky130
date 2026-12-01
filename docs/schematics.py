#!/usr/bin/env python3
"""Draw the circuit schematics of the SAR ADC.

    python3 docs/schematics.py        -> docs/images/schematic/*.png

Every device, size and net name is taken from the netlists that LVS checks
against the layout (spice/comparator.spice, spice/cdac.spice from
spice/gen_cdac.py, rtl/sar_logic.v), so the drawings match the GDS.
Only matplotlib is needed.
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, PathPatch, Polygon
from matplotlib.path import Path

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images", "schematic")
os.makedirs(OUT, exist_ok=True)

NAVY, RED, GREEN, ORANGE, GREY, BLUE = "#1f3b73", "#b3261e", "#2a7a3a", "#d06a00", "#666666", "#2f6fb0"
LW = 1.6


# ------------------------------------------------------------------ primitives
def new(w, h, xlim, ylim):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.set_aspect("equal")
    ax.axis("off")
    return fig, ax


def wire(ax, *pts, color="k", lw=LW):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=2)


def dot(ax, x, y, color="k"):
    ax.add_patch(Circle((x, y), 0.07, color=color, zorder=4))


def txt(ax, x, y, s, color=NAVY, size=10, ha="center", va="center", **kw):
    ax.text(x, y, s, color=color, fontsize=size, ha=ha, va=va, zorder=5, **kw)


def mos(ax, x, y, kind="n", gate="left", name="", size="", gl="", gcol=GREEN):
    """Vertical MOSFET. Channel terminals at (x, y+1) top and (x, y-1) bottom
    (NMOS: drain top; PMOS: source top). Gate terminal returned."""
    s = -1 if gate == "left" else 1
    xc, xg = x + 0.35 * s, x + 0.5 * s
    wire(ax, (x, y + 1), (x, y + 0.5), (xc, y + 0.5))
    wire(ax, (x, y - 1), (x, y - 0.5), (xc, y - 0.5))
    wire(ax, (xc, y - 0.6), (xc, y + 0.6), lw=2.2)
    wire(ax, (xg, y - 0.45), (xg, y + 0.45), lw=2.2)
    end = x + 1.0 * s
    if kind == "p":
        ax.add_patch(Circle((xg + 0.1 * s, y), 0.1, fill=False, lw=LW, zorder=3))
        wire(ax, (xg + 0.2 * s, y), (end, y))
    else:
        wire(ax, (xg, y), (end, y))
    # arrow on the source side
    ys = y - 0.5 if kind == "n" else y + 0.5
    dx = -0.15 * s if kind == "n" else 0.15 * s
    ax.annotate("", xy=(xc + (0.02 * -s if kind == "n" else 0.3 * -s), ys),
                xytext=(xc + 0.3 * -s if kind == "n" else xc, ys),
                arrowprops=dict(arrowstyle="-|>", color="k", lw=1, mutation_scale=9))
    tx = x - 0.12 * s
    ha = "right" if s > 0 else "left"
    if name:
        txt(ax, tx, y + 0.25, name, "k", 9.5, ha=ha, fontweight="bold")
    if size:
        txt(ax, tx, y - 0.2, size, GREY, 8, ha=ha)
    if gl:
        txt(ax, end + 0.1 * s, y, gl, gcol, 9.5, ha="left" if s > 0 else "right")
    return (end, y)


def ground(ax, x, y):
    wire(ax, (x, y), (x, y - 0.25))
    for i, w in enumerate((0.35, 0.22, 0.09)):
        wire(ax, (x - w, y - 0.25 - 0.12 * i), (x + w, y - 0.25 - 0.12 * i))


def cap(ax, x, y1, y2, label="", side="right", color="k"):
    """Vertical capacitor between y1 (top) and y2 (bottom)."""
    ym = (y1 + y2) / 2
    wire(ax, (x, y1), (x, ym + 0.12), color=color)
    wire(ax, (x, ym - 0.12), (x, y2), color=color)
    wire(ax, (x - 0.4, ym + 0.12), (x + 0.4, ym + 0.12), lw=2.6, color=color)
    wire(ax, (x - 0.4, ym - 0.12), (x + 0.4, ym - 0.12), lw=2.6, color=color)
    if label:
        txt(ax, x + (0.5 if side == "right" else -0.5), ym, label, color, 9.5,
            ha="left" if side == "right" else "right")


def inverter(ax, x, y, name=""):
    """Input at (x, y), returns output point."""
    ax.add_patch(Polygon([(x, y + 0.45), (x, y - 0.45), (x + 0.8, y)], fill=False, lw=LW, zorder=3))
    ax.add_patch(Circle((x + 0.9, y), 0.1, fill=False, lw=LW, zorder=3))
    if name:
        txt(ax, x + 0.35, y + 0.65, name, "k", 9)
    return (x + 1.0, y)


def nor(ax, x, y, name=""):
    """Back of the gate at x, centre y; inputs at y±0.3; returns (in1, in2, out)."""
    h, L = 0.6, 1.3
    verts = [(x, y + h), (x + 0.55 * L, y + h), (x + 0.9 * L, y + 0.4 * h), (x + L, y),
             (x + 0.9 * L, y - 0.4 * h), (x + 0.55 * L, y - h), (x, y - h),
             (x + 0.25, y - 0.3), (x + 0.25, y + 0.3), (x, y + h)]
    codes = [Path.MOVETO, Path.LINETO, Path.CURVE3, Path.CURVE3, Path.CURVE3, Path.CURVE3,
             Path.LINETO, Path.CURVE4, Path.CURVE4, Path.CURVE4]
    ax.add_patch(PathPatch(Path(verts, codes), fill=False, lw=LW, zorder=3))
    ax.add_patch(Circle((x + L + 0.1, y), 0.1, fill=False, lw=LW, zorder=3))
    if name:
        txt(ax, x + 0.55, y, name, "k", 8.5)
    return (x + 0.1, y + 0.3), (x + 0.1, y - 0.3), (x + L + 0.2, y)


def switch(ax, x, y1, y2, label="", color=GREEN):
    """Ideal switch (vertical) between y1 (top) and y2 (bottom)."""
    ym = (y1 + y2) / 2
    wire(ax, (x, y1), (x, ym + 0.3))
    wire(ax, (x, ym - 0.3), (x, y2))
    wire(ax, (x, ym - 0.3), (x + 0.35, ym + 0.3))
    dot(ax, x, ym + 0.3)
    dot(ax, x, ym - 0.3)
    if label:
        txt(ax, x + 0.45, ym, label, color, 9, ha="left")


def save(fig, name):
    path = os.path.join(OUT, name)
    fig.savefig(path, dpi=160, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print("wrote", os.path.relpath(path))


# ------------------------------------------------------------------ comparator
def comparator():
    fig, ax = new(16, 8.6, (-4.2, 27.5), (-1.6, 13.2))
    VDD = 10.5
    wire(ax, (-2.6, VDD), (14.6, VDD), color=RED, lw=2.2)
    txt(ax, 6, VDD + 0.35, "VDD", RED, 11, fontweight="bold")

    XL, XR = 4, 8
    # cross-coupled PMOS (source on VDD, drain on outn_l / outp_l)
    gM5 = mos(ax, XL, 8.5, "p", "right", "M5", "2/0.15")
    gM6 = mos(ax, XR, 8.5, "p", "left", "M6", "2/0.15")
    wire(ax, (XL, 9.5), (XL, VDD)); wire(ax, (XR, 9.5), (XR, VDD))
    # cross-coupled NMOS
    gM3 = mos(ax, XL, 5.5, "n", "right", "M3", "2/0.15")
    gM4 = mos(ax, XR, 5.5, "n", "left", "M4", "2/0.15")
    wire(ax, (XL, 7.5), (XL, 6.5)); wire(ax, (XR, 7.5), (XR, 6.5))
    # gate bars
    wire(ax, gM5, gM3)      # x = 5   net outp_l
    wire(ax, gM6, gM4)      # x = 7   net outn_l
    # cross connections (crossings without a dot are not connected)
    wire(ax, (5, 6.8), (XR, 6.8), color=BLUE); dot(ax, 5, 6.8); dot(ax, XR, 6.8)
    wire(ax, (7, 7.2), (XL, 7.2), color=BLUE); dot(ax, 7, 7.2); dot(ax, XL, 7.2)
    txt(ax, XL - 0.15, 7.0, "outn_l", NAVY, 10, ha="right", fontweight="bold")
    txt(ax, XR + 0.15, 7.0, "outp_l", NAVY, 10, ha="left", fontweight="bold")

    # reset PMOS on the latch outputs
    mos(ax, 1.2, 8.5, "p", "left", "M7", "2/0.15", "clk")
    mos(ax, 10.8, 8.5, "p", "right", "M8", "2/0.15", "clk")
    for xr in (1.2, 10.8):
        wire(ax, (xr, 9.5), (xr, VDD))
    wire(ax, (1.2, 7.5), (1.2, 7.2), (XL, 7.2)); dot(ax, XL, 7.2)
    wire(ax, (10.8, 7.5), (10.8, 6.8), (XR, 6.8))

    # input pair: drain dp / dn = sources of M3 / M4
    mos(ax, XL, 3.0, "n", "left", "M1", "2 × 4/0.3", "inp = VCM", ORANGE)
    mos(ax, XR, 3.0, "n", "right", "M2", "2 × 4/0.3", "inn = x", ORANGE)
    wire(ax, (XL, 4.5), (XL, 4.0)); wire(ax, (XR, 4.5), (XR, 4.0))
    # reset PMOS on dp / dn
    mos(ax, -2, 8.5, "p", "left", "M9", "2/0.15", "clk")
    mos(ax, 14, 8.5, "p", "right", "M10", "2/0.15", "clk")
    wire(ax, (-2, 9.5), (-2, VDD)); wire(ax, (14, 9.5), (14, VDD))
    wire(ax, (-2, 7.5), (-2, 4.25), (XL, 4.25)); dot(ax, XL, 4.25)
    wire(ax, (14, 7.5), (14, 4.25), (XR, 4.25)); dot(ax, XR, 4.25)
    txt(ax, XL + 0.15, 4.05, "dp", NAVY, 10, ha="left", va="top", fontweight="bold")
    txt(ax, XR - 0.15, 4.05, "dn", NAVY, 10, ha="right", va="top", fontweight="bold")

    # tail
    wire(ax, (XL, 2.0), (XL, 1.5), (XR, 1.5), (XR, 2.0))
    dot(ax, 6, 1.5)
    txt(ax, 6.1, 1.75, "tail", NAVY, 9, ha="left")
    wire(ax, (6, 1.5), (6, 1.0))
    mos(ax, 6, 0.0, "n", "left", "M0a ‖ M0b", "2/0.6 each (weak tail)", "clk")
    ground(ax, 6, -1.0)

    # ---- buffers + NOR SR latch
    X0 = 18.0
    yS, yR = 8.0, 3.0
    txt(ax, X0 - 0.1, yS, "outn_l", NAVY, 10, ha="right", fontweight="bold")
    txt(ax, X0 - 0.1, yR, "outp_l", NAVY, 10, ha="right", fontweight="bold")
    oS = inverter(ax, X0, yS, "IS")
    oR = inverter(ax, X0, yR, "IR")
    txt(ax, oS[0] + 0.3, oS[1] + 0.25, "s", NAVY, 10, fontweight="bold")
    txt(ax, oR[0] + 0.3, oR[1] - 0.25, "r", NAVY, 10, fontweight="bold")
    # NR2 (top): inputs s, q -> qb ; NR1 (bottom): inputs r, qb -> q
    a2, b2, o2 = nor(ax, 21.3, 7.0, "NR2")
    a1, b1, o1 = nor(ax, 21.3, 4.0, "NR1")
    wire(ax, oS, (20.4, oS[1]), (20.4, a2[1]), a2)
    wire(ax, oR, (20.4, oR[1]), (20.4, b1[1]), b1)
    # outputs
    wire(ax, o2, (25.4, o2[1])); wire(ax, o1, (25.4, o1[1]))
    txt(ax, 25.5, o2[1], "qb", RED, 11, ha="left", fontweight="bold")
    txt(ax, 25.5, o1[1], "q", RED, 11, ha="left", fontweight="bold")
    # cross feedback
    wire(ax, (23.6, o1[1]), (23.6, 5.2), (20.9, 5.8), (20.9, b2[1]), b2); dot(ax, 23.6, o1[1])
    wire(ax, (24.1, o2[1]), (24.1, 5.8), (20.7, 5.2), (20.7, a1[1]), a1); dot(ax, 24.1, o2[1])
    txt(ax, 22.8, 1.8, "q = 1  ⇔  inp > inn  ⇔  x < VCM  ⇒  keep the bit",
        RED, 9.5)
    txt(ax, 22.8, 1.2, "gates: inverters N 2/0.15, P 2/0.15;  NOR N 2/0.15, P 4/0.15",
        GREY, 8.5)

    # phase notes
    txt(ax, 6, 12.6, "StrongARM latch comparator", NAVY, 14, fontweight="bold")
    txt(ax, 6, 11.85, "clk = 0: reset (dp, dn, outp_l, outn_l → VDD)     clk = 1: evaluate",
        GREY, 9.5)
    txt(ax, 22.8, 9.7, "Buffers + NOR SR latch", NAVY, 12, fontweight="bold")
    txt(ax, 22.8, 9.1, "hold the decision during reset;\nequal loads on both latch outputs",
        GREY, 8.5)
    save(fig, "comparator_schematic.png")


# ------------------------------------------------------------------ CDAC branch
def cdac_branch():
    fig, ax = new(14, 8.5, (-1.5, 23), (-0.8, 13.4))
    YX = 11.0
    wire(ax, (-0.5, YX), (21.5, YX), color=NAVY, lw=3)
    txt(ax, -0.7, YX, "x", NAVY, 14, ha="right", fontweight="bold")
    txt(ax, 21.6, YX + 0.45, "→ comparator inn", NAVY, 10, ha="left")

    # ---- bit branch i (n units)
    XC = 5.0
    dot(ax, XC, YX)
    cap(ax, XC, YX, 8.6, "C_i = n · Cu\n(n = 2^i, Cu = 20 fF MIM 3×3 µm)")
    YB = 7.6
    wire(ax, (XC, 8.6), (XC, YB))
    wire(ax, (0.6, YB), (10.0, YB), lw=2.2)
    dot(ax, XC, YB)
    txt(ax, 10.1, YB, "bot_i", NAVY, 10, ha="left", fontweight="bold")

    # Vin transmission gate: NMOS (sn) + PMOS (sp) in parallel
    mos(ax, 0.6, 5.6, "n", "left", "", "", "sn")
    mos(ax, 2.6, 5.6, "p", "right", "", "", "sp")
    wire(ax, (0.6, 6.6), (0.6, YB)); wire(ax, (2.6, 6.6), (2.6, YB))
    wire(ax, (0.6, 4.6), (0.6, 4.1), (2.6, 4.1), (2.6, 4.6))
    dot(ax, 0.6, YB); dot(ax, 2.6, YB); dot(ax, 1.6, 4.1)
    wire(ax, (1.6, 4.1), (1.6, 3.4))
    txt(ax, 1.6, 3.15, "Vin", GREEN, 11, va="top", fontweight="bold")
    txt(ax, 1.6, 2.4, "TG: nf × (N 2/0.15, P 4/0.15)", GREY, 8.5, va="top")
    txt(ax, 1.6, 7.95, "sample", GREEN, 9)

    # VREF PMOS
    mos(ax, 5.6, 5.6, "p", "right", "", "", "rp_n[i]", RED)
    wire(ax, (5.6, 6.6), (5.6, YB)); dot(ax, 5.6, YB)
    wire(ax, (5.6, 4.6), (5.6, 3.4))
    txt(ax, 5.6, 3.15, "VREF = 1.8 V", RED, 11, va="top", fontweight="bold")
    txt(ax, 5.6, 2.4, "nf × 4/0.15", GREY, 8.5, va="top")
    txt(ax, 5.6, 7.95, "bit = 1", RED, 9)

    # GND NMOS
    mos(ax, 8.6, 5.6, "n", "right", "", "", "gn[i]", NAVY)
    wire(ax, (8.6, 6.6), (8.6, YB)); dot(ax, 8.6, YB)
    ground(ax, 8.6, 4.6)
    txt(ax, 8.6, 3.15, "GND", NAVY, 11, va="top", fontweight="bold")
    txt(ax, 8.6, 2.4, "nf × 2/0.15", GREY, 8.5, va="top")
    txt(ax, 8.6, 7.95, "bit = 0", NAVY, 9)

    txt(ax, 5.0, 1.4, "nf = max(1, n / 32) fingers  →  same R_on·C for every bit",
        GREY, 9)
    txt(ax, 5.0, 0.7, "rp_n[i] = ~(conv & code[i])      gn[i] = conv & ~code[i]",
        GREY, 9, family="monospace")

    # ---- other branches (abstract)
    for k, (xx, lab) in enumerate(((12.2, "512 Cu\n(b9)"), (14.2, "…"), (16.0, "1 Cu\n(b0)"),
                                   (17.8, "1 Cu\n(dummy)"), (19.6, "64 Cu\n(edge, to vss)"))):
        if lab == "…":
            txt(ax, xx, 9.6, "· · ·", GREY, 16)
            continue
        dot(ax, xx, YX)
        cap(ax, xx, YX, 8.6)
        txt(ax, xx, 8.15, lab, NAVY, 8.5, va="top")
    txt(ax, 15.6, 6.4, "every bit has the same 3-switch branch\n(dummy: Vin + GND only;"
        "\nedge ring: both plates on vss)", GREY, 9)

    # ---- top-plate sampling switch to VCM
    XT = 21.0
    dot(ax, XT, YX)
    wire(ax, (XT, YX), (XT, YX + 0.4))
    txt(ax, 20.4, 12.6, "top-plate switch (bottom-plate sampling):\nTG  N 8 × 2/0.15, P 8 × 4/0.15, gates tn / tp",
        NAVY, 9.5, ha="right")
    switch(ax, XT, YX + 1.9, YX + 0.4, "tn / tp", GREEN)
    txt(ax, XT, YX + 2.15, "VCM", ORANGE, 11, va="bottom", fontweight="bold")

    txt(ax, 4.8, 12.3, "One CDAC bit (spice/cdac.spice)", NAVY, 14, fontweight="bold")
    save(fig, "cdac_branch_schematic.png")


# ------------------------------------------------------------------ top level
def top_block():
    fig, ax = new(15, 7.5, (0, 30), (0, 15))

    def box(x, y, w, h, title, sub, col):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.15,rounding_size=0.4",
                                    fc=col + "18", ec=col, lw=2, zorder=1))
        txt(ax, x + w / 2, y + h - 0.7, title, col, 13, fontweight="bold")
        txt(ax, x + w / 2, y + h / 2 - 0.5, sub, "k", 9)

    box(3, 4, 9, 6, "CDAC", "1024 × 20 fF MIM, 32 × 32\ncommon-centroid array\n"
        "+ bottom-plate switches\n+ top-plate TG to VCM\n171 × 207 µm, custom", NAVY)
    box(15, 8.5, 6, 4, "Comparator", "StrongARM + NOR SR latch\n110 × 33 µm, custom", RED)
    box(15, 1.5, 9, 4.5, "SAR controller", "rtl/sar_logic.v → OpenLane\n185 std cells, 50 MHz\n"
        "130 × 70 µm", GREEN)

    # analog inputs
    for y, s, c in ((8.6, "Vin", GREEN), (7.2, "VREF = 1.8 V", RED), (5.8, "VCM = 0.9 V", ORANGE)):
        ax.annotate("", xy=(3, y), xytext=(0.3, y),
                    arrowprops=dict(arrowstyle="-|>", color=c, lw=1.8))
        txt(ax, 0.3, y + 0.35, s, c, 10, ha="left")
    # x -> comparator
    ax.annotate("", xy=(15, 10.0), xytext=(12.15, 10.0),
                arrowprops=dict(arrowstyle="-|>", color=NAVY, lw=2.2))
    txt(ax, 13.5, 10.35, "x (inn)", NAVY, 10)
    ax.annotate("", xy=(15, 11.4), xytext=(13.3, 11.4),
                arrowprops=dict(arrowstyle="-|>", color=ORANGE, lw=1.6))
    txt(ax, 13.2, 11.4, "VCM (inp)", ORANGE, 9.5, ha="right")
    # comparator -> SAR (q)
    wire(ax, (21.15, 10.5), (22.5, 10.5), (22.5, 6.6), color=RED, lw=2)
    ax.annotate("", xy=(22.5, 6.15), xytext=(22.5, 6.7),
                arrowprops=dict(arrowstyle="-|>", color=RED, lw=2))
    txt(ax, 22.7, 8.5, "q → cmp_keep", RED, 10, ha="left")
    # SAR -> comparator clock
    wire(ax, (17.0, 6.15), (17.0, 8.35), color=GREEN, lw=1.6)
    ax.annotate("", xy=(17.0, 8.35), xytext=(17.0, 7.6),
                arrowprops=dict(arrowstyle="-|>", color=GREEN, lw=1.6))
    txt(ax, 17.2, 7.25, "comp_clk", GREEN, 9.5, ha="left")
    # SAR -> CDAC switch controls
    wire(ax, (14.85, 3.5), (7.5, 3.5), color=GREEN, lw=2.6)
    ax.annotate("", xy=(7.5, 3.85), xytext=(7.5, 3.4),
                arrowprops=dict(arrowstyle="-|>", color=GREEN, lw=2.6))
    txt(ax, 11.0, 2.9, "rp_n[9:0], gn[9:0], gn_dum, sn, sp, tn, tp", GREEN, 9.5)
    # digital I/O
    for y, s in ((4.8, "clk"), (3.9, "start"), (3.0, "rst_n")):
        pass
    for y, s in ((5.0, "dout[9:0]"), (3.5, "eoc")):
        ax.annotate("", xy=(27.5, y), xytext=(24.15, y),
                    arrowprops=dict(arrowstyle="-|>", color="k", lw=1.6))
        txt(ax, 27.6, y, s, "k", 10, ha="left")
    ax.annotate("", xy=(19.5, 1.35), xytext=(19.5, 0.2),
                arrowprops=dict(arrowstyle="-|>", color="k", lw=1.6))
    txt(ax, 19.7, 0.5, "clk, rst_n, start", "k", 10, ha="left")

    txt(ax, 15, 14.2, "sar_adc — top level (197.8 × 308 µm, sky130A)", NAVY, 15, fontweight="bold")
    save(fig, "top_block_diagram.png")


if __name__ == "__main__":
    comparator()
    cdac_branch()
    top_block()
