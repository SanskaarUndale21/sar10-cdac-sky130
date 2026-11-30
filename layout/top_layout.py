#!/usr/bin/env python3
"""
Top-level integration of the 10-bit SAR ADC (sky130):

    cdac        layout/cdac/cdac.mag              (custom, origin at (0, 0))
    comparator  layout/comparator/comparator.mag  (custom, right of the top switch)
    sar_logic   openlane/sar_logic/.../sar_logic.mag (OpenLane, below the CDAC)

Routing (all coordinates in um, global):
  * switch gates   : controller north pins (met2) -> via2 -> short met3 jog ->
                     met3 straight up into the CDAC gate pins (pin template makes
                     the controller pins line up with the CDAC pins)
  * sn sp tn tp comp_clk cmp_keep : met3 risers at x = -4 ... -9 along the
                     left side of the CDAC
  * x  -> comparator inn : met4 riser from the top-plate bus
  * vcm-> comparator inp : met2 -> met3 riser -> met4 jog
  * vdd trunk (met4, x = -16) / vss trunk (met4, right side), digital power
    straps reached through met5
"""
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "openlane", "sar_logic"))
from maglib import Layout, Rect, run_magic, read_ports, read_bbox, PDK   # noqa: E402
import make_template as T                                               # noqa: E402

RUN = os.path.join(ROOT, "openlane", "sar_logic", "final")    # = runs/run2/results/final (copied)
CMP_X, CMP_Y = 32.0, 194.0          # comparator origin
SAR_X, SAR_Y = T.OX, T.OY           # controller die origin
VDD_X = -16.0                       # vdd trunk (met4)
VSS_X = 172.0                       # vss trunk (met4)
PIN_W = -25.0                       # west edge for vin / vref pins


def def_pins(defpath):
    """Signal pins of the OpenLane DEF: {name: (x, y)} in local um."""
    pins, cur = {}, None
    txt = open(defpath).read()
    sec = txt[txt.index("\nPINS"):txt.index("END PINS")]
    for blk in re.split(r"\n\s*- ", sec)[1:]:
        m = re.search(r"PLACED \( (-?\d+) (-?\d+) \)", blk)
        if m:
            pins[blk.split()[0]] = (int(m.group(1)) / 1000, int(m.group(2)) / 1000)
    straps = {}
    for net in ("VPWR", "VGND"):
        m = re.search(rf"- {net} \+ NET.*?;\n", sec, re.S)
        blk = m.group(0)
        fx, fy = map(int, re.search(r"FIXED \( (-?\d+) (-?\d+) \)", blk).groups())
        straps[net] = []
        for lm in re.finditer(r"LAYER met5 \( (-?\d+) (-?\d+) \) \( (-?\d+) (-?\d+) \)", blk):
            x0, y0, x1, y1 = map(int, lm.groups())
            straps[net].append(Rect((fx + x0) / 1000, (fy + y0) / 1000, (fx + x1) / 1000, (fy + y1) / 1000))
    return pins, straps


def via4(L, x, y):
    L.rect("metal4", x - 0.8, y - 0.8, x + 0.8, y + 0.8)
    L.rect("metal5", x - 0.8, y - 0.8, x + 0.8, y + 0.8)
    L.rect("via4", x - 0.59, y - 0.59, x + 0.59, y + 0.59)


def build():
    L = Layout("sar_adc")
    cdac_mag = os.path.join(HERE, "cdac", "cdac.mag")
    cmp_mag = os.path.join(HERE, "comparator", "comparator.mag")
    cp = read_ports(cdac_mag)
    kp = read_ports(cmp_mag)
    pins, straps = def_pins(os.path.join(RUN, "def", "sar_logic.def"))
    straps = {k: [r.moved(SAR_X, SAR_Y) for r in v] for k, v in straps.items()}   # local -> global
    ctop = SAR_Y + T.H                 # controller north edge

    L.place("cdac", "Xcdac", 0, 0)
    L.place("comparator", "Xcmp", CMP_X, CMP_Y)
    L.place("sar_logic", "Xsar", SAR_X, SAR_Y)

    def cpin(name, k=0):
        return cp[name][k][1]

    def kpin(name):
        r = kp[name][0][1]
        return r.moved(CMP_X, CMP_Y)

    def spin(name):
        x, y = pins[name]
        return SAR_X + x, SAR_Y + y

    # ---- 1. switch gates: controller north pins -> CDAC bottom pins -------
    jog_y = ctop + 4.0
    targets = {}
    for b in range(10):
        targets[f"rp_n[{b}]"] = cpin(f"rp_b{b}").cx
        targets[f"gn[{b}]"] = cpin(f"gn_b{b}").cx
    targets["gn_dum"] = cpin("gn_dum").cx
    for p, xc in targets.items():
        xd, _ = spin(p)
        L.rect("metal2", xd - 0.14, ctop - 0.5, xd + 0.14, jog_y + 0.2)
        L.via2(xd, jog_y)
        L.rect("metal3", min(xd, xc) - 0.2, jog_y - 0.2, max(xd, xc) + 0.2, jog_y + 0.2)
        L.rect("metal3", xc - 0.3, jog_y - 0.2, xc + 0.3, 0.6)

    # ---- 2. left risers --------------------------------------------------
    def riser(p, xr, y_top):
        xd, _ = spin(p)
        L.rect("metal2", xd - 0.14, ctop - 0.5, xd + 0.14, jog_y + 0.2)
        L.via2(xd, jog_y)
        L.rect("metal3", min(xd, xr) - 0.2, jog_y - 0.2, max(xd, xr) + 0.2, jog_y + 0.2)
        L.rect("metal3", xr - 0.2, jog_y - 0.2, xr + 0.2, y_top + 0.2)

    def to_met1_rail(p, xr, rail):
        """riser -> staircase down to met1 -> met1 east to the CDAC rail end."""
        y = rail.cy
        riser(p, xr, y)
        L.via_stack(xr - 0.5, y, 1, 3, step=0.5)          # via1 at xr-0.5, via2 at xr
        L.rect("metal1", xr - 0.7, rail.y0, rail.x1, rail.y1)
        L.rect("metal1", xr - 0.7, y - 0.2, xr - 0.3, y + 0.2)

    to_met1_rail("sn", T.RISERS["sn"], cpin("sn"))
    to_met1_rail("sp", T.RISERS["sp"], cpin("sp"))
    to_met1_rail("tn", T.RISERS["tn"], cpin("tn"))
    to_met1_rail("tp", T.RISERS["tp"], cpin("tp"))
    # comparator clock / decision: riser -> met3 east -> via3 -> comparator lane
    # (the inner riser must serve the lower lane, see make_template.RISERS)
    assert (kpin("q").cy < kpin("clk").cy) == (T.RISERS["cmp_keep"] > T.RISERS["comp_clk"])
    for p, lane in (("comp_clk", "clk"), ("cmp_keep", "q")):
        r = kpin(lane)
        xr = T.RISERS[p]
        riser(p, xr, r.cy)
        L.rect("metal3", xr - 0.2, r.cy - 0.2, CMP_X - 0.6, r.cy + 0.2)
        L.via3(CMP_X - 0.6, r.cy)
        L.rect("metal4", CMP_X - 0.9, r.y0, CMP_X + 0.3, r.y1)

    # ---- 3. x -> comparator inn ; vcm -> comparator inp --------------------
    xbar = cpin("x")                                   # met4, left end of the top-plate bus
    inn = kpin("inn")
    xi = CMP_X - 3.0                                   # x: met4 riser from the top-plate bus
    L.rect("metal4", xi - 0.2, xbar.y0, xi + 0.2, inn.y1)
    L.rect("metal4", xi - 0.2, inn.y0, CMP_X + 0.3, inn.y1)
    vcm = cpin("vcm")                                  # met2, east end of the top switch
    inp = kpin("inp")
    xv = CMP_X - 2.0                                   # vcm: its own met4 column
    L.rect("metal2", vcm.x0, vcm.y0, xv - 0.3, vcm.y1)
    L.via_stack(xv - 0.5, vcm.cy, 2, 4, step=0.5)      # via2 at xv-0.5, via3 at xv
    L.rect("metal4", xv - 0.2, vcm.cy - 0.3, xv + 0.2, inp.y1)
    L.rect("metal4", xv - 0.2, inp.y0, CMP_X + 0.3, inp.y1)
    L.label("vcm", "metal4", Rect(xv - 0.2, vcm.cy + 1.0, xv + 0.2, vcm.cy + 1.6))
    for lane, other in (("clk", "q"), ("q", "clk")):
        assert abs(kpin(lane).cy - inp.cy) > 0.85 and abs(kpin(lane).cy - inn.cy) > 0.85

    # ---- 4. power ------------------------------------------------------------
    y_bot = SAR_Y + 2.0
    vdd_top = kpin("vdd").y1
    L.rect("metal4", VDD_X - 0.5, y_bot, VDD_X + 0.5, vdd_top)
    for r in cp["vdd"]:                               # bank n-tap rail, top-switch n-tap rail
        rr = r[1]
        L.rect("metal1", VDD_X - 1.2, rr.y0, rr.x1, rr.y1)
        L.via_stack(VDD_X - 1.0, rr.cy, 1, 4, step=0.5)
    L.rect("metal4", VDD_X, kpin("vdd").y0, CMP_X + 0.3, kpin("vdd").y1)
    vss_lane = kpin("vss")
    cmp_w = read_bbox(cmp_mag).x1
    L.rect("metal4", VSS_X - 0.5, y_bot, VSS_X + 0.5, vss_lane.y1)
    L.rect("metal4", CMP_X + cmp_w - 1.0, vss_lane.y0, VSS_X, vss_lane.y1)
    vb = cp["vss"][0][1]                              # bank vss riser (met3)
    L.rect("metal3", vb.x0, vb.y0, VSS_X, vb.y1)
    L.via3(VSS_X, vb.cy)
    # top-switch p-tap rail <-> comparator p-tap rail (both met1 at y ~ 194.7)
    L.rect("metal1", 26.5, CMP_Y + 0.6 - 0.2, CMP_X + 1.0, CMP_Y + 0.6 + 0.2)
    # controller power straps (met5) -> trunks
    for net, xt in (("VPWR", VDD_X), ("VGND", VSS_X)):
        for s in straps[net]:
            x0, x1 = (xt - 0.8, s.x0 + 1.0) if net == "VPWR" else (s.x1 - 1.0, xt + 0.8)
            L.rect("metal5", x0, s.y0, x1, s.y1)
            via4(L, xt, s.cy)
    L.label("vdd", "metal4", Rect(VDD_X - 0.5, y_bot, VDD_X + 0.5, y_bot + 1.0))
    L.label("vss", "metal4", Rect(VSS_X - 0.5, y_bot, VSS_X + 0.5, y_bot + 1.0))

    # ---- 5. external analog pins (west edge) ------------------------------
    for name in ("vin", "vref"):
        r = cpin(name)
        L.rect("metal2", PIN_W, r.y0, r.x1, r.y1)
        L.label(name, "metal2", Rect(PIN_W, r.y0, PIN_W + 0.6, r.y1))
    # ---- 6. controller south pins -> top-level labels --------------------
    for p in ["clk", "rst_n", "start", "eoc"] + [f"dout[{b}]" for b in range(10)]:
        x, y = spin(p)
        r = Rect(x - 0.14, SAR_Y, x + 0.14, SAR_Y + 1.0)
        L.paint("metal2", r)
        L.label(p, "metal2", r)
    return L


def reference_netlist(outdir):
    """sar_adc reference: CDAC + comparator SPICE, controller gate-level Verilog."""
    sys.path.insert(0, os.path.join(ROOT, "spice"))
    import gen_cdac
    cdac_txt, cdac_ports = gen_cdac.cdac_subckt()
    open(os.path.join(outdir, "cdac.spice"), "w").write(cdac_txt)
    shutil.copy(os.path.join(ROOT, "spice", "comparator.spice"), outdir)
    gl = os.path.join(RUN, "verilog", "gl", "sar_logic.v")
    shutil.copy(gl, os.path.join(outdir, "sar_logic.gl.v"))
    hdr = open(gl).read()
    hdr = hdr[hdr.index("module sar_logic"):hdr.index(");")]
    sar_ports = re.findall(r"(\w+)", hdr.split("(", 1)[1])
    # expand buses in declaration order
    body = open(gl).read()
    order = []
    for p in sar_ports:
        m = re.search(rf"(input|output|inout)\s+(\[(\d+):(\d+)\]\s+)?{p}\s*;", body)
        if m and m.group(2):
            hi, lo = int(m.group(3)), int(m.group(4))
            rng = range(hi, lo - 1, -1) if hi >= lo else range(hi, lo + 1)
            order += [f"{p}[{i}]" for i in rng]
        else:
            order.append(p)
    conn = {"VPWR": "vdd", "VGND": "vss", "cmp_keep": "cmp_keep"}
    for b in range(10):
        conn[f"rp_n[{b}]"] = f"rp_b{b}"
        conn[f"gn[{b}]"] = f"gn_b{b}"
    top_ports = (["vin", "vref", "vcm", "vdd", "vss", "clk", "rst_n", "start", "eoc"]
                 + [f"dout[{b}]" for b in range(10)])
    lines = [".subckt sar_adc " + " ".join(top_ports),
             "Xcdac " + " ".join(cdac_ports) + " cdac",
             "Xcmp vcm x comp_clk cmp_keep qb vdd vss comparator",
             "Xsar " + " ".join(conn.get(p, p) for p in order) + " sar_logic",
             ".ends sar_adc"]
    open(os.path.join(outdir, "sar_adc.top.spice"), "w").write("\n".join(lines) + "\n")
    stdcells = f"{PDK}/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice"
    script = f"""
set ref [readnet spice {stdcells}]
readnet spice cdac.spice $ref
readnet spice comparator.spice $ref
readnet verilog sar_logic.gl.v $ref
readnet spice sar_adc.top.spice $ref
set lay [readnet spice sar_adc.lay.spice]
lvs "$lay sar_adc" "$ref sar_adc" {PDK}/libs.tech/netgen/sky130A_setup.tcl lvs.txt
"""
    open(os.path.join(outdir, "lvs.tcl"), "w").write(script)


def main():
    out = os.path.join(HERE, "top")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    L = build()
    paths = [os.path.join(HERE, "cdac"), os.path.join(HERE, "comparator"),
             os.path.join(HERE, "devlib"), os.path.join(RUN, "mag")]
    tcl = [f"addpath {p}" for p in paths] + [L.tcl(out), "load sar_adc"]
    for i, (name, layer, r) in enumerate(L.ports, start=1):
        tcl.append(f"box {r.x0}um {r.y0}um {r.x1}um {r.y1}um; select area label; catch {{port make {i}}}")
    tcl += ["select top cell", "save sar_adc",
            "drc style drc(full)", "drc check", "drc catchup",
            "puts \"DRCCOUNT [drc list count total]\"",
            "set f [open drc.txt w]",
            "foreach {msg boxes} [drc listall why] { puts $f \"$msg  ([llength $boxes])\"; "
            "foreach b [lrange $boxes 0 4] { puts $f \"    $b\" } }",
            "close $f",
            "extract do local", "extract no capacitance", "extract all",
            "ext2spice lvs", "ext2spice -o sar_adc.lay.spice",
            "gds write sar_adc.gds"]
    log = run_magic("\n".join(tcl), out, log=os.path.join(out, "magic.log"), timeout=7200)
    print([l for l in log.splitlines() if l.startswith("DRCCOUNT")][-1:])
    bb = read_bbox(os.path.join(out, "sar_adc.mag"))
    print(f"die (bbox of top-level paint) ~ {bb}")
    reference_netlist(out)
    subprocess.run(["netgen", "-batch", "source", "lvs.tcl"], capture_output=True, text=True, cwd=out)
    res = open(os.path.join(out, "lvs.txt")).read()
    print("LVS:", "MATCH" if "Circuits match uniquely" in res.split("Subcircuit summary")[-1]
          and "do not match" not in res else "MISMATCH (see layout/top/lvs.txt)")


if __name__ == "__main__":
    main()
