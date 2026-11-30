#!/usr/bin/env python3
"""
Parasitic extraction (C only) of the custom analog blocks with Magic.

Writes layout/pex/<cell>_pex.spice: the cell as laid out, including every
extracted coupling / area / fringe capacitance above CTHRESH.  The SPICE
testbenches use it in place of the schematic subcircuit (--pex).
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from maglib import run_magic   # noqa: E402

CTHRESH = 0.01   # fF


def extract(cell, srcdir, out):
    tcl = [f"addpath {srcdir}", f"addpath {os.path.join(HERE, 'devlib')}",
           f"load {cell}", "select top cell",
           "extract do local", "extract do capacitance", "extract do coupling",
           "extract all",
           "ext2spice hierarchy on", "ext2spice scale off",
           f"ext2spice cthresh {CTHRESH}", "ext2spice rthresh 1000000",
           f"ext2spice -o {cell}_pex.spice"]
    log = run_magic("\n".join(tcl), out, log=os.path.join(out, f"{cell}_pex.log"))
    f = os.path.join(out, f"{cell}_pex.spice")
    txt = open(f).read()
    ncap = sum(1 for l in txt.splitlines() if l.startswith("C"))
    print(f"{cell}: {ncap} parasitic capacitors -> {f}")


def main():
    out = os.path.join(HERE, "pex")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    for cell in ("cdac", "comparator"):
        extract(cell, os.path.join(HERE, cell), out)


if __name__ == "__main__":
    main()
