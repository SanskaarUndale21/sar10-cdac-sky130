#!/usr/bin/env python3
"""
Layout generator for the 10-bit binary-weighted CDAC (sky130, Magic).

Floorplan (y grows upward)

     +------------------------------------------------------------+
     |  top-plate TG switch (x <-> vcm)                            |
     |  ================= met4 top-plate bus  (x) ================ |
     |  E |b9|b8|b9|b7| ... |b5|M|  |b9|b8| ...           |E      |  32 x 32 unit MIM
     |  E |  |  |  |  |     |  | |ll|  |  |               |E      |  caps, column-wise
     |  ...  met3 bottom-plate strips, met4 top-plate strips  ...  |  common centroid
     |  ================= 11 met1 bottom-plate buses ============= |
     |  [GN row  ] gn_b*   nfet -> vss      (per-bit gate)         |
     |  [RP row  ] rp_b*   pfet -> vref     (per-bit gate)         |  switch bank:
     |  [SP row  ] sp      pfet -> vin      (Vin TG, shared gate)  |  one slice / bit
     |  [SN row  ] sn      nfet -> vin                             |
     +------------------------------------------------------------+
        rp_b*/gn_b* pins on the bottom edge

  E  = edge dummy column (both plates VSS)
  M  = mixed column: b4(16) b3(8) b2(4) b1(2) b0(1) dum(1) segments;
       the upper segments leave through met2 lines (ll) in the gap.
"""
import argparse
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "spice"))
from maglib import Layout, Rect, Device, generate_devices, run_magic, PDK  # noqa: E402

NB = 10
ROWS = 32
# ---- array geometry (um) ---------------------------------------------------
CAP = 3.0            # MIM unit (capm) side
ENC3 = 0.3           # met3 enclosure of capm
STRIP = CAP + 2 * ENC3
GAP = 1.2            # gap between column strips (capm.2b: bottom plates >= 1.2 um)
PITCH_X = STRIP + GAP
PITCH_Y = 4.6        # row pitch: capm gap 1.6 -> segment bottom plates 1.2 apart
ENC3Y = 0.2          # met3 enclosure of capm in y
CC_IN = 0.2          # mimcapcontact inset in capm
NLINES = 5           # mixed-column escape lines: b3 b2 b1 b0 dum
LINE_W, LINE_P = 0.4, 0.8
MIX_GAP = 0.4 + NLINES * LINE_P + 1.2   # last tab -> next strip >= 1.2 um
# ---- switch sizing (must match spice/gen_cdac.py) ---------------------------
WN, WP = 2, 4


def nf_of(units):
    return max(1, units // 32)


UNITS = {f"b{b}": 2 ** b for b in range(NB)}
UNITS["dum"] = 1
BOT = [f"b{b}" for b in range(NB - 1, -1, -1)] + ["dum"]      # bus order, top -> bottom


def column_order():
    """32 active columns, symmetric (pairwise) about the array centre."""
    seq = ["b9", "b8", "b9", "b7", "b9", "b8", "b9", "b6",
           "b9", "b8", "b9", "b7", "b9", "b8", "b9"]
    pos = [None] * 32
    pos[15], pos[16] = "b5", "M"
    for q, b in enumerate(seq, start=1):
        pos[15 - q] = pos[16 + q] = b
    return pos


MIXED = [("b4", 16), ("b3", 8), ("b2", 4), ("b1", 2), ("b0", 1), ("dum", 1)]   # bottom -> top


class CDACLayout:
    def __init__(self, libdir):
        self.L = Layout("cdac")
        self.libdir = libdir
        self.devs = {}

    # ------------------------------------------------------------------
    def make_devices(self):
        need = set()
        for name, u in UNITS.items():
            need.add(("n", WN, nf_of(u)))
            need.add(("p", WP, nf_of(u)))
        need.add(("n", WN, 8))
        need.add(("p", WP, 8))
        devs = [Device(k, w, nf) for k, w, nf in sorted(need)]
        generate_devices(devs, self.libdir)
        self.devs = {(d.kind, d.nf): d for d in devs}

    # ------------------------------------------------------------------
    # geometry helpers
    def tap_row(self, kind, x0, x1, yc, net):
        """Substrate (p) or well (n) tap strip with li + met1 rail."""
        L = self.L
        diff, cont = ("psubdiff", "psubdiffcont") if kind == "p" else ("nsubdiff", "nsubdiffcont")
        L.rect(diff, x0, yc - 0.3, x1, yc + 0.3)
        L.rect(cont, x0 + 0.3, yc - 0.085, x1 - 0.3, yc + 0.085)
        L.rect("locali", x0 + 0.2, yc - 0.165, x1 - 0.2, yc + 0.165)
        L.rect("viali", x0 + 0.3, yc - 0.085, x1 - 0.3, yc + 0.085)
        r = L.rect("metal1", x0 + 0.2, yc - 0.2, x1 - 0.2, yc + 0.2)
        return r

    def device_row(self, kind, slices, yc, a_net_rail, gate_mode, rail_x0, rail_x1):
        """Place one device per slice at row centre yc.
        slices: list of dict(name, xc, x0, x1) ; the device nf comes from the slice.
        gate_mode: 'left' / 'right' -> per-bit gate brought to a met3 track at the
                   slice edge; 'shared' -> top gate bars joined into a row rail.
        Returns dict name -> (b_bar_y, gate_track_x)."""
        L = self.L
        info = {}
        w = WN if kind == "n" else WP
        ya, yb = (0.5, -0.5) if kind == "n" else (1.0, -1.0)
        # A (rail) bar: continuous met2 rail across the whole row
        L.rect("metal2", rail_x0, yc + ya - 0.2, rail_x1, yc + ya + 0.2)
        shared_top = None
        for s in slices:
            if s.get(f"skip_{kind}{gate_mode}"):
                continue
            d = self.devs[(kind, s["nf"])]
            xc = s["xc"]
            L.place(d.defname, f"M{kind}{gate_mode}_{s['name']}", xc, yc)
            sd = [q.moved(xc, yc) for q in d.sd]
            gt = [q.moved(xc, yc) for q in d.gates_top]
            gb = [q.moved(xc, yc) for q in d.gates_bot]
            # S/D straps: even stripes -> A rail, odd stripes -> B bar
            for i, q in enumerate(sd):
                y = yc + (ya if i % 2 == 0 else yb)
                L.via1(q.cx, y)
            odd = [q for i, q in enumerate(sd) if i % 2 == 1]
            bx0 = min(min(q.cx for q in odd) - 0.2, xc - 0.3)
            bx1 = max(max(q.cx for q in odd) + 0.2, xc + 0.3)
            L.rect("metal2", bx0, yc + yb - 0.2, bx1, yc + yb + 0.2)
            # gate straps
            ty0, ty1 = gt[0].y0, gt[0].y1
            by0, by1 = gb[0].y0, gb[0].y1
            if gate_mode in ("left", "right"):
                tx = s["x0"] + 0.6 if gate_mode == "left" else s["x1"] - 0.6
                xs = [q.x0 for q in gt + gb] + [q.x1 for q in gt + gb] + [tx - 0.2, tx + 0.2]
                L.rect("metal1", min(xs), ty0, max(xs), ty1)
                L.rect("metal1", min(xs), by0, max(xs), by1)
                L.rect("metal1", tx - 0.2, by0, tx + 0.2, ty1)
                gy = (by0 + by1) / 2
                L.rect("metal1", tx - 0.2, gy - 0.2, tx + 0.2, gy + 0.2)
                top_x = L.via_stack(tx, gy, 1, 3, step=0.5 if gate_mode == "left" else -0.5)
                info[s["name"]] = (yc + yb, top_x, gy)
            else:  # shared gate rail on the top bars; join bottom pads on the left
                jx = sd[0].x0 - 0.45
                L.rect("metal1", rail_x0, ty0, rail_x1, ty1) if shared_top is None else None
                shared_top = True
                L.rect("metal1", min(q.x0 for q in gb + [Rect(jx - 0.2, 0, jx, 0)]), by0,
                       max(q.x1 for q in gb), by1)
                L.rect("metal1", jx - 0.2, by0, jx + 0.2, ty1)
                info[s["name"]] = (yc + yb, None, None)
        return info

    def strip_to_bus(self, xc0, yb):
        """met3 column strip -> met1 bus at yb: via2 array (left half),
        via1 array (right half), joined by a met2 plate."""
        L = self.L
        L.rect("metal2", xc0 + 0.2, yb - 0.3, xc0 + STRIP - 0.2, yb + 0.3)
        L.via_array(2, Rect(xc0 + 0.2, yb - 0.25, xc0 + STRIP / 2 - 0.2, yb + 0.25))
        L.via_array(1, Rect(xc0 + STRIP / 2 + 0.2, yb - 0.25, xc0 + STRIP - 0.2, yb + 0.25))

    # ------------------------------------------------------------------
    def build(self):
        L = self.L
        order = column_order()
        # ---- column x positions -------------------------------------------
        xcol = {}
        x = 0.0
        cols = ["E0"] + order + ["E1"]
        for i, c in enumerate(cols):
            xcol[i] = x
            x += PITCH_X + (MIX_GAP - GAP if c == "M" else 0.0)
        width = x - GAP
        mix_i = cols.index("M")
        # gap centres usable for slice spines (not the mixed gap, not next to edges)
        gaps = [xcol[i] + STRIP + GAP / 2 for i in range(1, len(cols) - 2) if cols[i] != "M"]

        # ---- switch bank rows (y) -----------------------------------------
        y_pt3, y_sn = 1.0, 3.34
        y_pt2, y_sp = 5.68, 9.48
        y_nt, y_rp = 12.88, 16.28
        y_pt1, y_gn = 20.08, 22.42
        y_pt0 = 24.76
        bus_y = {b: 27.2 + 1.4 * k for k, b in enumerate(reversed(BOT))}   # dum lowest
        y0 = 27.2 + 1.4 * len(BOT) + 1.2                                   # array bottom
        y_top = y0 + ROWS * PITCH_Y                                        # array top
        self.geom = dict(width=width, y0=y0, y_top=y_top)

        # ---- slices --------------------------------------------------------
        slices, last = [], -1e9
        for name in BOT:
            nf = nf_of(UNITS[name])
            dw = max(self.devs[("n", nf)].bbox.x1 - self.devs[("n", nf)].bbox.x0,
                     self.devs[("p", nf)].bbox.x1 - self.devs[("p", nf)].bbox.x0)
            half = dw / 2 + 1.6
            gx = next(g for g in gaps if g - half >= last + 0.6)
            slices.append(dict(name=name, nf=nf, xc=gx, x0=gx - half, x1=gx + half))
            last = gx + half
        slices[-1]["skip_pright"] = True        # dummy: no VREF pmos
        rx0, rx1 = -2.0, width + 2.0

        # taps + nwell
        for yt in (y_pt3, y_pt2, y_pt1, y_pt0):
            self.tap_row("p", rx0, rx1, yt, "vss")
        self.tap_row("n", rx0, rx1, y_nt, "vdd")
        L.rect("nwell", rx0 - 0.5, y_sp - 2.5, rx1 + 0.5, y_rp + 2.5)

        sn = self.device_row("n", slices, y_sn, "vin", "shared", rx0, rx1)
        sp = self.device_row("p", slices, y_sp, "vin", "shared", rx0, rx1)
        rp = self.device_row("p", slices, y_rp, "vref", "right", rx0, rx1)
        gn = self.device_row("n", slices, y_gn, "vss", "left", rx0, rx1)

        # per-slice spine (met3) joining the four B bars, up to the bank top,
        # then met2 through the bus region to the slice's own bus
        for s in slices:
            xc = s["xc"]
            ys = [sn[s["name"]][0], sp[s["name"]][0], gn[s["name"]][0]]
            if s["name"] in rp:
                ys.append(rp[s["name"]][0])
            for y in ys:
                L.via2(xc, y)
            L.rect("metal3", xc - 0.3, min(ys) - 0.3, xc + 0.3, y_pt0 + 1.0)
            L.via2(xc, y_pt0 + 0.8)
            yb = bus_y[s["name"]]
            L.rect("metal2", xc - 0.2, y_pt0 + 0.6, xc + 0.2, yb + 0.2)
            L.via1(xc, yb)
        # per-bit gate tracks (met3) down to the bottom edge -> pins
        for s in slices:
            for info, pin in ((gn, "gn_"), (rp, "rp_")):
                if s["name"] not in info:
                    continue
                tx, gy = info[s["name"]][1], info[s["name"]][2]
                L.rect("metal3", tx - 0.3, 0.0, tx + 0.3, gy + 0.3)
                L.label(pin + s["name"], "metal3", Rect(tx - 0.3, 0.0, tx + 0.3, 0.6))

        # ---- rails & pins on the bank edges --------------------------------
        # vin: join SN and SP A rails (met2) at the left edge
        L.rect("metal2", rx0, y_sn + 0.5 - 0.2, rx0 + 0.6, y_sp + 1.0 + 0.2)
        L.label("vin", "metal2", Rect(rx0, y_sn + 0.3, rx0 + 0.6, y_sn + 0.7))
        L.label("vref", "metal2", Rect(rx0, y_rp + 0.8, rx0 + 0.6, y_rp + 1.2))
        L.label("sn", "metal1", Rect(rx0, y_sn + 1.16, rx0 + 0.6, y_sn + 1.39))
        L.label("sp", "metal1", Rect(rx0, y_sp + 2.205, rx0 + 0.6, y_sp + 2.435))
        # vss: GN A rail (met2) + all p-tap rails joined by a met3 riser on the right
        xr = rx1 - 0.5
        for y in (y_pt3, y_pt2, y_pt1, y_pt0):
            L.via_stack(xr - 0.5, y, 1, 3)
        L.via2(xr, y_gn + 0.5)
        L.rect("metal3", xr - 0.3, y_pt3 - 0.3, xr + 0.3, y_pt0 + 0.3)
        L.label("vss", "metal3", Rect(xr - 0.3, y_pt3 - 0.3, xr + 0.3, y_pt3 + 0.3))
        L.label("vdd", "metal1", Rect(rx0 + 0.2, y_nt - 0.2, rx0 + 0.8, y_nt + 0.2))

        # ---- bottom-plate buses (met1) -------------------------------------
        for b, yb in bus_y.items():
            L.rect("metal1", 0.0, yb - 0.4, width, yb + 0.4)
            # name the bottom-plate nets (non-port) -> readable extraction / probes
            L.label(f"bot_{b}", "metal1", Rect(width - 1.0, yb - 0.4, width, yb + 0.4), port=False)

        # ---- capacitor array -------------------------------------------------
        deferred = []

        def unit(xc0, r):
            """capm + contact for row r of the column whose strip starts at xc0.
            Painted LAST: painting metal4 over a mimcapcontact in Magic turns
            the contact into plain metal4 (the capm would become a ring)."""
            cy0 = y0 + r * PITCH_Y + 0.8
            deferred.append(Rect(xc0 + ENC3, cy0, xc0 + ENC3 + CAP, cy0 + CAP))

        m4x0 = lambda xc0: xc0 + ENC3 + CC_IN - 0.005          # noqa: E731
        m4x1 = lambda xc0: xc0 + ENC3 + CAP - CC_IN + 0.005    # noqa: E731
        m4_top = y_top + 0.5
        for i, c in enumerate(cols):
            xc0 = xcol[i]
            for r in range(ROWS):
                unit(xc0, r)
            if c in ("E0", "E1"):
                # edge dummy: both plates to VSS -> met3 strip down to the p-tap0 rail
                L.rect("metal3", xc0, y_pt0 - 0.3, xc0 + STRIP, y_top - PITCH_Y + 0.8 + CAP + ENC3Y)
                L.rect("metal4", m4x0(xc0), y0 + 0.8 + CC_IN - 0.005, m4x1(xc0), y_top - PITCH_Y + 0.8 + CAP - CC_IN + 0.005)
                L.rect("metal4", m4x0(xc0), y0 - 1.0, m4x1(xc0), y0 + 1.5)
                L.via3(xc0 + STRIP / 2, y0 - 0.6)
                self.strip_to_bus(xc0, y_pt0)
                continue
            # active column: met4 top-plate strip up to the x bus
            L.rect("metal4", m4x0(xc0), y0 + 0.8 + CC_IN - 0.005, m4x1(xc0), m4_top)
            if c != "M":
                yb = bus_y[c]
                L.rect("metal3", xc0, yb - 0.4, xc0 + STRIP, y_top - PITCH_Y + 0.8 + CAP + ENC3Y)
                self.strip_to_bus(xc0, yb)
            else:
                r0 = 0
                for k, (b, n) in enumerate(MIXED):
                    r1 = r0 + n - 1
                    ylo = y0 + r0 * PITCH_Y + 0.8 - ENC3Y
                    yhi = y0 + r1 * PITCH_Y + 0.8 + CAP + ENC3Y
                    if k == 0:           # b4 segment leaves downward like a full column
                        yb = bus_y[b]
                        L.rect("metal3", xc0, yb - 0.4, xc0 + STRIP, yhi)
                        self.strip_to_bus(xc0, yb)
                    else:
                        L.rect("metal3", xc0, ylo, xc0 + STRIP, yhi)
                        lx = xc0 + STRIP + 0.4 + (k - 1) * LINE_P + LINE_W / 2
                        ty = y0 + r0 * PITCH_Y + 0.8 + CAP / 2
                        L.rect("metal3", xc0 + STRIP - 0.1, ty - 0.5, lx + 0.2, ty + 0.5)
                        L.via2(lx, ty)
                        yb = bus_y[b]
                        L.rect("metal2", lx - LINE_W / 2, yb - 0.2, lx + LINE_W / 2, ty + 0.2)
                        L.via1(lx, yb)
                    r0 = r1 + 1
        for r in deferred:
            L.paint("mimcap", r)
            L.paint("mimcapcontact", Rect(r.x0 + CC_IN, r.y0 + CC_IN, r.x1 - CC_IN, r.y1 - CC_IN))
        # top-plate bus (met4)
        xa0 = m4x0(xcol[1])
        xa1 = m4x1(xcol[len(cols) - 2])
        L.rect("metal4", xa0, m4_top, xa1, m4_top + 1.5)
        L.label("x", "metal4", Rect(xa0, m4_top, xa0 + 1.0, m4_top + 1.5))

        # ---- top-plate switch (x <-> vcm), above the x bus --------------------
        yt0 = m4_top + 3.0
        y_tpt0 = yt0 + 0.3
        y_tn = y_tpt0 + 0.3 + 0.6 + 1.44
        y_tpt1 = y_tn + 1.44 + 0.6 + 0.3
        y_tp = y_tpt1 + 0.3 + 1.0 + 2.5
        y_tnt = y_tp + 2.5 + 0.6 + 0.3
        tsl = [dict(name="top", nf=8, xc=xa0 + 12.0, x0=xa0 + 6.0, x1=xa0 + 18.0)]
        tx0, tx1 = xa0, xa0 + 22.0
        self.tap_row("p", tx0, tx1, y_tpt0, "vss")
        self.tap_row("p", tx0, tx1, y_tpt1, "vss")
        self.tap_row("n", tx0, tx1, y_tnt, "vdd")
        L.rect("nwell", tx0 - 0.5, y_tp - 2.5, tx1 + 0.5, y_tnt + 0.8)
        tn = self.device_row("n", tsl, y_tn, "vcm", "shared", tx0, tx1)
        tp = self.device_row("p", tsl, y_tp, "vcm", "shared", tx0, tx1)
        xc = tsl[0]["xc"]
        for y in (tn["top"][0], tp["top"][0]):
            L.via2(xc, y)
        L.rect("metal3", xc - 0.3, m4_top + 0.2, xc + 0.3, tp["top"][0] + 0.3)
        L.via_array(3, Rect(xc - 0.6, m4_top + 0.2, xc + 0.6, m4_top + 1.3))
        # vcm: join the two A rails at the right end of the switch
        L.rect("metal2", tx1 - 0.6, y_tn + 0.5 - 0.2, tx1, y_tp + 1.0 + 0.2)
        L.label("vcm", "metal2", Rect(tx1 - 0.6, y_tn + 0.3, tx1, y_tn + 0.7))
        L.label("tn", "metal1", Rect(tx0, y_tn + 1.16, tx0 + 0.6, y_tn + 1.39))
        L.label("tp", "metal1", Rect(tx0, y_tp + 2.205, tx0 + 0.6, y_tp + 2.435))
        # top-switch taps -> long met3 risers to the bank (vss right, vdd left)
        L.via_stack(tx1 - 2.0, y_tpt0, 1, 3)
        L.via_stack(tx1 - 2.0, y_tpt1, 1, 3)
        L.rect("metal3", tx1 - 1.8, y_tpt0 - 0.3, tx1 - 1.2, y_tpt1 + 0.3)
        L.label("vss", "metal3", Rect(tx1 - 1.8, y_tpt0 - 0.3, tx1 - 1.2, y_tpt0 + 0.3))
        L.label("vdd", "metal1", Rect(tx0 + 0.2, y_tnt - 0.2, tx0 + 0.8, y_tnt + 0.2))
        self.geom.update(top_switch=(tx0, tx1, y_tnt))

    # ------------------------------------------------------------------
    def write_and_check(self, outdir):
        # start from scratch: Magic would otherwise load (and paint over) the
        # cdac.mag left by a previous run
        shutil.rmtree(outdir, ignore_errors=True)
        os.makedirs(outdir, exist_ok=True)
        L = self.L
        tcl = [f"addpath {self.libdir}", L.tcl(outdir)]
        # ports: label under each box -> port
        tcl.append("load cdac")
        for i, (name, layer, r) in enumerate(L.ports, start=1):
            tcl.append(f"box {r.x0}um {r.y0}um {r.x1}um {r.y1}um; select area label; "
                       f"catch {{port make {i}}}")
        tcl += ["select top cell", "save cdac",
                "drc style drc(full)", "drc check", "drc catchup",
                "set n [drc list count total]", "puts \"DRCCOUNT $n\"",
                "set f [open drc.txt w]",
                "foreach {msg boxes} [drc listall why] { puts $f \"$msg  ([llength $boxes])\"; "
                "foreach b [lrange $boxes 0 4] { puts $f \"    $b\" } }",
                "close $f",
                "extract do local", "extract no capacitance", "extract all",
                "ext2spice lvs", "ext2spice -o cdac.lay.spice",
                "gds write cdac.gds"]
        open(os.path.join(outdir, "build.tcl"), "w").write("\n".join(tcl))
        out = run_magic("\n".join(tcl), outdir, log=os.path.join(outdir, "magic.log"), timeout=3600)
        drc = [l for l in out.splitlines() if l.startswith("DRCCOUNT")]
        return drc[-1] if drc else "DRCCOUNT ?"


def lvs(outdir):
    sys.path.insert(0, os.path.join(ROOT, "spice"))
    import gen_cdac
    ref = os.path.join(outdir, "cdac.ref.spice")
    txt, _ = gen_cdac.cdac_subckt()
    open(ref, "w").write(txt)
    setup = f"{PDK}/libs.tech/netgen/sky130A_setup.tcl"
    p = subprocess.run(["netgen", "-batch", "lvs", "cdac.lay.spice cdac", "cdac.ref.spice cdac",
                        setup, "lvs.txt"], capture_output=True, text=True, cwd=outdir)
    res = open(os.path.join(outdir, "lvs.txt")).read()
    ok = "Circuits match uniquely" in res and "Netlists do not match" not in res
    return ok, p.stdout[-1500:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "cdac"))
    a = ap.parse_args()
    lib = os.path.join(HERE, "devlib")
    c = CDACLayout(lib)
    c.make_devices()
    c.build()
    drc = c.write_and_check(a.out)
    print(drc, "->", os.path.join(a.out, "drc.txt"))
    print("geometry:", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in c.geom.items()})
    ok, tail = lvs(a.out)
    print("LVS:", "MATCH" if ok else "MISMATCH (see lvs.txt)")


if __name__ == "__main__":
    main()
