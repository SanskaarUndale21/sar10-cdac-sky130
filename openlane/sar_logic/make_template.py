#!/usr/bin/env python3
"""
Write pin_template.def for the SAR controller so that its north-edge pins sit
directly under the CDAC switch-gate pins (and under the top-level risers for
the TG / comparator signals).  OpenLane applies it with FP_DEF_TEMPLATE.

Global floorplan (um): CDAC origin (0, 0); controller die origin (OX, OY).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "layout"))
from maglib import read_ports  # noqa: E402

N = 10
W, H = 130.0, 70.0            # die size
OX, OY = -10.0, -82.0         # die origin in the top-level
TRACK0, TRACKP = 0.23, 0.46   # met2 vertical track grid
# top-level risers along the left side of the CDAC (global x)
# comparator signals take the risers nearest the CDAC; the one landing on the
# lower comparator lane (cmp_keep -> q) is the innermost, so neither horizontal
# hop to the comparator crosses another met3 riser
RISERS = {"cmp_keep": -4.0, "comp_clk": -5.0, "sn": -6.0, "sp": -7.0, "tn": -8.0, "tp": -9.0}


def snap_track(xl):
    return round((xl - TRACK0) / TRACKP) * TRACKP + TRACK0


def north_pins():
    """{pin: global x} for every north-edge pin."""
    ports = read_ports(os.path.join(ROOT, "layout", "cdac", "cdac.mag"))
    pins = {}
    for b in range(N):
        pins[f"rp_n[{b}]"] = ports[f"rp_b{b}"][0][1].cx
        pins[f"gn[{b}]"] = ports[f"gn_b{b}"][0][1].cx
    pins["gn_dum"] = ports["gn_dum"][0][1].cx
    pins.update(RISERS)
    return pins


def main():
    north = north_pins()
    south = ["clk", "rst_n", "start"] + [f"dout[{b}]" for b in range(N)] + ["eoc"]
    dirs = {p: "OUTPUT" for p in north}
    dirs["cmp_keep"] = "INPUT"
    for p in south:
        dirs[p] = "OUTPUT" if p.startswith(("dout", "eoc")) else "INPUT"
    lines = ["VERSION 5.8 ;", 'DIVIDERCHAR "/" ;', 'BUSBITCHARS "[]" ;', "DESIGN sar_logic ;",
             "UNITS DISTANCE MICRONS 1000 ;",
             f"DIEAREA ( 0 0 ) ( {int(W*1000)} {int(H*1000)} ) ;",
             f"PINS {len(north) + len(south)} ;"]
    used = set()
    placed = {}
    for p, xg in sorted(north.items(), key=lambda kv: kv[1]):
        xl = snap_track(xg - OX)
        assert xl not in used, p
        used.add(xl)
        placed[p] = xl + OX
        lines += [f"    - {p} + NET {p} + DIRECTION {dirs[p]} + USE SIGNAL",
                  "      + PORT",
                  "        + LAYER met2 ( -140 -2000 ) ( 140 2000 )",
                  f"        + PLACED ( {int(round(xl*1000))} {int(H*1000) - 2000} ) N ;"]
    step = (W - 10) / (len(south) - 1)
    for k, p in enumerate(south):
        xl = snap_track(5 + k * step)
        lines += [f"    - {p} + NET {p} + DIRECTION {dirs[p]} + USE SIGNAL",
                  "      + PORT",
                  "        + LAYER met2 ( -140 -2000 ) ( 140 2000 )",
                  f"        + PLACED ( {int(round(xl*1000))} 2000 ) N ;"]
    lines += ["END PINS", "END DESIGN", ""]
    open(os.path.join(HERE, "pin_template.def"), "w").write("\n".join(lines))
    worst = max(abs(placed[p] - north[p]) for p in north)
    print(f"pin_template.def: {len(north)} north + {len(south)} south pins; "
          f"max |pin - target| = {worst*1000:.0f} nm")


if __name__ == "__main__":
    main()
