"""
Tiny programmatic-layout layer on top of Magic (sky130A).

Geometry is expressed in microns.  A Layout collects Tcl commands that paint
rectangles, drop labels/ports, place sub-cells (incl. PDK device generators)
and is executed by Magic in batch mode.  Device geometry (S/D stripes, gate
pads) is read back from the generated .mag files so routing can be computed.
"""
import os
import re
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PDK = os.environ.get("PDK_ROOT", os.path.expanduser("~/pdk")) + "/sky130A"
MAGICRC = f"{PDK}/libs.tech/magic/sky130A.magicrc"
UNIT = 0.005          # magic internal unit (um)


def snap(v, g=0.005):
    return round(round(v / g) * g, 4)


class Rect:
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = (snap(min(x0, x1)), snap(min(y0, y1)),
                                              snap(max(x0, x1)), snap(max(y0, y1)))

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    def moved(self, dx, dy):
        return Rect(self.x0 + dx, self.y0 + dy, self.x1 + dx, self.y1 + dy)

    def __repr__(self):
        return f"Rect({self.x0},{self.y0},{self.x1},{self.y1})"


# --------------------------------------------------------------------------
def run_magic(tcl, cwd, log=None, timeout=1800):
    env = dict(os.environ, PDK_ROOT=os.path.dirname(PDK))
    p = subprocess.run(["magic", "-dnull", "-noconsole", "-rcfile", MAGICRC],
                       input=tcl + "\nquit -noprompt\n", capture_output=True, text=True,
                       cwd=cwd, timeout=timeout, env=env)
    out = p.stdout + p.stderr
    if log:
        open(log, "w").write(out)
    return out


# --------------------------------------------------------------------------
class Device:
    """A generated PDK device (Magic gencell) with parsed geometry, in the
    cell's own coordinates (generator cells are centred on the origin)."""

    def __init__(self, kind, w, nf, l=0.15):
        self.kind, self.w, self.nf, self.l = kind, w, nf, l
        self.key = f"{kind}_w{str(w).replace('.', 'p')}_nf{nf}"
        self.defname = None
        self.sd = []        # list of Rect: S/D met1 stripes, left -> right
        self.gates_top = []  # met1 gate pads above the device
        self.gates_bot = []
        self.bbox = None

    @property
    def model(self):
        return {"n": "sky130_fd_pr__nfet_01v8", "p": "sky130_fd_pr__pfet_01v8"}[self.kind]


def mag_unit(path):
    """Size of one .mag database unit in um: 10 nm lambda, divided by the
    'magscale a b' header if present (Magic writes 'magscale 1 2' only when
    the cell needs the finer 5 nm grid)."""
    for line in open(path):
        if line.startswith("magscale"):
            a, b = map(int, line.split()[1:3])
            return 0.01 * a / b
        if line.startswith("<<"):
            break
    return 0.01


def _parse_mag(path):
    rects, layer = {}, None
    u = mag_unit(path)
    for line in open(path):
        if line.startswith("<< "):
            layer = line.split()[1]
        elif line.startswith("rect ") and layer:
            x0, y0, x1, y1 = (int(v) * u for v in line.split()[1:5])
            rects.setdefault(layer, []).append(Rect(x0, y0, x1, y1))
    return rects


def _merge_vertical(rs):
    """Merge Magic's tile-split met1 rectangles into maximal shapes (union of
    touching tiles), returned as bounding boxes of connected groups."""
    groups = []
    for r in rs:
        merged = False
        for g in groups:
            if any(not (r.x1 < q.x0 or q.x1 < r.x0 or r.y1 < q.y0 or q.y1 < r.y0) for q in g):
                g.append(r)
                merged = True
                break
        if not merged:
            groups.append([r])
    # second pass to join groups linked through later tiles
    changed = True
    while changed:
        changed = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                if any(not (a.x1 < b.x0 or b.x1 < a.x0 or a.y1 < b.y0 or b.y1 < a.y0)
                       for a in groups[i] for b in groups[j]):
                    groups[i] += groups.pop(j)
                    changed = True
                    break
            if changed:
                break
    return [Rect(min(q.x0 for q in g), min(q.y0 for q in g),
                 max(q.x1 for q in g), max(q.y1 for q in g)) for g in groups]


def generate_devices(devs, libdir):
    """Generate all devices with the PDK generator (no guard ring; taps are
    drawn as shared rows) and fill in their geometry."""
    os.makedirs(libdir, exist_ok=True)
    tcl = ["load devgen_tmp"]
    for i, d in enumerate(devs):
        tcl += ["box 0 0 0 0",
                f"magic::gencell sky130::{d.model} d{i} w {d.w} l {d.l} nf {d.nf} guard 0",
                f"set def{i} [instance list celldef d{i}]",
                f"puts \"DEVDEF {i} $def{i}\""]
    for i, d in enumerate(devs):
        tcl += [f"load $def{i}", f"save $def{i}"]
    out = run_magic("\n".join(tcl), libdir, log=os.path.join(libdir, "devgen.log"))
    for m in re.finditer(r"^DEVDEF (\d+) (\S+)", out, re.M):
        devs[int(m.group(1))].defname = m.group(2)
    for d in devs:
        r = _parse_mag(os.path.join(libdir, d.defname + ".mag"))
        m1 = _merge_vertical(r.get("metal1", []))
        diff = r.get("ndiff" if d.kind == "n" else "pdiff", []) + r.get("ndiffc" if d.kind == "n" else "pdiffc", [])
        dy0 = min(q.y0 for q in diff)
        dy1 = max(q.y1 for q in diff)
        d.sd = sorted([q for q in m1 if q.y0 < 0 < q.y1], key=lambda q: q.cx)
        d.gates_top = sorted([q for q in m1 if q.y0 > dy1 - 0.05], key=lambda q: q.cx)
        d.gates_bot = sorted([q for q in m1 if q.y1 < dy0 + 0.05], key=lambda q: q.cx)
        allr = [q for k, v in r.items() if k != "checkpaint" for q in v]
        d.bbox = Rect(min(q.x0 for q in allr), min(q.y0 for q in allr),
                      max(q.x1 for q in allr), max(q.y1 for q in allr))
        assert len(d.sd) == d.nf + 1, (d.key, len(d.sd))
    return devs


# --------------------------------------------------------------------------
class Layout:
    def __init__(self, name):
        self.name = name
        self.cmds = []
        self.ports = []     # (name, layer, Rect)

    # ---- primitives --------------------------------------------------
    def paint(self, layer, r):
        self.cmds.append(f"box {r.x0}um {r.y0}um {r.x1}um {r.y1}um; paint {layer}")
        return r

    def rect(self, layer, x0, y0, x1, y1):
        return self.paint(layer, Rect(x0, y0, x1, y1))

    def label(self, text, layer, r, port=True):
        # braces: keep Tcl from treating bus indices like dout[3] as commands
        self.cmds.append(f"box {r.x0}um {r.y0}um {r.x1}um {r.y1}um; label {{{text}}} FreeSans 0.3 0 0 0 c {layer}")
        if port:
            self.ports.append((text, layer, r))

    def place(self, defname, inst, x, y):
        """Place cell `defname` with its own origin at (x, y)."""
        # getcell refpoints are plain numbers in the current snap units
        # (the build script uses 'snap internal' = 5 nm)
        ix, iy = int(round(x / UNIT)), int(round(y / UNIT))
        self.cmds.append(f"box 0 0 0 0; getcell {defname} child 0 0 parent {ix} {iy}")
        self.cmds.append(f"identify {inst}")

    # ---- vias (contact + enclosing metal pads, DRC-clean) -------------
    def via1(self, x, y):
        # pads 0.32 wide in x: fits between S/D stripes even at the 0.44 um
        # stripe pitch of single-finger devices (met1 spacing 0.14)
        self.rect("metal1", x - 0.16, y - 0.2, x + 0.16, y + 0.2)
        self.rect("metal2", x - 0.16, y - 0.2, x + 0.16, y + 0.2)
        self.rect("via1", x - 0.13, y - 0.13, x + 0.13, y + 0.13)

    def via2(self, x, y):
        self.rect("metal2", x - 0.2, y - 0.2, x + 0.2, y + 0.2)
        self.rect("metal3", x - 0.2, y - 0.2, x + 0.2, y + 0.2)
        self.rect("via2", x - 0.14, y - 0.14, x + 0.14, y + 0.14)

    def via3(self, x, y, hx=0.3, hy=0.3):
        # hx >= 0.2 (via3 0.32 + enclosure); keep hx*2*hy*2 >= 0.24 (met3 min area)
        self.rect("metal3", x - hx, y - hy, x + hx, y + hy)
        self.rect("metal4", x - hx, y - hy, x + hx, y + hy)
        self.rect("via3", x - 0.16, y - 0.16, x + 0.16, y + 0.16)

    def via_stack(self, x, y, lo, hi, step=0.5):
        """Staircase via stack from metal `lo` to metal `hi` (1..4).  Magic
        cannot put two contact types on the same spot of a shared plane, so
        each successive via is shifted by `step` in x and bridged with the
        intermediate metal.  Returns the x of the topmost via."""
        cx = x
        for k in range(lo, hi):
            {1: self.via1, 2: self.via2, 3: self.via3}[k](cx, y)
            if k + 1 < hi:
                mid = {1: "metal2", 2: "metal3"}[k]
                xa, xb = min(cx, cx + step), max(cx, cx + step)
                self.rect(mid, xa - 0.2, y - 0.2, xb + 0.2, y + 0.2)
                cx += step
        return cx

    def via_array(self, kind, r, pitch=None):
        """Fill rectangle r with a grid of vias of the given kind (1/2/3) and
        cover the landing pads with one merged rectangle on both metals."""
        pad = {1: 0.4, 2: 0.4, 3: 0.6}[kind]
        pitch = pitch or {1: 0.6, 2: 0.6, 3: 0.9}[kind]
        nx = max(1, int((r.x1 - r.x0 - pad) // pitch) + 1)
        ny = max(1, int((r.y1 - r.y0 - pad) // pitch) + 1)
        x0 = r.cx - (nx - 1) * pitch / 2
        y0 = r.cy - (ny - 1) * pitch / 2
        for i in range(nx):
            for j in range(ny):
                {1: self.via1, 2: self.via2, 3: self.via3}[kind](x0 + i * pitch, y0 + j * pitch)
        cov = Rect(x0 - pad / 2, y0 - pad / 2, x0 + (nx - 1) * pitch + pad / 2,
                   y0 + (ny - 1) * pitch + pad / 2)
        lo, hi = {1: ("metal1", "metal2"), 2: ("metal2", "metal3"), 3: ("metal3", "metal4")}[kind]
        self.paint(lo, cov)
        self.paint(hi, cov)

    # ---- output ------------------------------------------------------
    def tcl(self, outdir):
        t = [f"load {self.name}", "snap internal"]
        t += self.cmds
        t += ["select top cell", f"save {self.name}"]
        return "\n".join(t)


def read_ports(magfile):
    """{label: [(layer, Rect), ...]} from a .mag file (rlabel/flabel lines)."""
    out = {}
    u = mag_unit(magfile)
    for line in open(magfile):
        t = line.split()
        if not t or t[0] not in ("flabel", "rlabel"):
            continue
        x0, y0, x1, y1 = (int(v) * u for v in t[2:6])
        out.setdefault(t[-1], []).append((t[1], Rect(x0, y0, x1, y1)))
    return out


def read_bbox(magfile):
    """Bounding box (Rect) of all paint in a .mag file (excluding checkpaint)."""
    xs, ys, layer = [], [], None
    u = mag_unit(magfile)
    for line in open(magfile):
        if line.startswith("<< "):
            layer = line.split()[1]
        elif line.startswith("rect ") and layer not in ("checkpaint", None):
            v = [int(q) * u for q in line.split()[1:5]]
            xs += [v[0], v[2]]
            ys += [v[1], v[3]]
    return Rect(min(xs), min(ys), max(xs), max(ys))
