# Verification report

| # | Level | Testbench | Result |
|---|---|---|---|
| 1 | Behavioural | `model/cdac_model.py`: ideal sanity check | binary & split exact (DNL = INL = 0) |
| 2 | Behavioural | 500-run mismatch Monte Carlo | binary 0.32 LSB DNL, 82.6 % yield; split fails |
| 3 | Behavioural | sine FFT with mismatch + kT/C + comparator noise | SNDR 60.3 dB, ENOB 9.73, SFDR 76 dBc |
| 4 | Transistor | `comp_char.py`: StrongARM comparator | polarity PASS, offset ≈ 0, hysteresis < 0.05 mV, delay 0.46 ns, σ(offset) = 6.3 mV |
| 5 | Transistor | `gen_cdac.py sar`: 16 closed-loop conversions, **real comparator** | **16/16 bit-exact** (after offset) |
| 6 | Transistor | `gen_cdac.py weights`: `tt_mm` Monte Carlo | DNL 0.20–0.36, INL 0.24–0.31 LSB |
| 7 | RTL | `tb_sar_logic.v`: all 1024 codes + analog-interface rules | **PASS, 0 errors** |
| 8 | Physical | Magic DRC / Netgen LVS of every block and the full chip | **0 errors / match** |
| 9 | Physical | OpenLane signoff of the controller | 0 DRC, 0 LVS, 0 antenna, slack +3.58 / +0.14 ns |
| 10 | **Post-layout** | extracted CDAC bit weights | **max\|DNL\| 0.14, max\|INL\| 0.09 LSB** |
| 11 | **Post-layout** | extracted comparator | offset +1.3 mV, delay 1.17 ns |
| 12 | **Post-layout** | closed loop, extracted CDAC + comparator | **16/16 bit-exact** (after a constant −1 LSB offset) |

## 1. Behavioural model

The model builds the cap array, solves the nodal charge equations exactly
(including the bridge cap and the parasitics Cpx and Cpy), runs an ideal-comparator
SAR on a 64-points-per-code ramp, and computes histogram DNL and end-point INL.

![MC sample](images/model_dnl_inl_binary_vs_split.png)
![MC histograms](images/mc_histograms.png)
![FFT](images/model_fft.png)

## 2. Transistor-level closed-loop conversion

**Setup.**
- **CDAC:** all capacitors are sky130 MIM and every switch is a sky130 1.8 V device (`spice/cdac.spice`).
- **Comparator:** the transistor-level StrongARM (`spice/comparator.spice`), clocked in the second half of each bit cycle.
- **SAR logic:** XSPICE digital (`d_dff`, `d_and`, `d_or`, `d_nand` with bridges).
- **Runs:** one ngspice session runs `alter Vin` and `tran` for each input.
- **Pre-run:** a single conversion measures the top-plate charge-injection offset Vos. Each test input is then placed at (k + 0.5) LSB + Vos, so every comparison has ±0.5 LSB of margin.

**Pass criterion.** The comparator's own offset is not known in advance. It shows up
as the *same* code shift for every input, so the test reports that constant shift
and requires zero residual error on every non-clipped code.

![timing](images/sar_timing.png)
![binary search](images/sar_binary_search.png)

**Result** (`results/spice/sar_summary.txt`):

```
[strongarm comparator, corner tt] measuring top-plate offset ...
Top-plate switch charge-injection offset: -0.105 mV = -0.06 LSB
Running 16 conversions ...
   Vin [V] expected  spice  err
   1.20136      683    683    0
   0.00077        0      0    0
   0.00253        1      1    0
   0.44902      255    255    0
   0.89902      511    511    0
   0.90077      512    512    0
   0.90253      513    513    0
   1.34902      767    767    0
   1.79726     1022   1022    0
   1.79902     1023   1023    0
   1.45976      830    830    0
   0.15370       87     87    0
   0.32245      183    183    0
   0.42616      242    242    0
   0.32597      185    185    0
   1.44218      820    820    0
Constant code shift (comparator offset) = +0 LSB; residual code error after removing it: max |err| = 0 LSB -> PASS
```

### Simulation-setup issue: floating nodes at t = 0
After the switches were shrunk to their final size (units/16 µm), the DC operating
point stopped converging, even with the comparator removed. At t = 0 every
sampling clock was low, so the top plate and all 11 bottom plates floated. They
were connected only through capacitors and off transistors, whose smaller leakage
no longer pinned them. **Fix:** the testbench starts in the sample phase (switches
on at t = 0), which is also what the real ADC does after reset.

## 3. Bugs found during closed-loop verification

The first closed-loop runs **failed**. These are the three bugs and how each was found.

### Bug 1: glitch when conversion starts → −9 LSB at full scale
*Symptom:* Vin = 1.799 V read 1013 instead of 1023.
*Debug:* V(x) dipped to **−0.75 V** at t = 40–42 ns.
*Root cause:* `conv` and the MSB trial pulse `p9` rose at the same instant, so
`gnd_en[9] = conv & ~bit9` was briefly 1. The MSB bottom plate was pulled to
GND, x went far below 0 V, and the NMOS junctions conducted and removed charge
from the floating node.
*Fix:* raise the trial bit before `conv`. In RTL, the MSB trial is loaded into
`code` already in the SAMPLE state.

### Bug 2: make-before-break overshoot → error near zero input
*Symptom:* after fix 1, Vin ≈ 0 read 2 instead of 1.
*Debug:* V(x) peaked at **2.26 V**, which is VDD plus exactly the bit-8 step (0.45 V).
*Root cause:* the next trial bit rose before the rejected MSB had left VREF, so
for an instant both were at VREF and the PMOS junctions to VDD conducted.
*Fix:* each trial pulse drops 0.6 ns before the next one rises
(break-before-make, like a non-overlapping clock).

### Bug 3: decision latency → −66 LSB at full scale
*Symptom:* after fix 2, full scale read 957.
*Debug:* the decision clock rose at 59.5 ns, but the latched bit `q9` only
arrived at ~60.6 ns. The trial pulse had already ended at 59.9 ns, so for
0.7 ns bit 9 was neither "trial" nor "kept", and its plate went to GND.
*Fix:* take the comparator decision 3 ns before the end of the cycle, which
gives 2.4 ns of margin and still leaves 17 ns for settling.

**Lesson:** with conventional switching, V(x) has *zero* margin to the
rails at the ends of the input range. The switch-control timing is part of the
CDAC design, not just the digital design. In silicon, the same glitches would show
up as missing codes at the ends of the range. This is one motivation for VCM-based
and monotonic switching schemes.

## 4. Transistor-level mismatch Monte-Carlo

A linear cap array obeys superposition. So it is enough to step each bottom plate
GND → VREF one at a time and measure ΔV(x), which is that bit's weight. The ADC
transfer curve, DNL and INL then follow numerically. The `tt_mm` corner switches
on the `AGAUSS` mismatch term of the MIM model, and each run uses a different
`.options seed`.

![SPICE DNL/INL](images/spice_dnl_inl.png)

| Run | max\|DNL\| | max\|INL\| | MSB weight | gain |
|---|---|---|---|---|
| seed 1 | 0.20 LSB | 0.25 LSB | 512.03 LSB | 0.9993 |
| seed 2 | 0.31 LSB | 0.31 LSB | 512.13 LSB | 0.9993 |
| seed 3 | 0.36 LSB | 0.24 LSB | 512.18 LSB | 0.9993 |

The gain of 0.9993 is the attenuation from switch junction capacitance on x. It
affects only the comparator's input swing (see design.md §1). It was 0.9916 with
the first, 8× larger switches.

## 5. RTL

`rtl/tb_sar_logic.v` connects the controller to a real-valued CDAC/comparator model.
It converts every mid-code input from 0 to 1023 and checks `dout == code`. One
nanosecond after every clock edge it also checks the analog-interface rules:
VREF and GND switches are never on together, both are off while sampling, the TG
gates are complementary, and the top plate opens before the bottom plates.

```
SAR logic test: 1024 codes checked, 0 errors -> PASS
```

## 6. Comparator (`spice/comp_char.py`)

The comparator is tested with an input **staircase**: one step per clock cycle,
swept up and then down. That gives the switching threshold (offset) and any
memory effect (hysteresis) directly, followed by an 8-seed mismatch Monte Carlo.

```
Polarity check (+5 mV/-5 mV x3): decisions ['1', '0', '1', '0', '1', '0'] -> PASS
Decision delay at 5 mV input (clk -> SR-latch output): 461 ps
Nominal (tt) threshold: rising +0.025 mV, falling -0.025 mV -> hysteresis 0.050 mV (resolution 0.05 mV)
  MC seed  11: offset -7.37 mV
  MC seed  12: offset -3.37 mV
  MC seed  13: offset -11.62 mV
  MC seed  14: offset +6.13 mV
  MC seed  15: offset +4.63 mV
  MC seed  16: offset -5.37 mV
  MC seed  17: offset -7.37 mV
  MC seed  18: offset +4.38 mV
MC offset: mean -2.50 mV, sigma 6.25 mV (3.55 LSB)  [n=8]
Note: comparator offset is a constant input-referred offset of the ADC (no DNL/INL impact); it is calibrated together with the top-plate offset.
```

### Bug 4: wrong decisions at ±1 mV
The first version decided wrongly for a +1 mV input but correctly for ±0.9 V.
A trace of the internal nodes showed `dp`/`dn` collapsing to 0 V within 150 ps of the
clock edge. The tail transistor was so strong that the input pair had no time to
integrate the input difference. Small asymmetries then won, and one of them was a
**memory effect**: the NAND SR latch hung directly on the latch core presented a
gate load that depended on the *previous* decision.
**Fix:** a weak tail (W/L = 2/0.3), and inverter buffers between the core and a
NOR SR latch, so both core outputs always see identical loads.
Result: offset ≈ 0 and hysteresis < 0.05 mV.

## 7. Physical verification

| Cell | Magic DRC (`drc(full)`) | Netgen LVS |
|---|---|---|
| `cdac` | 0 | match (1088 MIM caps, 82 nfet, 81 pfet) |
| `comparator` | 0 | match |
| `sar_logic` (OpenLane) | 0 | 0 errors, 0 antenna violations |
| `sar_adc` (full chip) | 0 | "Circuits match uniquely": every sub-cell (CDAC, comparator, controller and all its standard cells) and the top level |

### Bug 6: full-chip LVS
* **`Xsar/VPWR` not connected to `vdd`.** The controller's met5 power-strap
  coordinates were read from its DEF in *local* coordinates and used without the
  block's placement offset. The bridging met5 straps landed 82 µm away over the CDAC.
  VGND only looked connected through the shared substrate.
* **`dout[0..9]` pins missing.** The Tcl `label dout[0]` command substituted `[0]`
  as a command. Labels are now brace-quoted.

## 8. Post-layout simulation

`layout/pex.py` extracts the CDAC and comparator with all parasitic
capacitances (796 and 146 capacitors). `gen_cdac.py --pex` and `comp_char.py --pex`
simulate these extracted netlists in place of the schematic subcircuits.

![post-layout summary](images/postlayout_summary.png)

**CDAC linearity** (extracted, `tt`, no mismatch, so this is the systematic effect of the
layout): every bit weight is within 0.08 LSB of 2^b, max|DNL| = 0.14 LSB,
max|INL| = 0.09 LSB.

![post-layout DNL/INL](images/postlayout_dnl_inl.png)

**Full closed loop** (extracted CDAC + extracted comparator), `results/postlayout/sar_summary.txt`:

```
[strongarm comparator, corner tt] measuring top-plate offset ...
Top-plate switch charge-injection offset: -0.102 mV = -0.06 LSB
Running 16 conversions ...
   Vin [V] expected  spice  err
   1.20136      683    682   -1
   0.00078        0      0    0
   0.00253        1      0   -1
   0.44902      255    254   -1
   0.89902      511    510   -1
   0.90078      512    511   -1
   0.90253      513    512   -1
   1.34902      767    766   -1
   1.79726     1022   1021   -1
   1.79902     1023   1022   -1
   1.45976      830    829   -1
   0.15371       87     86   -1
   0.32246      183    182   -1
   0.42617      242    241   -1
   0.32597      185    184   -1
   1.44218      820    819   -1
Constant code shift (comparator offset) = -1 LSB; residual code error after removing it: max |err| = 0 LSB -> PASS
```

### Bug 5: +8 LSB offset from the first comparator layout
The first post-layout closed loop read **every** code exactly 8 LSB high. The
top-plate offset was unchanged (−0.1 mV), so the comparator was suspect. After the
internal nets were labelled so extraction would name them, the matched nodes
differed by up to 4.8 fF (dp/dn 5.05 vs 6.85 fF), which is a ~14 mV StrongARM offset.
Making matched lanes equal in length made it *worse* (they then crossed different
neighbours). The fix was a **mirror-symmetric comparator** (see
[chip.md §3](chip.md#3-comparator-layoutrowcellpy-layoutcomparator_layoutpy)).
The imbalance fell to ≤ 0.5 fF and the offset to +1.3 mV, which is the −1 LSB
constant shift seen above.

## 9. Known limitations

- Comparator noise (thermal / kickback) is not simulated; the model assumes 0.3 mV rms.
- VREF is an ideal source: the code-dependent charge drawn from the reference is not modelled.
- Post-layout extraction is capacitance only (no wire resistance); the CDAC settles in < 1 ns against an 8 ns budget.
- Only the `tt` corner was simulated post-layout; schematic mismatch uses `tt_mm`.
- The Vin switch is a plain transmission gate, not bootstrapped, which limits linearity at high input frequency.
