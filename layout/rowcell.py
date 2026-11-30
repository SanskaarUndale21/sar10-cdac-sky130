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
    def __init__(self, name, kind, w, l, nf, a, g, b, mirror=False):
        self.name, self.kind, self.w, self.l, self.nf = name, kind, w, l, nf
        self.mirror = mirror  # right half of a symmetric cell: slot = [B][dev][G][A]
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


def build_rowcell(name, nrow, prow, libdir, ports, x_pad=3.0, pairs=()):
    """nrow/prow: lists of Dev (left -> right).  ports: list of net names to
    expose (label on the left end of their lane).  Returns (Layout, info)."""
    L = Layout(name)
    _gen(nrow + prow, libdir)

    # ---------------- place devices in slots ---------------------------
    # A slot is [A pin][G pin][device][B pin] (mirrored: [B][device][G][A]),
    # every pin on the 1.4 um grid.  The N row and the P row are placed
    # symmetrically about the same centre line xc: N pins at xc +/- (k+1/2)*GRID,
    # P pins at xc +/- (k+1)*GRID (0.7 um apart -> N/P pins never collide).
    def slot_len(d):
        dw = d.dev.bbox.x1 - d.dev.bbox.x0
        nb = int((dw + 1.8) // GRID) + 1
        return nb + 3          # pins: A, G, (nb grid steps over the device), B

    def place_row(row, first_pin):
        x = first_pin
        for d in row:
            n = slot_len(d)
            p0, p1 = x, x + (n - 1) * GRID
            if not d.mirror:
                ga, gg, gb = p0, p0 + GRID, p1
                d.xc = ((gg + 0.9) + (gb - 0.9)) / 2
            else:
                gb, gg, ga = p0, p1 - GRID, p1
                d.xc = ((gb + 0.9) + (gg - 0.9)) / 2
            d.pins = {"A": ga, "G": gg, "B": gb}
            x = p1 + GRID
        return x - GRID       # last pin

    def row_span(row):
        return sum(slot_len(d) for d in row) - 1      # in grid steps

    sn_, sp_ = row_span(nrow), row_span(prow)
    xc = x_pad + max(sn_, sp_ + 1) * GRID / 2 + GRID
    # N: first pin at xc - span/2 * GRID  (span odd -> pins at half-grid offsets)
    place_row(nrow, xc - sn_ * GRID / 2)
    # P row has one extra grid step in its centre gap (pins land on xc +/- k*GRID)
    half = len(prow) // 2
    place_row(prow[:half], xc - (row_span(prow[:half]) + 1) * GRID)
    place_row(prow[half:], xc + GRID)
    width = xc + max(sn_, sp_ + 1) * GRID / 2 + GRID + x_pad
    allx = [d.pins[t] for d in nrow + prow for t in "ABG"]
    assert len(set(round(v, 3) for v in allx)) == len(allx), "pin collision"

    hn = max(d.dev.bbox.y1 for d in nrow)      # half-heights (devices centred)
    hp = max(d.dev.bbox.y1 for d in prow)
    nets = []
    for d in nrow + prow:
        for t in ("A", "B", "G"):
            if d.nets[t] not in nets:
                nets.append(d.nets[t])
    def xspan(net):
        xs = [d.pins[t] for d in nrow + prow for t in "ABG" if d.nets[t] == net]
        return min(xs) - 0.3, max(xs) + 0.3

    # matched pairs: if their pins are on opposite halves they share one lane
    # height (exact mirror image); otherwise adjacent lanes framed by vss
    # shield lanes so both see the same neighbours.
    shared, shields = {}, []
    for a, b in pairs:
        (a0, a1), (b0, b1) = xspan(a), xspan(b)
        nets.remove(b)
        if a1 + 0.6 < b0 or b1 + 0.6 < a0:
            shared[b] = a
        else:
            i = nets.index(a)
            sa, sb = f"_shield_{a}_lo", f"_shield_{a}_hi"
            nets[i:i + 1] = [sa, a, b, sb]
            shields += [sa, sb]
    y_ptap = 0.6
    y_n = y_ptap + 0.3 + 0.7 + hn
    ch0 = y_n + hn + 1.6                       # channel bottom
    lane_y = {net: ch0 + 0.6 + k * LANE_P for k, net in enumerate(nets)}
    for b, a in shared.items():
        lane_y[b] = lane_y[a]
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
        # stripes of terminal A: the even ones (outer stripes for even nf).
        # A mirrored single-finger device swaps them so it is a true mirror image.
        a_par = 1 if (d.mirror and d.nf % 2 == 1) else 0
        for i, q in enumerate(sd):
            L.via1(q.cx, ya if i % 2 == a_par else yb)
        sa = [q.cx for i, q in enumerate(sd) if i % 2 == a_par]
        sb = [q.cx for i, q in enumerate(sd) if i % 2 != a_par]
        # A / B bars run from the stripes to their pins (left or right)
        for xs, pin, y in ((sa, d.pins["A"], ya), (sb, d.pins["B"], yb)):
            L.rect("metal2", min(xs + [pin]) - 0.2, y - 0.2, max(xs + [pin]) + 0.2, y + 0.2)
        # pins A/B: via2 on the bar, met3 vertical towards the channel
        for t, y in (("A", ya), ("B", yb)):
            L.via2(d.pins[t], y)
        # gate: join top & bottom pads with met1 at the G pin, extend bars
        gx = d.pins["G"]
        for bar in (gt, gb):
            L.rect("metal1", min([gx - 0.2] + [q.x0 for q in bar]), bar[0].y0,
                   max([gx + 0.2] + [q.x1 for q in bar]), bar[0].y1)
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
        if net in shields:
            x0, x1 = 0.0, width         # vss shield lane, full width
        else:
            x0, x1 = xspan(net)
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
        ys = [lane_y[net]] + ([lane_y[k] for k in shields] if net == "vss" else [])
        for y in ys:
            L.via3(xr, y)
        L.rect("metal3", xr - 0.3, min([yt] + ys) - 0.3, xr + 0.3, max([yt] + ys) + 0.3)
        L.via2(xr, yt)
        L.rect("metal2", xr - 0.2, yt - 0.2, xr + 0.75, yt + 0.2)
        L.via1(xr + 0.55, yt)
    for net in ports:
        y = lane_y[net]
        L.label(net, "metal4", Rect(0.0, y - 0.2, 0.6, y + 0.2))
    # name the internal nets too (non-port labels) -> readable extraction
    for net, y in lane_y.items():
        if net in ports or net in shields:
            continue
        xs = [d.pins[t] for d in nrow + prow for t in "ABG" if d.nets[t] == net]
        L.label(net, "metal4", Rect(min(xs) - 0.2, y - 0.2, min(xs) + 0.2, y + 0.2), port=False)
    info = dict(width=width, height=y_ntap + 0.7, lanes=lane_y)
    return L, info
