#!/usr/bin/env python3
"""
Characterise the StrongARM comparator (spice/comparator.spice):

  * offset  : input staircase from -STEP*N/2 to +STEP*N/2, one step per clock
              cycle; the threshold is where the decisions flip 0 -> 1.
              Run twice (rising and falling staircase) to expose hysteresis /
              memory effects.
  * delay   : clk rising edge -> q (or qb) crossing VDD/2, at +/-1 mV input
  * Monte-Carlo offset with the sky130 'tt_mm' corner (device mismatch on).

Usage:  python3 comp_char.py [--mc 10]
"""
import argparse
import os
import re
import subprocess

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PDK = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")) + "/sky130A"
LIB = f"{PDK}/libs.tech/ngspice/sky130.lib.spice"
VCM = 0.9
T = 20e-9          # clock period (same as SAR bit cycle)
SRC = os.path.join(HERE, "comparator.spice")   # --pex: extracted layout


def staircase(levels):
    """PWL with one level per clock cycle; level changes while clk is low."""
    pts = []
    for k, v in enumerate(levels):
        t0 = k * T + 0.2e-9
        pts += [f"{t0*1e9:.3f}n {VCM+v:.7f}", f"{(t0+T-0.4e-9)*1e9:.3f}n {VCM+v:.7f}"]
    return "pwl(" + " ".join(pts) + ")"


def netlist(levels, corner, seed):
    n = len(levels)
    meas = []
    for k in range(n):
        t = k * T + T - 0.5e-9          # end of evaluation half-cycle
        meas.append(f"meas tran q{k} find v(q) at={t*1e9:.3f}n")
    # delay at the first cycle (clk rises at T/2)
    return f"""* comparator characterisation
.lib {LIB} {corner}
.include {SRC}
.options seed={seed}
Vdd vdd 0 1.8
Vclk clk 0 pulse(0 1.8 {T/2*1e9}n 0.1n 0.1n {T/2*1e9-0.2}n {T*1e9}n)
Vinn inn 0 {VCM}
Vinp inp 0 {staircase(levels)}
XC inp inn clk q qb vdd 0 comparator
Cq q 0 5f
Cqb qb 0 5f
.tran 10p {n*T*1e9}n
.control
run
{chr(10).join(meas)}
* delay on the 3rd clock edge: the input steps -5 mV -> +5 mV, so q must rise
meas tran tclk when v(clk)=0.9 rise=3
meas tran tq when v(q)=0.9 rise=1 td={(T/2 + 2*T)*1e9 - 0.2}n
quit
.endc
.end
"""


def run(levels, corner="tt", seed=1, tag="c"):
    net = os.path.join(HERE, f"comp_char_{tag}.spice")
    open(net, "w").write(netlist(levels, corner, seed))
    out = subprocess.run(["ngspice", "-b", net], capture_output=True, text=True, cwd=HERE).stdout
    q = []
    for k in range(len(levels)):
        m = re.search(rf"^q{k}\s*=\s*(\S+)", out, re.M)
        q.append(float(m.group(1)) > 0.9 if m else None)
    meas = {k: float(v) for k, v in re.findall(r"^(tclk|tq)\s*=\s*(\S+)", out, re.M)}
    return q, meas


def threshold(levels, q):
    """Input level at which the decision flips (midpoint of first change)."""
    for k in range(1, len(q)):
        if q[k] != q[k - 1]:
            return 0.5 * (levels[k] + levels[k - 1])
    return np.nan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mc", type=int, default=8)
    ap.add_argument("--step", type=float, default=0.05e-3)
    ap.add_argument("--span", type=float, default=2e-3)
    ap.add_argument("--pex", action="store_true", help="characterise the extracted layout")
    a = ap.parse_args()
    global SRC
    tag = ""
    if a.pex:
        SRC = os.path.join(ROOT, "layout", "pex", "comparator_pex.spice")
        tag = "_postlayout"
    os.makedirs(f"{ROOT}/results/comparator", exist_ok=True)
    lines = []

    def log(s):
        print(s)
        lines.append(s)

    # 1. polarity + delay: alternate +1 mV / -1 mV
    lv = [5e-3, -5e-3] * 3
    q, m = run(lv, tag="pol")
    ok = q == [True, False] * 3
    log(f"Polarity check (+5 mV/-5 mV x3): decisions {['1' if x else '0' for x in q]} -> "
        f"{'PASS' if ok else 'FAIL'}")
    tdel = m["tq"] - m["tclk"]
    log(f"Decision delay at 5 mV input (clk -> SR-latch output): {tdel*1e12:.0f} ps")

    # 2. nominal offset + hysteresis
    lv_up = list(np.arange(-a.span, a.span + 1e-12, a.step))
    q_up, _ = run(lv_up, tag="up")
    q_dn, _ = run(lv_up[::-1], tag="dn")
    th_up, th_dn = threshold(lv_up, q_up), threshold(lv_up[::-1], q_dn)
    log(f"Nominal (tt) threshold: rising {th_up*1e3:+.3f} mV, falling {th_dn*1e3:+.3f} mV "
        f"-> hysteresis {abs(th_up-th_dn)*1e3:.3f} mV (resolution {a.step*1e3:.2f} mV)")

    # 3. Monte-Carlo offset (coarser, wider staircase)
    span, step = 15e-3, 0.25e-3
    lv_mc = list(np.arange(-span, span + 1e-12, step))
    offs = []
    for s in range(a.mc):
        q, _ = run(lv_mc, corner="tt_mm", seed=11 + s, tag=f"mc{s}")
        th = threshold(lv_mc, q)
        offs.append(th)
        log(f"  MC seed {11+s:3d}: offset {th*1e3:+.2f} mV")
    offs = np.array(offs)
    lsb = 1.8 / 1024
    log(f"MC offset: mean {np.nanmean(offs)*1e3:+.2f} mV, sigma {np.nanstd(offs)*1e3:.2f} mV "
        f"({np.nanstd(offs)/lsb:.2f} LSB)  [n={a.mc}]")
    log("Note: comparator offset is a constant input-referred offset of the ADC "
        "(no DNL/INL impact); it is calibrated together with the top-plate offset.")
    open(f"{ROOT}/results/comparator/comparator_summary{tag}.txt", "w").write("\n".join(lines) + "\n")
    for f in os.listdir(HERE):
        if f.startswith("comp_char_") and f.endswith(".spice"):
            os.remove(os.path.join(HERE, f))


if __name__ == "__main__":
    main()
