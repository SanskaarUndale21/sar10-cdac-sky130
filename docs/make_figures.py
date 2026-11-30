#!/usr/bin/env python3
"""Generate the documentation figures in docs/images/.

  cdac_architecture.png   schematic of the 10-bit CDAC + comparator + SAR loop
  sar_binary_search.png   DAC level vs Vin per bit cycle (from SPICE waveform)
  sar_timing.png          annotated transistor-level waveforms
  + copies of the model / SPICE result plots
"""
import os
import shutil

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Polygon

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
IMG = os.path.join(HERE, "images")
os.makedirs(IMG, exist_ok=True)

NAVY, ORANGE, GREY, GREEN, RED = "#1f3b73", "#e07b00", "#555555", "#2a8a3a", "#c0392b"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})


# --------------------------------------------------------------------------
def architecture():
    fig, ax = plt.subplots(figsize=(13, 6.2))
    ax.set_xlim(0, 13)
    ax.set_ylim(0.5, 7.2)
    ax.axis("off")

    labels = ["512Cu", "256Cu", "128Cu", "64Cu", "···", "2Cu", "1Cu", "1Cu\n(dummy)"]
    bits = ["b9", "b8", "b7", "b6", "", "b1", "b0", "dum"]
    xs = np.linspace(1.0, 8.4, len(labels))
    ytop, ycap = 4.6, 4.0

    # top plate bus
    ax.plot([0.6, 9.6], [ytop, ytop], color=NAVY, lw=2.5)
    ax.text(0.35, ytop + 0.15, "x", color=NAVY, fontsize=13, fontweight="bold")

    for x, lab, b in zip(xs, labels, bits):
        if lab == "···":
            ax.text(x, ycap - 0.4, "···", ha="center", fontsize=18, color=GREY)
            continue
        # capacitor
        ax.plot([x, x], [ytop, ycap + 0.12], color="k", lw=1.5)
        ax.plot([x - 0.28, x + 0.28], [ycap + 0.12] * 2, color="k", lw=2.5)
        ax.plot([x - 0.28, x + 0.28], [ycap - 0.08] * 2, color="k", lw=2.5)
        ax.plot([x, x], [ycap - 0.08, ycap - 0.8], color="k", lw=1.5)
        ax.text(x + 0.33, ycap - 0.05, lab, fontsize=8.5, va="center", color=NAVY)
        # 3-way bottom-plate switch
        yb = ycap - 0.8
        ax.plot(x, yb, "o", color="k", ms=4)
        for dx, lbl, col in ((-0.32, "Vin", GREEN), (0.0, "VREF", RED), (0.32, "GND", GREY)):
            if b == "dum" and lbl == "VREF":
                continue
            ax.plot([x + dx, x + dx], [yb - 0.55, yb - 0.85], color=col, lw=1.3)
            ax.plot(x + dx, yb - 0.55, "o", mfc="white", mec=col, ms=4)
            ax.text(x + dx, yb - 0.92, lbl, fontsize=6.5, ha="center", color=col, rotation=90, va="top")
        ax.plot([x, x - 0.3], [yb, yb - 0.5], color="k", lw=1.3)  # blade
        if b:
            ax.text(x - 0.55, yb + 0.25, b, ha="center", fontsize=8, color=GREY, style="italic")

    # top-plate switch to VCM
    ax.plot([0.9, 0.9], [ytop, ytop + 0.4], color="k", lw=1.3)
    ax.plot([0.9, 1.15], [ytop + 0.4, ytop + 0.75], color="k", lw=1.3)
    ax.plot([0.9, 0.9], [ytop + 0.8, ytop + 1.1], color="k", lw=1.3)
    ax.text(0.9, ytop + 1.2, "VCM = 0.9 V", ha="center", fontsize=9)
    ax.text(1.25, ytop + 0.5, "φs,e  (opens first)", fontsize=8, color=ORANGE)

    # comparator
    cx = 10.6
    ax.add_patch(Polygon([[cx - 0.6, ytop + 0.55], [cx - 0.6, ytop - 0.95], [cx + 0.5, ytop - 0.2]],
                         closed=True, fc="#eef2fb", ec=NAVY, lw=2))
    ax.plot([9.6, cx - 0.6], [ytop, ytop], color=NAVY, lw=2.5)
    ax.plot([9.6, 9.6], [ytop, ytop], color=NAVY)
    ax.text(cx - 0.52, ytop - 0.02, "+", fontsize=12, va="center")
    ax.text(cx - 0.52, ytop - 0.55, "−", fontsize=12, va="center")
    ax.plot([cx - 0.6, cx - 0.6 - 0.0], [ytop - 0.55, ytop - 0.55], color="k", lw=1.3)
    ax.plot([cx - 0.85, cx - 0.6], [ytop - 0.55, ytop - 0.55], color="k", lw=1.3)
    ax.plot([cx - 0.85, cx - 0.85], [ytop - 0.55, ytop - 1.0], color="k", lw=1.3)
    ax.text(cx - 0.85, ytop - 1.12, "VCM", ha="center", va="top", fontsize=9)
    ax.text(cx - 0.2, ytop + 0.75, "comparator", ha="center", fontsize=9)

    # SAR logic block
    ax.add_patch(FancyBboxPatch((11.2, 1.3), 1.5, 2.3, boxstyle="round,pad=0.05",
                                fc="#fff4e6", ec=ORANGE, lw=2))
    ax.text(11.95, 2.45, "SAR\nlogic\n(10 b)", ha="center", va="center", fontsize=10, fontweight="bold")
    ax.annotate("", xy=(11.95, 3.62), xytext=(cx + 0.5, ytop - 0.2),
                arrowprops=dict(arrowstyle="->", color=NAVY, lw=1.6,
                                connectionstyle="angle,angleA=0,angleB=90"))
    ax.text(11.2, ytop - 0.05, "keep / reject", fontsize=8, color=NAVY)
    # control bus back to the bottom-plate switches
    ybus = 1.25
    ax.plot([xs[0] - 0.5, 11.2], [ybus, ybus], color=ORANGE, lw=2)
    for x, lab in zip(xs, labels):
        if lab != "···":
            ax.annotate("", xy=(x, ycap - 2.3), xytext=(x, ybus),
                        arrowprops=dict(arrowstyle="->", color=ORANGE, lw=1.2))
    ax.text(5.0, ybus - 0.35, "ref_en[9:0], gnd_en[9:0], φs  →  bottom-plate switches",
            ha="center", fontsize=9, color=ORANGE)
    ax.annotate("", xy=(12.9, 2.45), xytext=(12.7, 2.45), arrowprops=dict(arrowstyle="->"))
    ax.text(12.95, 2.45, "D[9:0]", va="center", fontsize=9)

    ax.text(0.3, 6.95, "10-bit binary-weighted capacitive DAC (sky130 MIM, Cu = 3×3 µm ≈ 20 fF, Ctot ≈ 20.5 pF)",
            fontsize=12, fontweight="bold", color=NAVY)
    ax.text(0.3, 6.6, "Bottom-plate sampling · conventional switching · V(x) = VCM − Vin + Σ bᵢ·Cᵢ/Ctot·VREF",
            fontsize=9.5, color=GREY)
    fig.savefig(os.path.join(IMG, "cdac_architecture.png"), dpi=150, bbox_inches="tight")
    plt.close(fig)


# --------------------------------------------------------------------------
def load_wave():
    return np.genfromtxt(os.path.join(ROOT, "results/spice/sar_wave.txt"), names=True)


def binary_search(d, vin=None, ts=40e-9, t0=40.5e-9, tb=20e-9, nb=10):
    if vin is None:   # first input of the closed-loop run (the plotted waveform)
        vin = float(open(os.path.join(ROOT, "results/spice/sar_codes.txt")).readlines()[1].split()[0])
    t, vx = d["time"], d["vx"]
    vos = np.interp(ts - 0.2e-9, t, vx) - 0.9
    fig, ax = plt.subplots(figsize=(10, 4.6))
    levels, bits = [], []
    for k in range(nb):
        tm = t0 + (k + 1) * tb - 3.5e-9          # just before the decision
        v = np.interp(tm, t, vx)
        # V(x) = VCM + g*(DAC - Vin) + Vos, g = 0.9916 (top-plate parasitic attenuation)
        levels.append(vin + (v - 0.9 - vos) / 0.9916)
        bits.append(1 if v < 0.9 else 0)          # exactly what the comparator decides
    for k, (lv, b) in enumerate(zip(levels, bits)):
        ax.plot([k, k + 1], [lv, lv], color=GREEN if b else RED, lw=3)
        ax.text(k + 0.5, lv + (0.012 if lv >= vin else -0.03), f"b{9-k}={b}", ha="center",
                fontsize=9, color=GREEN if b else RED, fontweight="bold")
    ax.axhline(vin, color=NAVY, ls="--", lw=1.5)
    ax.text(10.1, vin + 0.012, f"Vin = {vin:.4f} V", va="bottom", color=NAVY)
    code = sum(b << (9 - k) for k, b in enumerate(bits))
    ax.set_xlim(0, 11.8)
    ax.set_ylim(0.85, 1.4)
    ax.set_xticks(np.arange(10) + 0.5)
    ax.set_xticklabels([f"cycle {k+1}\n(b{9-k})" for k in range(10)], fontsize=8)
    ax.set_ylabel("DAC trial level [V]")
    ax.set_title(f"SAR binary search, extracted from the transistor-level simulation  →  "
                 f"D = {code} = {code:010b}b", fontsize=11)
    ax.grid(alpha=.25)
    ax.text(0.72, 0.86, "green = DAC ≤ Vin → bit kept\nred = DAC > Vin → bit rejected",
            fontsize=9, color=GREY, transform=ax.transAxes)
    fig.tight_layout()
    fig.savefig(os.path.join(IMG, "sar_binary_search.png"), dpi=150)
    plt.close(fig)
    print("binary-search code:", code)


def timing(d):
    t = d["time"] * 1e9
    fig, ax = plt.subplots(4, 1, figsize=(11, 7.5), sharex=True,
                           gridspec_kw=dict(height_ratios=[2.2, 1.2, 1.2, 1.2]))
    ax[0].plot(t, d["vx"], color=NAVY, lw=1.4, label="V(x) – CDAC top plate")
    ax[0].axhline(0.9, color=ORANGE, ls="--", lw=1.2, label="VCM (comparator threshold)")
    ax[0].set_ylabel("V")
    ax[0].legend(loc="upper right", fontsize=8)
    ax[0].axvspan(0, 40, color="#e8f4e8")
    ax[0].text(20, 1.12, "SAMPLE", ha="center", color=GREEN, fontweight="bold")
    for k in range(10):
        x0 = 40.5 + k * 20
        ax[0].axvline(x0, color="#cccccc", lw=.6)
        ax[0].text(x0 + 10, 0.27, f"b{9-k}", ha="center", fontsize=8, color=GREY)
    ax[0].set_title("Transistor-level SAR conversion with the StrongARM comparator (sky130, tt) — code 683", fontsize=11)
    ax[1].plot(t, d["vsn"], color=GREEN, label="φs  (bottom-plate Vin switches)")
    ax[1].plot(t, d["vtn"] + 0.05, color=ORANGE, ls="--", label="φs,e (top-plate switch, opens 1 ns earlier)")
    ax[1].legend(loc="upper right", fontsize=8)
    ax[1].set_ylabel("V")
    for k, c in (("vbot_b9", NAVY), ("vbot_b8", RED), ("vbot_b0", GREY)):
        ax[2].plot(t, d[k], color=c, label=k[1:].replace("bot_", "bottom plate "))
    ax[2].legend(loc="upper right", fontsize=8, ncol=3)
    ax[2].set_ylabel("V")
    for i, (k, c) in enumerate((("vq9", NAVY), ("vq8", RED), ("vq7", GREEN))):
        ax[3].plot(t, d[k] / 1.8 + 1.4 * (2 - i), color=c)
        ax[3].text(-8, 1.4 * (2 - i) + 0.3, k[1:].upper(), color=c, fontsize=9)
    ax[3].set_ylim(-0.3, 4.3)
    ax[3].set_yticks([])
    ax[3].set_ylabel("latched")
    ax[3].set_xlabel("time [ns]")
    ax[3].set_xlim(-10, 246)
    fig.tight_layout()
    fig.savefig(os.path.join(IMG, "sar_timing.png"), dpi=150)
    plt.close(fig)


def copy_results():
    for src, dst in (("results/model/mc_histograms.png", "mc_histograms.png"),
                     ("results/model/dnl_inl_mc_sample.png", "model_dnl_inl_binary_vs_split.png"),
                     ("results/model/split_cpy_sensitivity.png", "split_cpy_sensitivity.png"),
                     ("results/model/fft.png", "model_fft.png"),
                     ("results/spice/spice_dnl_inl.png", "spice_dnl_inl.png")):
        shutil.copy(os.path.join(ROOT, src), os.path.join(IMG, dst))




# --------------------------------------------------------------------------
def annotated_chip(raw=None):
    """Full-chip layout with block annotations (image axes in microns)."""
    raw = raw or os.path.join(IMG, "layout", "sar_adc_full_raw.png")
    if not os.path.exists(raw):
        return
    img = plt.imread(raw)
    fig, ax = plt.subplots(figsize=(12, 10.2))
    ax.imshow(img, extent=[-30, 178, -90, 230])
    notes = [
        ((84, 212), (200, 215), "StrongARM comparator\n+ SR latch  (custom)"),
        ((16, 200), (200, 190), "top-plate switch (x <-> VCM)"),
        ((83, 120), (200, 130), "1024-unit MIM CDAC\n32 x 32, common-centroid columns\n(edge dummy columns)"),
        ((89, 70), (200, 80), "mixed column: b4..b0 + dummy\n(escape lines in the gap)"),
        ((83, 34), (200, 40), "11 bottom-plate buses (met1)"),
        ((60, 13), (200, 10), "bottom-plate switch bank\nGND / VREF / Vin-TG per bit"),
        ((55, -47), (200, -40), "SAR controller (OpenLane)\n185 sky130_fd_sc_hd cells"),
        ((-6, 100), (-40, 125), "sn sp tn tp comp_clk\ncmp_keep risers (met3)"),
        ((-16, 60), (-40, 45), "vdd trunk (met4)"),
        ((172, -20), (200, -75), "vss trunk (met4)"),
    ]
    for (x, y), (tx, ty), text in notes:
        ax.annotate(text, xy=(x, y), xytext=(tx, ty), fontsize=9.5, color=NAVY,
                    ha="left" if tx > 0 else "right", va="center",
                    arrowprops=dict(arrowstyle="->", color=ORANGE, lw=1.3))
    ax.set_xlim(-150, 300)
    ax.set_ylim(-95, 232)
    ax.axis("off")
    ax.plot([-20, 30], [-93, -93], color="k", lw=2)          # 50 um scale bar
    ax.text(5, -91, "50 um", ha="center", va="bottom", fontsize=9)
    ax.set_title("sar_adc - 10-bit SAR ADC in SkyWater sky130  (198 x 308 um, DRC/LVS clean)",
                 color=NAVY, fontweight="bold")
    fig.tight_layout()
    fig.savefig(os.path.join(IMG, "layout", "sar_adc_annotated.png"), dpi=130)
    plt.close(fig)


# --------------------------------------------------------------------------
def postlayout_summary():
    """Post-layout results: CDAC bit-weight errors and the comparator
    matched-node imbalance before / after the symmetric re-layout."""
    w = np.loadtxt(os.path.join(ROOT, "results/postlayout/bit_weights.txt"), ndmin=2)[-1] * 1024
    err = w - 2.0 ** np.arange(10)
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.3))
    ax[0].bar([f"b{b}" for b in range(10)], err, color=[NAVY] * 9 + [ORANGE])
    ax[0].axhline(0, color="k", lw=0.8)
    ax[0].set_ylabel("bit-weight error [LSB]")
    ax[0].set_ylim(-0.5, 0.5)
    ax[0].set_title("Extracted CDAC (layout parasitics, no mismatch)\n"
                    "max|DNL| 0.14 LSB, max|INL| 0.09 LSB", fontsize=10)
    ax[0].grid(axis="y", alpha=.3)
    pairs = ["dp / dn", "outp_l / outn_l", "s / r", "q / qb"]
    before = [1.80, 1.55, 0.72, 4.84]     # |dC| fF, first (asymmetric) layout
    after = [0.32, 0.27, 0.51, 0.46]      # mirror-symmetric layout
    x = np.arange(len(pairs))
    ax[1].bar(x - 0.2, before, 0.4, color=RED, label="first layout (offset ~14 mV, +8 LSB)")
    ax[1].bar(x + 0.2, after, 0.4, color=GREEN, label="mirror-symmetric layout (offset 1.3 mV)")
    ax[1].set_xticks(x)
    ax[1].set_xticklabels(pairs)
    ax[1].set_ylabel("|C(a) - C(b)| extracted [fF]")
    ax[1].set_title("Comparator matched-node parasitic imbalance", fontsize=10)
    ax[1].legend(fontsize=8.5)
    ax[1].grid(axis="y", alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(IMG, "postlayout_summary.png"), dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    architecture()
    d = load_wave()
    binary_search(d)
    timing(d)
    copy_results()
    annotated_chip()
    postlayout_summary()
    shutil.copy(os.path.join(ROOT, "results/postlayout/spice_dnl_inl.png"),
                os.path.join(IMG, "postlayout_dnl_inl.png"))
    print("figures written to", IMG)
