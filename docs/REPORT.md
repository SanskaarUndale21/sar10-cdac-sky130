# 10-bit SAR ADC in sky130: complete illustrated report

This one document walks through the whole chip, from schematic to layout and
verification, with **every figure in the repository** in one place. The detailed
write-ups are in [design.md](design.md), [verification.md](verification.md),
[chip.md](chip.md) and [getting_started.md](getting_started.md).

| | |
|---|---|
| Technology | SkyWater sky130A, 1.8 V devices, MIM capacitors (`cap_mim_m3_1`) |
| Architecture | 10-bit SAR ADC, binary-weighted charge-redistribution CDAC, bottom-plate sampling |
| Range / LSB | 0 – 1.8 V single-ended, 1.758 mV |
| Chip | `sar_adc`, **197.8 × 308 µm (0.061 mm²)**, **DRC 0, LVS "Circuits match uniquely"** |
| Linearity | post-layout max\|DNL\| **0.14 LSB**, max\|INL\| **0.09 LSB** |
| Closed loop | 16/16 conversions bit-exact (schematic and post-layout, after a constant offset) |

**Contents**
1. [Top-level block diagram](#1-top-level-block-diagram)
2. [Schematics](#2-schematics)
3. [How a conversion works](#3-how-a-conversion-works)
4. [Architecture choice: behavioural model](#4-architecture-choice-behavioural-model)
5. [Transistor-level verification](#5-transistor-level-verification)
6. [Layout](#6-layout)
7. [Post-layout verification](#7-post-layout-verification)
8. [Figure index and how to regenerate](#8-figure-index-and-how-to-regenerate)

---

## 1. Top-level block diagram

![top-level block diagram](images/schematic/top_block_diagram.png)

There are three blocks:

* **CDAC** (custom analog): 1024 unit MIM capacitors plus their switches.
  It samples Vin and generates each trial voltage.
* **Comparator** (custom analog): a StrongARM latch. It decides whether the top-plate voltage *x* is below VCM.
* **SAR controller** (digital): Verilog hardened with OpenLane. It runs the binary search and drives every switch gate in the CDAC.

| Signal | From → to | Meaning |
|---|---|---|
| `x` | CDAC → comparator `inn` | common top plate of all capacitors |
| `q` / `cmp_keep` | comparator → SAR | 1 = keep the bit under test |
| `comp_clk` = `conv & ~clk` | SAR → comparator | evaluate in the second half of each bit cycle |
| `sn`, `sp` | SAR → CDAC | Vin transmission gate (sampling) |
| `tn`, `tp` | SAR → CDAC | top-plate switch to VCM; opens first (bottom-plate sampling) |
| `rp_n[9:0]` | SAR → CDAC | VREF PMOS of each bit, active low |
| `gn[9:0]`, `gn_dum` | SAR → CDAC | GND NMOS of each bit and of the dummy |
| `dout[9:0]`, `eoc` | SAR → out | result and end of conversion |

---

## 2. Schematics

All schematics are drawn from the netlists that LVS compares with the layout,
so the device names and sizes below are exactly what is on the chip.

### 2.1 CDAC: one bit branch and the top-plate switch

![CDAC bit schematic](images/schematic/cdac_branch_schematic.png)

* Each bit *i* is a capacitor of 2^i unit caps (Cu = 3 × 3 µm MIM, about 20 fF).
  Its bottom plate `bot_i` can be switched three ways:
  * to **Vin** through a transmission gate (`sn`/`sp`) while sampling;
  * to **VREF** through a PMOS (`rp_n[i]`) when the bit is 1;
  * to **GND** through an NMOS (`gn[i]`) when the bit is 0.
* Switch width scales with the capacitor: nf = max(1, n/32) fingers.
  So every branch has the same R_on·C, and the MSB switch is 32 µm wide.
* A 1-unit **dummy** makes the total exactly 1024 Cu. Its branch has a Vin switch and a GND switch, but no VREF switch.
* A ring of **edge capacitors** (64 units, both plates on vss) gives every active column identical neighbours.
* The **top-plate switch** is a transmission gate (N 8 × 2/0.15, P 8 × 4/0.15) to VCM.
  It opens *before* the bottom plates leave Vin. Its charge injection therefore does not depend on Vin; it is a −0.1 mV offset.

The full array, with the binary weights, in abstract form:

![CDAC architecture](images/cdac_architecture.png)

Charge conservation on *x* after sampling gives

```
V(x) = VCM − Vin + Σ b_k · (C_k / C_tot) · VREF
```

The comparator keeps bit *k* when V(x) < VCM, i.e. when the DAC value ≤ Vin.

### 2.2 Comparator: StrongARM latch + NOR SR latch

![comparator schematic](images/schematic/comparator_schematic.png)

| Device | W/L (µm) | Role |
|---|---|---|
| M0a ‖ M0b | 2/0.6 each | **weak** tail, so the input pair integrates the difference instead of collapsing in 150 ps |
| M1, M2 | 2 × 4/0.3 | input pair: `inp` = VCM, `inn` = x |
| M3/M4, M5/M6 | 2/0.15 | cross-coupled NMOS / PMOS latch |
| M7–M10 | 2/0.15 | reset of outn_l, outp_l, dp, dn to VDD while clk = 0 |
| IS, IR | inverters | give both latch outputs identical loads (this removed a history-dependent offset) |
| NR1, NR2 | NOR SR latch | holds `q` during the reset phase |

| | Schematic | Post-layout |
|---|---|---|
| Offset | ≈ 0 (±0.025 mV) | +1.3 mV |
| Hysteresis | < 0.05 mV | < 0.05 mV |
| Delay (5 mV input) | 0.46 ns | 1.17 ns |
| Random offset σ (8-run MC) | 6.3 mV | – |

### 2.3 SAR controller

`rtl/sar_logic.v` is a 4-state FSM (IDLE → SAMPLE → CONV × 10 → DONE) with a
one-hot `ring` register that points at the bit under test:

```verilog
code <= (cmp_keep ? code : (code & ~ring)) | (ring >> 1);   // resolve + next trial
ring <= ring >> 1;
```

Synthesised and placed-and-routed with OpenLane at 50 MHz, it uses 185 standard cells.
Signoff: 0 DRC, 0 LVS, 0 antenna violations, setup slack +3.58 ns, hold slack +0.14 ns.

---

## 3. How a conversion works

The binary search. Each cycle tries one bit, and the comparator keeps or rejects it:

![SAR binary search](images/sar_binary_search.png)

The transistor-level timing of the control signals, the top plate and the comparator:

![SAR timing](images/sar_timing.png)

* The conversion takes 2 sample cycles plus 10 bit cycles at 50 MHz, so the ADC runs at about 3.8 MS/s.
* The sub-ns offsets between the control edges are **required**.
  Each one fixes a bug that closed-loop simulation found:
  * a start glitch caused −9 LSB;
  * overshoot from make-before-break switching;
  * decision latency caused −66 LSB.

  See [verification.md §3](verification.md#3-bugs-found-during-closed-loop-verification).

---

## 4. Architecture choice: behavioural model

`model/cdac_model.py` compared a binary-weighted array against a 5 + 5
split-capacitor array, using the MIM mismatch of the PDK (σ = 0.93 % per unit).

![binary vs split DNL/INL](images/model_dnl_inl_binary_vs_split.png)

![Monte-Carlo histograms](images/mc_histograms.png)

* **Binary:** mean max|DNL| 0.32 LSB, 82.6 % yield at 0.5 LSB.
* **Split:** each MSB-side unit carries 32 LSB of weight, which gives missing codes.

The split array is also very sensitive to parasitic capacitance on its LSB-side node:

![split Cpy sensitivity](images/split_cpy_sensitivity.png)

Dynamic performance of the binary design with mismatch, kT/C and comparator noise:
SNDR 60.3 dB, **ENOB 9.73**, SFDR 76 dBc.

![FFT](images/model_fft.png)

---

## 5. Transistor-level verification

Mismatch Monte Carlo on the real sky130 CDAC netlist (`tt_mm` corner, bit-weight extraction):

![SPICE DNL/INL](images/spice_dnl_inl.png)

| Run | max\|DNL\| | max\|INL\| | gain |
|---|---|---|---|
| seed 1 | 0.20 LSB | 0.25 LSB | 0.9993 |
| seed 2 | 0.31 LSB | 0.31 LSB | 0.9993 |
| seed 3 | 0.36 LSB | 0.24 LSB | 0.9993 |

**Closed loop:** the CDAC, the StrongARM and the XSPICE SAR logic run together.
**16/16 conversions are bit-exact**, including codes 0, 1, 511, 512, 1022 and 1023.

---

## 6. Layout

Everything is generated by Python scripts driving Magic. There are no hand-drawn polygons.

### 6.1 Full chip

![annotated chip](images/layout/sar_adc_annotated.png)

The same chip rendered in KLayout, without annotations:

![full chip](images/layout/sar_adc_full.png)

![full chip raw](images/layout/sar_adc_full_raw.png)

And as it looks in the **Magic** GUI (`layout/view_chip.sh`):

![sar_adc in Magic](images/layout/sar_adc_magic.png)

| Block | How it was made | Size | DRC | LVS |
|---|---|---|---|---|
| CDAC | Python → Magic | 171 × 207 µm | 0 | match |
| Comparator | mirror-symmetric channel router | 110 × 33 µm | 0 | match |
| SAR controller | OpenLane | 130 × 70 µm | 0 | 0 errors |
| **sar_adc** | scripted integration | **197.8 × 308 µm** | **0** | **"Circuits match uniquely"** |

### 6.2 CDAC

![CDAC full](images/layout/cdac_full.png)

**32 × 32 common-centroid array.**
* Bit columns are placed in mirror pairs about the centre (`b9 b8 b9 b7 b9 b8 b9 b6 …`), so linear gradients cancel.
* Edge dummy columns surround the array.
* Each bottom plate is one continuous met3 strip per column. The top plate is met4.

![array corner](images/layout/cdac_array_corner.png)

**Mixed column.** b4 … b0 and the dummy are stacked as segments of one column.
They leave through met2 escape lines; using met4 would couple them to the top plate.

![mixed column](images/layout/cdac_mixed_column.png)

**Switch bank.** There is one slice per bit, in four rows: GN (NMOS to GND),
RP (PMOS to VREF), SP and SN (Vin TG). The gates are reached by straight met3 tracks from the
controller below.

![switch bank](images/layout/cdac_switch_bank.png)

### 6.3 Comparator

The comparator is mirror-symmetric about its centre line. Every matched pair (dp/dn, outp_l/outn_l, s/r, q/qb) has
equal wiring capacitance within 0.5 fF. The first, asymmetric layout had a 14 mV offset; this one has 1.3 mV.

![comparator layout](images/layout/comparator.png)

---

## 7. Post-layout verification

Magic extracts the CDAC and the comparator with all parasitic capacitances.
The extracted netlists then replace the schematic ones in the same testbenches.

![post-layout summary](images/postlayout_summary.png)

**CDAC linearity, extracted:** every bit weight is within 0.08 LSB of 2^b.
Max|DNL| is 0.14 LSB and max|INL| is 0.09 LSB.

![post-layout DNL/INL](images/postlayout_dnl_inl.png)

**Full closed loop, extracted CDAC + extracted comparator:**
* Every code is shifted by the same −1 LSB. That is the +1.3 mV comparator offset, a constant that calibration removes.
* After that shift, the residual error is 0 LSB for all 16 inputs → **PASS**.

![post-layout conversion](images/postlayout_conversion.png)

---

## 8. Figure index and how to regenerate

| Figure | Generated by |
|---|---|
| `images/schematic/*.png` (block diagram, CDAC, comparator) | `python3 docs/schematics.py` |
| `images/cdac_architecture.png`, `sar_*.png`, `postlayout_*.png`, `layout/sar_adc_annotated.png` | `make figures` (`docs/make_figures.py`) |
| `images/model_*.png`, `mc_histograms.png`, `split_cpy_sensitivity.png` | `make model` |
| `images/spice_dnl_inl.png` | `make spice-mc` |
| `images/layout/*.png` (KLayout renders) | `python3 docs/render_layout.py` |
| `images/layout/sar_adc_magic.png` | screenshot of `layout/view_chip.sh` |

To open the chip yourself:

```bash
layout/view_chip.sh                 # Magic GUI, full chip
klayout layout/top/sar_adc.gds      # or KLayout
```
