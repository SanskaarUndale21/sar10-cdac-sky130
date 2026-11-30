#!/usr/bin/env python3
"""
Generate + run transistor-level ngspice testbenches for the 10-bit
binary-weighted SAR CDAC in SkyWater sky130 (MIM caps + 1.8 V switches).

Modes
  sar      : closed-loop SAR conversion. CDAC + switches are transistor level,
             comparator is ideal (B-source), SAR logic is XSPICE digital.
             Converts a list of input voltages and checks the output codes.
  weights  : bit-weight extraction. Each bit's bottom plate is stepped
             GND->VREF one at a time and dVx is measured; with the
             'tt_mm' corner (mismatch on) this gives a Monte-Carlo
             INL/DNL of the real netlist (superposition of a linear cap array).

Usage
  python3 gen_cdac.py sar
  python3 gen_cdac.py weights --mc 5
"""
import argparse
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PDK = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")) + "/sky130A"
LIB = f"{PDK}/libs.tech/ngspice/sky130.lib.spice"

NB = 10
VDD = 1.8
VREF = 1.8
VCM = 0.9
CU_W = CU_L = 3.0      # MIM unit cap (um) ~ 20 fF
TS = 40e-9             # sampling phase
TB = 20e-9             # one bit cycle (50 MHz internal clock)
T0 = TS + 0.5e-9       # conversion start

NFET = "sky130_fd_pr__nfet_01v8"
PFET = "sky130_fd_pr__pfet_01v8"


def n(x):  # seconds -> ngspice string in ns
    return f"{x*1e9:.4g}n"


def caps():
    """(name, units, bit) for every cap of the binary array."""
    c = [(f"b{b}", 2 ** b, b) for b in range(NB)]
    c.append(("dum", 1, None))
    return c


def switch_m(units):
    return max(1, units // 2)


def analog_core():
    """CDAC + bottom-plate switches + top-plate switch.  Gate nodes per cap j:
       sn/sp (shared Vin TG), rp_j (VREF pmos, active low), gn_j (GND nmos)."""
    L = ["* ---------------- CDAC core ----------------"]
    for name, u, _ in caps():
        m = switch_m(u)
        bot = f"bot_{name}"
        # MIM: c0 = top (capm / met4) -> comparator node x, c1 = bottom (met3)
        L.append(f"XC_{name} x {bot} sky130_fd_pr__cap_mim_m3_1 w={CU_W} l={CU_L} mf={u} m={u}")
        # Vin transmission gate
        L.append(f"XMsn_{name} {bot} sn vin 0 {NFET} w=1 l=0.15 m={m}")
        L.append(f"XMsp_{name} {bot} sp vin vdd {PFET} w=2 l=0.15 m={m}")
        # VREF pmos and GND nmos (inverter-style driver with split gates)
        L.append(f"XMrp_{name} {bot} rp_{name} vref vdd {PFET} w=2 l=0.15 m={m}")
        L.append(f"XMgn_{name} {bot} gn_{name} 0 0 {NFET} w=1 l=0.15 m={m}")
    # top-plate switch to VCM (opens first -> bottom-plate sampling)
    L.append("XMtn x tn vcm 0 " + NFET + " w=5 l=0.15 m=40")
    L.append("XMtp x tp vcm vdd " + PFET + " w=5 l=0.15 m=80")
    return L


def supplies(vin):
    return [
        f"Vdd vdd 0 {VDD}",
        f"Vref vref 0 {VREF}",
        f"Vcm vcm 0 {VCM}",
        f"Vvin vin 0 {vin}",
        # sampling clocks (analog, 100 ps edges)
        f"Vsn sn 0 pulse(0 {VDD} 0 0.1n 0.1n {n(TS)} 1)",
        f"Vsp sp 0 pulse({VDD} 0 0 0.1n 0.1n {n(TS)} 1)",
        f"Vtn tn 0 pulse(0 {VDD} 0 0.1n 0.1n {n(TS-1e-9)} 1)",
        f"Vtp tp 0 pulse({VDD} 0 0 0.1n 0.1n {n(TS-1e-9)} 1)",
    ]


# --------------------------------------------------------------------------
def netlist_sar(vins, corner="tt"):
    tend = T0 + NB * TB + 5e-9
    L = [f"* 10-bit SAR CDAC closed-loop testbench (sky130, corner {corner})",
         f".lib {LIB} {corner}"]
    L += supplies(vins[0])
    L += analog_core()
    L += ["* ---------------- ideal comparator ----------------",
          f"Bcmp cmp 0 V = v(x) < v(vcm) ? {VDD} : 0",
          "* ---------------- SAR logic (XSPICE) ----------------",
          ".model a2d adc_bridge(in_low=0.9 in_high=0.9 rise_delay=10p fall_delay=10p)",
          ".model d2a dac_bridge(out_low=0 out_high=1.8 t_rise=100p t_fall=100p)",
          ".model dff d_dff(clk_delay=100p set_delay=100p reset_delay=100p)",
          ".model and2 d_and(rise_delay=50p fall_delay=50p)",
          ".model nand2 d_nand(rise_delay=50p fall_delay=50p)",
          ".model or2 d_or(rise_delay=50p fall_delay=50p)",
          ".model zero d_pulldown",
          "Azero lo zero",
          f"Vconv conv_a 0 pulse(0 {VDD} {n(T0)} 0.1n 0.1n 1u 2u)",
          f"Vrst rst_a 0 pulse({VDD} 0 {n(TS)} 0.1n 0.1n 1u 2u)",
          "Aa2d [cmp conv_a rst_a] [cmp_d conv rst] a2d"]
    for b in range(NB):
        k = NB - 1 - b                          # cycle index (MSB first)
        ton = T0 + k * TB
        # comparator decision 3 ns before cycle end: leaves margin for the
        # ~1 ns XSPICE event->analog latency before the trial pulse drops
        tclk = ton + TB - 3e-9
        L += [
            # Break-before-make ordering of the trial pulses:
            #  * raised 0.3 ns before the cycle, so conv & ~bit never glitches
            #    the MSB bottom plate to GND when conversion starts;
            #  * dropped 0.6 ns before the cycle ends (after the decision
            #    clock), so a rejected bit leaves VREF *before* the next trial
            #    bit rises -> top plate never overshoots the supply rails.
            f"Vp{b} p{b}_a 0 pulse(0 {VDD} {n(ton-0.3e-9)} 0.1n 0.1n {n(TB-0.3e-9)} 1)",
            f"Vck{b} ck{b}_a 0 pulse(0 {VDD} {n(tclk)} 0.1n 0.1n 0.5n 1)",
            f"Aa2d{b} [p{b}_a ck{b}_a] [p{b} ck{b}] a2d",
            f"Adff{b} cmp_d ck{b} lo rst d{b} d{b}n dff",   # keep bit if Vx<Vcm
            f"Aor{b} [p{b} d{b}] bit{b} or2",
            f"Arp{b} [conv bit{b}] rpd_b{b} nand2",
            f"Agn{b} [conv ~bit{b}] gnd_b{b} and2",
            f"Ad2a{b} [rpd_b{b} gnd_b{b} d{b}] [rp_b{b} gn_b{b} q{b}] d2a",
        ]
    L += ["Ad2adum [rst] [rstn_a] d2a",
          "Bgndum gn_dum 0 V = 1.8 - v(rstn_a)",
          f"Vrpdum rp_dum 0 {VDD}"]
    vlist = " ".join(f"{v:.6f}" for v in vins)
    qs = " ".join(f"$&q{b}v" for b in range(NB))   # bit voltages b0..b9
    L += [".options method=gear reltol=1e-4",
          ".control",
          "set wr_singlescale",
          "set wr_vecnames",
          f"echo \"vin top_plate_offset_mV q0..q9\" > {ROOT}/results/spice/sar_codes.txt",
          "let first = 1",
          f"foreach v {vlist}",
          "  alter vvin dc = $v",
          f"  tran 20p {n(tend)} 0 50p",
          *[f"  meas tran q{b}v find v(q{b}) at={n(tend-1e-9)}" for b in range(NB)],
          f"  meas tran vxh find v(x) at={n(TS-0.2e-9)}",
          f"  let vos_mv = (vxh - {VCM})*1000",
          f"  echo \"$v $&vos_mv {qs}\" >> {ROOT}/results/spice/sar_codes.txt",
          "  if first = 1",
          f"    wrdata {ROOT}/results/spice/sar_wave.txt v(x) v(vcm) v(bot_b9) v(bot_b8) v(bot_b0) v(sn) v(tn) v(q9) v(q8) v(q7)",
          "    let first = 0",
          "  end",
          "end",
          "quit",
          ".endc",
          ".end"]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------
def netlist_weights(corner="tt_mm", seed=1):
    """All bottoms sample 0 V, then each cap is stepped to VREF one at a time."""
    names = [c[0] for c in caps()]
    win = 20e-9
    L = [f"* CDAC bit-weight extraction (sky130, corner {corner}, seed {seed})",
         f".lib {LIB} {corner}"]
    L += supplies(0.0)
    L += analog_core()
    meas = []
    for j, name in enumerate(names):
        t_on = T0 + 5e-9 + 2 * j * win
        t_off = t_on + win
        # gn: high after TS, low during [t_on, t_off]; rp: low during window
        gn = (f"pwl(0 0 {n(TS)} 0 {n(TS+0.1e-9)} {VDD} {n(t_on-0.3e-9)} {VDD} "
              f"{n(t_on-0.2e-9)} 0 {n(t_off+0.2e-9)} 0 {n(t_off+0.3e-9)} {VDD})")
        rp = (f"pwl(0 {VDD} {n(t_on)} {VDD} {n(t_on+0.1e-9)} 0 "
              f"{n(t_off-0.1e-9)} 0 {n(t_off)} {VDD})")
        L.append(f"Vgn_{name} gn_{name} 0 {gn}")
        L.append(f"Vrp_{name} rp_{name} 0 {rp}")
        meas.append((name, t_on - 1e-9, t_off - 1e-9))
    tend = meas[-1][2] + 5e-9
    L += [f".options seed={seed}",
          ".options method=gear reltol=1e-5 abstol=1e-13 vntol=1e-7",
          ".control",
          f"tran 20p {n(tend)} 0 50p"]
    for name, t0, t1 in meas:
        L.append(f"meas tran va_{name} find v(x) at={n(t0)}")
        L.append(f"meas tran vb_{name} find v(x) at={n(t1)}")
        L.append(f"echo \"W {name} $&vb_{name} $&va_{name}\"")
    L += ["quit", ".endc", ".end"]
    return "\n".join(L) + "\n", tend


def run(netfile):
    env = dict(os.environ)
    p = subprocess.run(["ngspice", "-b", netfile], capture_output=True, text=True,
                       cwd=os.path.dirname(netfile), env=env)
    if p.returncode != 0 and "W " not in p.stdout:
        print(p.stdout[-3000:], p.stderr[-3000:])
        sys.exit("ngspice failed")
    return p.stdout


def do_sar(args):
    os.makedirs(f"{ROOT}/results/spice", exist_ok=True)
    lsb = VREF / 2 ** NB
    rng = np.random.default_rng(3)
    # edge-ish + random inputs, placed mid-code so the ideal code is unambiguous
    # first input (683 = 1010101011b) is the one whose waveform gets plotted
    codes = [683, 0, 1, 255, 511, 512, 513, 767, 1022, 1023] + list(rng.integers(0, 1024, args.n))
    vins = [(c + 0.5) * lsb for c in codes]
    net = f"{HERE}/sar_tb.spice"
    open(net, "w").write(netlist_sar(vins, args.corner))
    print(f"Running {len(vins)} conversions ({net}) ...")
    run(net)
    rows = np.loadtxt(f"{ROOT}/results/spice/sar_codes.txt", skiprows=1, ndmin=2)
    errs = []
    print(f"{'Vin [V]':>10} {'ideal':>6} {'spice':>6} {'err':>4} {'Vos[mV]':>8}")
    rows = np.column_stack([rows[:, 0],
                            (rows[:, 2:] > VDD / 2) @ (2 ** np.arange(NB)), rows[:, 1]])
    for (v, c, vos), ci in zip(rows, codes):
        errs.append(int(c) - ci)
        print(f"{v:10.5f} {ci:6d} {int(c):6d} {errs[-1]:4d} {vos:8.3f}")
    errs = np.array(errs)
    vos = rows[:, 2].mean()
    print(f"Top-plate switch charge-injection offset: {vos:.3f} mV = {vos/1e3/lsb:.2f} LSB")
    # expected code including the measured top-plate offset (Vx = Vcm - Vin + DAC + Vos,
    # so a negative Vos looks like a larger input), clipped to the code range
    exp = np.clip(np.floor((rows[:, 0] - rows[:, 2] / 1e3) / lsb), 0, 2 ** NB - 1).astype(int)
    resid = rows[:, 1].astype(int) - exp
    print(f"Code error vs ideal: max |err| = {np.abs(errs).max()} LSB (offset only)")
    print(f"Code error vs ideal + measured offset: max |err| = {np.abs(resid).max()} LSB "
          f"-> {'PASS' if np.abs(resid).max() == 0 else 'FAIL'}")
    plot_sar()


def plot_sar():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    d = np.genfromtxt(f"{ROOT}/results/spice/sar_wave.txt", names=True)
    t = d["time"] * 1e9
    fig, ax = plt.subplots(3, 1, figsize=(10, 7), sharex=True)
    ax[0].plot(t, d["vx"], label="V(x) top plate")
    ax[0].plot(t, d["vvcm"], "--", label="VCM")
    ax[0].set_ylabel("V")
    ax[0].legend(loc="upper right")
    ax[0].set_title("Closed-loop SAR conversion, Vin -> code 683 (sky130 CDAC, transistor-level)")
    for k in ("vbot_b9", "vbot_b8", "vbot_b0"):
        ax[1].plot(t, d[k], label=k[1:])
    ax[1].plot(t, d["vsn"], ":", label="phi_s (bottom)")
    ax[1].plot(t, d["vtn"], ":", label="phi_s,e (top)")
    ax[1].legend(loc="upper right", fontsize=8)
    ax[1].set_ylabel("V")
    for i, k in enumerate(("vq9", "vq8", "vq7")):
        ax[2].plot(t, d[k] + 2.2 * (2 - i), label=k[1:])
    ax[2].set_yticks([])
    ax[2].set_ylabel("latched bits")
    ax[2].legend(loc="upper right", fontsize=8)
    ax[2].set_xlabel("time [ns]")
    fig.tight_layout()
    fig.savefig(f"{ROOT}/results/spice/sar_conversion.png", dpi=130)


def do_weights(args):
    os.makedirs(f"{ROOT}/results/spice", exist_ok=True)
    sys.path.insert(0, f"{ROOT}/model")
    import cdac_model as M
    allw = []
    for s in range(args.mc):
        seed = args.seed + s
        txt, _ = netlist_weights(args.corner, seed)
        net = f"{HERE}/weights_tb_{s}.spice"
        open(net, "w").write(txt)
        out = run(net)
        w = {}
        for m in re.finditer(r"^W (\S+) (\S+) (\S+)", out, re.M):
            w[m.group(1)] = (float(m.group(2)) - float(m.group(3))) / VREF
        if len(w) != NB + 1:
            print(out[-2000:])
            sys.exit("weight extraction failed")
        wb = np.array([w[f"b{b}"] for b in range(NB)])
        wa = sum(w.values())
        dnl, inl, _ = M.dnl_inl(wb, wa)
        allw.append(wb / wa)
        print(f"run {s} seed {seed}: gain(w_all) = {wa:.4f}  MSB = {wb[-1]/wa*1024:8.3f} LSB  "
              f"max|DNL| = {np.abs(dnl).max():.3f}  max|INL| = {np.abs(inl).max():.3f}")
        if s == 0:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            fig, ax = plt.subplots(2, 1, figsize=(9, 5), sharex=True)
            ax[0].plot(dnl, lw=.6)
            ax[0].set_ylabel("DNL [LSB]")
            ax[0].set_title(f"Transistor-level CDAC ({args.corner}) from extracted bit weights")
            ax[1].plot(inl, lw=.8, color="C1")
            ax[1].set_ylabel("INL [LSB]")
            ax[1].set_xlabel("code")
            fig.tight_layout()
            fig.savefig(f"{ROOT}/results/spice/spice_dnl_inl.png", dpi=130)
    np.savetxt(f"{ROOT}/results/spice/bit_weights.txt", np.array(allw),
               header="normalised bit weights b0..b9 (ideal 2^b/1024), one row per MC run")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["sar", "weights"])
    ap.add_argument("--corner", default=None)
    ap.add_argument("--n", type=int, default=6, help="random extra inputs (sar)")
    ap.add_argument("--mc", type=int, default=3, help="MC runs (weights)")
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    if a.mode == "sar":
        a.corner = a.corner or "tt"
        do_sar(a)
    else:
        a.corner = a.corner or "tt_mm"
        do_weights(a)


if __name__ == "__main__":
    main()
