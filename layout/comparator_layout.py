#!/usr/bin/env python3
"""
Layout of the StrongARM comparator + output buffers + NOR SR latch
(spice/comparator.spice), built with the two-row channel router.

N row (left -> right):  M3  M1  M0  M2  M4 | IS_n IR_n | N1a N2a  N1b N2b
P row (left -> right):  M9  M7  M5  M6  M8  M10 | IS_p IR_p | P1a P2a P1b P2b

The latch core is mirror-symmetric about M0 / between M5|M6, so every
matched pair (M1/M2, M3/M4, M5/M6, M7/M8, M9/M10) sees the same
surroundings and routing.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from maglib import run_magic, PDK          # noqa: E402
from rowcell import Dev, build_rowcell      # noqa: E402

n, p = "n", "p"
# Dev(name, kind, w, l, nf, A(source side), G, B(drain side))
NROW = [
    Dev("M3", n, 2, 0.15, 1, "dp", "outp_l", "outn_l"),
    Dev("M1", n, 4, 0.30, 2, "tail", "inp", "dp"),
    Dev("M0", n, 2, 0.30, 1, "vss", "clk", "tail"),
    Dev("M2", n, 4, 0.30, 2, "tail", "inn", "dn"),
    Dev("M4", n, 2, 0.15, 1, "dn", "outn_l", "outp_l"),
    Dev("IS_n", n, 2, 0.15, 1, "vss", "outn_l", "s"),
    Dev("IR_n", n, 2, 0.15, 1, "vss", "outp_l", "r"),
    Dev("N1a", n, 2, 0.15, 1, "vss", "r", "q"),       # NOR1: q = !(r | qb)
    Dev("N2a", n, 2, 0.15, 1, "vss", "qb", "q"),
    Dev("N1b", n, 2, 0.15, 1, "vss", "s", "qb"),      # NOR2: qb = !(s | q)
    Dev("N2b", n, 2, 0.15, 1, "vss", "q", "qb"),
]
PROW = [
    Dev("M9", p, 2, 0.15, 1, "vdd", "clk", "dp"),
    Dev("M7", p, 2, 0.15, 1, "vdd", "clk", "outn_l"),
    Dev("M5", p, 2, 0.15, 1, "vdd", "outp_l", "outn_l"),
    Dev("M6", p, 2, 0.15, 1, "vdd", "outn_l", "outp_l"),
    Dev("M8", p, 2, 0.15, 1, "vdd", "clk", "outp_l"),
    Dev("M10", p, 2, 0.15, 1, "vdd", "clk", "dn"),
    Dev("IS_p", p, 2, 0.15, 1, "vdd", "outn_l", "s"),
    Dev("IR_p", p, 2, 0.15, 1, "vdd", "outp_l", "r"),
    Dev("P1a", p, 4, 0.15, 1, "vdd", "r", "m1"),
    Dev("P2a", p, 4, 0.15, 1, "m1", "qb", "q"),
    Dev("P1b", p, 4, 0.15, 1, "vdd", "s", "m2"),
    Dev("P2b", p, 4, 0.15, 1, "m2", "q", "qb"),
]
PORTS = ["inp", "inn", "clk", "q", "qb", "vdd", "vss"]


def main():
    out = os.path.join(HERE, "comparator")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    L, info = build_rowcell("comparator", NROW, PROW, os.path.join(HERE, "devlib"), PORTS)
    tcl = [f"addpath {os.path.join(HERE, 'devlib')}", L.tcl(out), "load comparator"]
    for i, (name, layer, r) in enumerate(L.ports, start=1):
        tcl.append(f"box {r.x0}um {r.y0}um {r.x1}um {r.y1}um; select area label; catch {{port make {i}}}")
    tcl += ["select top cell", "save comparator",
            "drc style drc(full)", "drc check", "drc catchup",
            "puts \"DRCCOUNT [drc list count total]\"",
            "set f [open drc.txt w]",
            "foreach {msg boxes} [drc listall why] { puts $f \"$msg  ([llength $boxes])\"; "
            "foreach b [lrange $boxes 0 4] { puts $f \"    $b\" } }",
            "close $f",
            "extract do local", "extract no capacitance", "extract all",
            "ext2spice lvs", "ext2spice -o comparator.lay.spice", "gds write comparator.gds"]
    log = run_magic("\n".join(tcl), out, log=os.path.join(out, "magic.log"))
    print([l for l in log.splitlines() if l.startswith("DRCCOUNT")][-1],
          f"  size {info['width']:.1f} x {info['height']:.1f} um")
    shutil.copy(os.path.join(ROOT, "spice", "comparator.spice"), os.path.join(out, "comparator.ref.spice"))
    setup = f"{PDK}/libs.tech/netgen/sky130A_setup.tcl"
    subprocess.run(["netgen", "-batch", "lvs", "comparator.lay.spice comparator",
                    "comparator.ref.spice comparator", setup, "lvs.txt"],
                   capture_output=True, text=True, cwd=out)
    res = open(os.path.join(out, "lvs.txt")).read()
    print("LVS:", "MATCH" if "Circuits match uniquely" in res and "do not match" not in res else "MISMATCH")


if __name__ == "__main__":
    main()
