#!/usr/bin/env python3
"""
Behavioral model of a 10-bit SAR ADC capacitive DAC (charge-redistribution).

Supports two CDAC architectures:
  binary : 512,256,...,2,1 + 1 dummy unit caps (1024 Cu total)
  split  : 5b MSB array + bridge cap Ca = 32/31 Cu + 5b LSB array (64 Cu total)

The DAC is solved exactly from charge conservation on the floating top-plate
node(s), so parasitics (Cpx on the comparator node, Cpy on the LSB node of the
split array) and bridge-cap errors show up exactly as they would on silicon.

Outputs (in ../results/model/):
  - DNL/INL of one Monte-Carlo instance per architecture
  - Monte-Carlo histograms of max|DNL|, max|INL|
  - Split-cap Cpy sensitivity
  - Sine-wave FFT / ENOB
"""
import argparse
import os

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

NBITS = 10
VREF = 1.8
# Sky130 MIM (cap_mim_m3_1) mismatch from the PDK model:
#   sigma(C)/C = 2.8 % / sqrt(W*L[um^2] * mf)
A_MIM = 0.028
UNIT_W = UNIT_L = 3.0  # um  -> ~20 fF unit cap
SIGMA_U = A_MIM / np.sqrt(UNIT_W * UNIT_L)


# --------------------------------------------------------------------------
# CDAC construction: list of capacitors (units, top_node, role, bit)
#   top_node: 0 = X (comparator node), 1 = Y (LSB node of split array)
# --------------------------------------------------------------------------
def build_array(arch):
    caps = []
    if arch == "binary":
        for b in range(NBITS):
            caps.append(dict(units=2 ** b, node=0, bit=b))
        caps.append(dict(units=1, node=0, bit=None))  # dummy -> always GND
        bridge = None
    elif arch == "split":
        nl = NBITS // 2
        for b in range(nl):  # LSB sub-array on node Y
            caps.append(dict(units=2 ** b, node=1, bit=b))
        caps.append(dict(units=1, node=1, bit=None))  # LSB dummy
        for b in range(NBITS - nl):  # MSB sub-array on node X
            caps.append(dict(units=2 ** b, node=0, bit=b + nl))
        bridge = 2 ** nl / (2 ** nl - 1)  # Ca = 32/31 Cu
    else:
        raise ValueError(arch)
    return caps, bridge


def weights(arch, rng=None, sigma_u=SIGMA_U, cpx=0.0, cpy=0.0, ca_err=0.0):
    """Return (w_bits[NBITS], w_all) = dVx per 1 V step on each bit's bottom
    plate, and on *all* bottom plates (what Vin sees during bottom-plate
    sampling).  Units of Cu for parasitics."""
    caps, bridge = build_array(arch)
    c = np.array([cp["units"] for cp in caps], float)
    if rng is not None and sigma_u > 0:
        # each cap = sum of `units` independent unit caps
        c = c * (1 + rng.standard_normal(len(c)) * sigma_u / np.sqrt(c))
    node = np.array([cp["node"] for cp in caps])

    if bridge is None:
        ctot = c.sum() + cpx
        w_each = c / ctot
    else:
        ca = bridge * (1 + ca_err)
        if rng is not None and sigma_u > 0:
            ca *= 1 + rng.standard_normal() * sigma_u / np.sqrt(ca)
        cx = c[node == 0].sum() + cpx + ca
        cy = c[node == 1].sum() + cpy + ca
        # Nodal charge equations:  [cx -ca; -ca cy] [dVx dVy]^T = [qx qy]^T
        M = np.array([[cx, -ca], [-ca, cy]])
        Minv = np.linalg.inv(M)
        w_each = np.where(node == 0, Minv[0, 0], Minv[0, 1]) * c
    wb = np.zeros(NBITS)
    for cp, w in zip(caps, w_each):
        if cp["bit"] is not None:
            wb[cp["bit"]] = w
    return wb, w_each.sum()


# --------------------------------------------------------------------------
# SAR conversion with ideal comparator (+ optional comparator noise)
# --------------------------------------------------------------------------
def sar_convert(vin, wb, w_all, vref=VREF, comp_noise=0.0, rng=None):
    """Vectorised SAR: returns output codes for array of vin."""
    vin = np.asarray(vin, float)
    code = np.zeros(vin.shape, dtype=np.int64)
    dac = np.zeros(vin.shape)
    for b in range(NBITS - 1, -1, -1):
        trial = dac + wb[b] * vref
        # Vx - Vcm = trial - Vin*w_all ; keep bit if Vx < Vcm
        diff = trial - vin * w_all
        if comp_noise > 0:
            diff = diff + rng.standard_normal(vin.shape) * comp_noise
        keep = diff < 0
        dac = np.where(keep, trial, dac)
        code |= keep.astype(np.int64) << b
    return code


def dnl_inl(wb, w_all, pts_per_code=64):
    n = 2 ** NBITS
    vin = (np.arange(n * pts_per_code) + 0.5) / (n * pts_per_code) * VREF
    codes = sar_convert(vin, wb, w_all)
    hist = np.bincount(codes, minlength=n).astype(float)
    h = hist[1:-1]  # drop end codes
    dnl = h / h.mean() - 1
    inl = np.cumsum(dnl)
    inl -= np.linspace(inl[0], inl[-1], len(inl))  # end-point fit
    return dnl, inl, hist


def enob_sine(wb, w_all, nfft=4096, cycles=127, comp_noise=0.0, rng=None,
              ktc_noise=0.0):
    t = np.arange(nfft)
    amp = 0.5 * VREF * 0.999
    vin = VREF / 2 + amp * np.sin(2 * np.pi * cycles * t / nfft)
    if ktc_noise > 0:
        vin = vin + rng.standard_normal(nfft) * ktc_noise
    code = sar_convert(vin, wb, w_all, comp_noise=comp_noise, rng=rng)
    x = code - code.mean()
    spec = np.abs(np.fft.rfft(x)) ** 2  # coherent sampling -> rectangular window
    spec[0] = 0
    sig = spec[cycles]
    noise = spec.sum() - sig
    sndr = 10 * np.log10(sig / noise)
    sfdr = 10 * np.log10(sig / max(spec[np.arange(len(spec)) != cycles].max(), 1e-30))
    return sndr, (sndr - 1.76) / 6.02, sfdr, spec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mc", type=int, default=500, help="Monte-Carlo runs")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "..", "results", "model"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    print(f"Unit cap {UNIT_W}x{UNIT_L} um MIM, sigma_u = {SIGMA_U*100:.2f} %")
    print(f"LSB = {VREF/2**NBITS*1e3:.3f} mV\n")

    # ---- 1. ideal sanity check -------------------------------------------
    for arch in ("binary", "split"):
        wb, wa = weights(arch)
        dnl, inl, _ = dnl_inl(wb, wa)
        print(f"[ideal  {arch:6s}] w_all={wa:.5f}  MSB w={wb[-1]:.5f}  LSB w={wb[0]*1024:.4f} LSB"
              f"  max|DNL|={np.abs(dnl).max():.3f}  max|INL|={np.abs(inl).max():.3f}")

    # ---- 2. Monte-Carlo mismatch -------------------------------------------
    res = {}
    fig, axs = plt.subplots(2, 2, figsize=(12, 7))
    for col, arch in enumerate(("binary", "split")):
        md, mi, en = [], [], []
        for k in range(args.mc):
            wb, wa = weights(arch, rng)
            dnl, inl, _ = dnl_inl(wb, wa, pts_per_code=16)
            md.append(np.abs(dnl).max())
            mi.append(np.abs(inl).max())
            if k == 0:
                axs[0, col].plot(dnl, lw=0.6)
                axs[0, col].set_title(f"{arch}: DNL (one MC sample)")
                axs[0, col].set_ylabel("DNL [LSB]")
                axs[1, col].plot(inl, lw=0.8, color="C1")
                axs[1, col].set_title(f"{arch}: INL (end-point)")
                axs[1, col].set_ylabel("INL [LSB]")
                axs[1, col].set_xlabel("code")
            if k < 100:
                en.append(enob_sine(wb, wa)[1])
        md, mi = np.array(md), np.array(mi)
        ntot = 1024 if arch == "binary" else 64 + 32 / 31
        res[arch] = (md, mi)
        print(f"[MC {args.mc:4d} {arch:6s}] total C = {ntot:7.1f} Cu | max|DNL| mean {md.mean():.3f}"
              f"  99%: {np.percentile(md, 99):.3f} | max|INL| mean {mi.mean():.3f}"
              f"  99%: {np.percentile(mi, 99):.3f} | P(DNL<0.5 & INL<0.5) = "
              f"{np.mean((md < .5) & (mi < .5))*100:.1f} % | ENOB mean {np.mean(en):.2f}")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "dnl_inl_mc_sample.png"), dpi=130)

    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
    for arch, (md, mi) in res.items():
        ax[0].hist(md, bins=40, alpha=0.6, label=arch)
        ax[1].hist(mi, bins=40, alpha=0.6, label=arch)
    ax[0].set_xlabel("max |DNL| [LSB]")
    ax[1].set_xlabel("max |INL| [LSB]")
    for a in ax:
        a.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "mc_histograms.png"), dpi=130)

    # ---- 3. Parasitic sensitivity of split array ---------------------------
    print("\nSplit-array parasitic sensitivity (no mismatch):")
    cpys = np.linspace(0, 2, 21)
    worst = []
    for cpy in cpys:
        wb, wa = weights("split", cpy=cpy)
        dnl, inl, _ = dnl_inl(wb, wa)
        worst.append(np.abs(dnl).max())
    for cpy, w in zip(cpys[::5], worst[::5]):
        print(f"   Cpy = {cpy:.1f} Cu  ->  max|DNL| = {w:.3f} LSB")
    wb, wa = weights("split", cpx=10)
    dnl, _, _ = dnl_inl(wb, wa)
    print(f"   Cpx = 10 Cu (comparator node) -> max|DNL| = {np.abs(dnl).max():.3f} LSB (gain error only)")
    fig, ax = plt.subplots(figsize=(6, 3.8))
    ax.plot(cpys, worst, "o-")
    ax.set_xlabel("Parasitic on LSB node Cpy [Cu]")
    ax.set_ylabel("max |DNL| [LSB]")
    ax.set_title("Split CDAC: sensitivity to LSB-node parasitic")
    ax.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "split_cpy_sensitivity.png"), dpi=130)

    # ---- 4. Sine FFT incl. noise (binary, one MC sample) -------------------
    k = 1.380649e-23
    ctot = 1024 * 20e-15
    ktc = np.sqrt(k * 300 / ctot)
    wb, wa = weights("binary", rng)
    sndr, enob, sfdr, spec = enob_sine(wb, wa, comp_noise=0.3e-3, rng=rng, ktc_noise=ktc)
    print(f"\nBinary, mismatch + kT/C ({ktc*1e6:.0f} uV) + 0.3 mV comparator noise:"
          f" SNDR = {sndr:.2f} dB, ENOB = {enob:.2f}, SFDR = {sfdr:.1f} dBc")
    fig, ax = plt.subplots(figsize=(7, 3.8))
    f = np.arange(len(spec)) / 4096
    ax.plot(f, 10 * np.log10(spec / spec.max() + 1e-20), lw=.6)
    ax.set_ylim(-130, 5)
    ax.set_xlabel("f / fs")
    ax.set_ylabel("dBFS")
    ax.set_title(f"Output spectrum: SNDR {sndr:.1f} dB, ENOB {enob:.2f}")
    fig.tight_layout()
    fig.savefig(os.path.join(args.out, "fft.png"), dpi=130)
    print(f"\nPlots written to {os.path.abspath(args.out)}")


if __name__ == "__main__":
    main()
