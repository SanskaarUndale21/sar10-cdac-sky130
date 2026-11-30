"""
Generic two-row analog cell builder with a channel router (sky130, Magic).

  +-----------------------------------------------+
  |  n-tap rail (vdd)                              |
  |  P row  : pfets, gate/S/D pins drop down       |   nwell
  |  ----------- routing channel ------------------|
  |  met4 lanes (one per net), met3 pin verticals  |
  |  -----------------------------------------------|
  |  N row  : nfets, gate/S/D pins rise up         |
  |  p-tap rail (vss)                              |
  +-----------------------------------------------+

Each device has three terminals: A (even S/D stripes), B (odd S/D stripes)
and G.  Every terminal gets a met3 vertical ("pin") on a 1.4 um grid
(N row) or the same grid shifted by 0.7 um (P row), so N and P pins can
never collide.  Each net is one met4 lane; pins land on it with via3.
"""
from maglib import Layout, Rect, Device, generate_devices

GRID = 1.4
LANE_P = 0.9          # met4 lane pitch (0.6 via3 pad + 0.3 spacing)


class Dev:
    def __init__(self, name, kind, w, l, nf, a, g, b):
        self.name, self.kind, self.w, self.l, self.nf = name, kind, w, l, nf
        self.nets = {"A": a, "G": g, "B": b}
        self.dev = None       # maglib.Device
        self.pins = {}        # terminal -> x


def _gen(devs, libdir):
    uniq = {}
    for d in devs:
        uniq.setdefault((d.kind, d.w, d.l, d.nf), None)
    objs = [Device(k, w, nf, l) for (k, w, l, nf) in uniq]
    generate_devices(objs, libdir)
    lut = {(o.kind, o.w, o.l, o.nf): o for o in objs}
    for d in devs:
        d.dev = lut[(d.kind, d.w, d.l, d.nf)]


def build_rowcell(name, nrow, prow, libdir, ports, x_pad=3.0):
    """nrow/prow: lists of Dev (left -> right).  ports: list of net names to
    expose (label on the left end of their lane).  Returns (Layout, info)."""
    L = Layout(name)
    _gen(nrow + prow, libdir)

    # ---------------- place devices in slots ---------------------------
    def place_row(row, offset):
        x = x_pad + offset
        for d in row:
            dw = d.dev.bbox.x1 - d.dev.bbox.x0
            # slot: [A pin][G pin][device][B pin], every pin on the grid
            ga = x
            gg = ga + GRID
            dev_x0 = gg + 0.9
            nb = int((dw + 1.8) // GRID) + 1
            gb = gg + GRID * (nb + 1)
            d.xc = (dev_x0 + (gb - 0.9)) / 2
            d.pins = {"A": ga, "G": gg, "B": gb}
            x = gb + GRID
        return x

    xn_end = place_row(nrow, 0.0)
    xp_end = place_row(prow, GRID / 2)
    width = max(xn_end, xp_end) + x_pad

    hn = max(d.dev.bbox.y1 for d in nrow)      # half-heights (devices centred)
    hp = max(d.dev.bbox.y1 for d in prow)
    nets = []
    for d in nrow + prow:
        for t in ("A", "B", "G"):
            if d.nets[t] not in nets:
                nets.append(d.nets[t])
    y_ptap = 0.6
    y_n = y_ptap + 0.3 + 0.7 + hn
    ch0 = y_n + hn + 1.6                       # channel bottom
    lane_y = {net: ch0 + 0.6 + k * LANE_P for k, net in enumerate(nets)}
    ch1 = ch0 + 0.6 + len(nets) * LANE_P + 0.6
    y_p = ch1 + 1.6 + hp
    y_ntap = y_p + hp + 0.7 + 0.3

    # taps / well
    for yt, kind in ((y_ptap, "p"), (y_ntap, "n")):
        diff, cont = ("psubdiff", "psubdiffcont") if kind == "p" else ("nsubdiff", "nsubdiffcont")
        L.rect(diff, 0, yt - 0.3, width, yt + 0.3)
        L.rect(cont, 0.3, yt - 0.085, width - 0.3, yt + 0.085)
        L.rect("locali", 0.2, yt - 0.165, width - 0.2, yt + 0.165)
        L.rect("viali", 0.3, yt - 0.085, width - 0.3, yt + 0.085)
        L.rect("metal1", 0.2, yt - 0.2, width - 0.2, yt + 0.2)
    L.rect("nwell", -0.4, y_p - hp - 0.4, width + 0.4, y_ntap + 0.7)

    # ---------------- devices + local straps ---------------------------
    def strap(d, yc, up):
        dv = d.dev
        L.place(dv.defname, d.name, d.xc, yc)
        sd = [q.moved(d.xc, yc) for q in dv.sd]
        gt = [q.moved(d.xc, yc) for q in dv.gates_top]
        gb = [q.moved(d.xc, yc) for q in dv.gates_bot]
        half = (sd[0].y1 - sd[0].y0) / 2
        assert half > 0.9, f"{d.name}: use w >= 2 um (room for separate A/B via rows)"
        ya, yb = yc + 0.45 * half, yc - 0.45 * half
        for i, q in enumerate(sd):
            L.via1(q.cx, ya if i % 2 == 0 else yb)
        evens = [q.cx for i, q in enumerate(sd) if i % 2 == 0]
        odds = [q.cx for i, q in enumerate(sd) if i % 2 == 1]
        # A bar -> left to the A pin ; B bar -> right to the B pin
        L.rect("metal2", d.pins["A"] - 0.2, ya - 0.2, max(evens) + 0.16, ya + 0.2)
        L.rect("metal2", min(odds) - 0.16, yb - 0.2, d.pins["B"] + 0.2, yb + 0.2)
        # pins A/B: via2 on the bar, met3 vertical towards the channel
        for t, y in (("A", ya), ("B", yb)):
            L.via2(d.pins[t], y)
        # gate: join top & bottom pads with met1 at the G pin, extend bars
        gx = d.pins["G"]
        for bar in (gt, gb):
            L.rect("metal1", gx - 0.2, bar[0].y0, max(q.x1 for q in bar), bar[0].y1)
        L.rect("metal1", gx - 0.2, gb[0].y0, gx + 0.2, gt[0].y1)
        # via1 at the pad nearest the channel, then via2 one step further
        if up:
            y1 = gt[0].cy
            y2 = y1 + 0.55
        else:
            y1 = gb[0].cy
            y2 = y1 - 0.55
        L.via1(gx, y1)
        L.rect("metal2", gx - 0.2, min(y1, y2) - 0.2, gx + 0.2, max(y1, y2) + 0.2)
        L.via2(gx, y2)
        return {"A": ya, "B": yb, "G": y2}

    for d in nrow:
        ys = strap(d, y_n, up=True)
        for t, net in d.nets.items():
            x = d.pins[t]
            L.rect("metal3", x - 0.2, ys[t] - 0.2, x + 0.2, lane_y[net] + 0.3)
            L.via3(x, lane_y[net], hx=0.2, hy=0.3)
    for d in prow:
        ys = strap(d, y_p, up=False)
        for t, net in d.nets.items():
            x = d.pins[t]
            L.rect("metal3", x - 0.2, lane_y[net] - 0.3, x + 0.2, ys[t] + 0.2)
            L.via3(x, lane_y[net], hx=0.2, hy=0.3)

    # ---------------- lanes ---------------------------------------------
    for net, y in lane_y.items():
        xs = [d.pins[t] for d in nrow + prow for t in "ABG" if d.nets[t] == net]
        x0, x1 = min(xs) - 0.3, max(xs) + 0.3
        if net in ports or net in ("vss", "vdd"):
            x0 = 0.0
        if net in ("vss", "vdd"):
            x1 = width          # supply lanes span the cell (tap from either side)
        L.rect("metal4", x0, y - 0.2, x1, y + 0.2)
    # supply lanes -> tap rails through a met3 riser at the left edge
    for net, yt in (("vss", y_ptap), ("vdd", y_ntap)):
        if net not in lane_y:
            continue
        xr = 0.5 if net == "vss" else 1.6
        L.via3(xr, lane_y[net])
        L.rect("metal3", xr - 0.3, min(yt, lane_y[net]) - 0.3, xr + 0.3, max(yt, lane_y[net]) + 0.3)
        L.via2(xr, yt)
        L.rect("metal2", xr - 0.2, yt - 0.2, xr + 0.75, yt + 0.2)
        L.via1(xr + 0.55, yt)
    for net in ports:
        y = lane_y[net]
        L.label(net, "metal4", Rect(0.0, y - 0.2, 0.6, y + 0.2))
    info = dict(width=width, height=y_ntap + 0.7, lanes=lane_y)
    return L, info
