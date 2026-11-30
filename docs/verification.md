# Verification report

| # | Level | Testbench | Result |
|---|---|---|---|
| 1 | Behavioural | `model/cdac_model.py`: ideal sanity check | binary & split exact (DNL = INL = 0) |
| 2 | Behavioural | 500-run mismatch Monte-Carlo | binary 0.32 LSB DNL, 82.6 % yield; split fails |
| 3 | Behavioural | sine FFT with mismatch + kT/C + comparator noise | SNDR 60.3 dB, ENOB 9.73, SFDR 76 dBc |
| 4 | Transistor | `gen_cdac.py sar`: 16 closed-loop conversions | **16/16 bit-exact** (after offset) |
| 5 | Transistor | `gen_cdac.py weights`: tt_mm Monte-Carlo | DNL 0.20–0.34, INL 0.17–0.27 LSB |
| 6 | RTL | `tb_sar_logic.v`: all 1024 codes + no ref/gnd overlap | **PASS, 0 errors** |
| 7 | Synthesis | yosys → sky130_fd_sc_hd | 111 cells, 1466 µm² |

## 1. Behavioural model

The model builds the cap array, solves the nodal charge equations exactly
(including the bridge cap and the parasitics Cpx and Cpy), runs an ideal-comparator
SAR on a 64-points-per-code ramp, and computes histogram DNL and end-point INL.

![MC sample](images/model_dnl_inl_binary_vs_split.png)
![MC histograms](images/mc_histograms.png)
![FFT](images/model_fft.png)

## 2. Transistor-level closed-loop conversion

**Setup.** All capacitors are sky130 MIM and every switch is a sky130 1.8 V device.
The comparator is an ideal B-source and the SAR logic is XSPICE digital
(`d_dff`, `d_and`, `d_or`, `d_nand` with bridges). One ngspice session runs
`alter Vin` and `tran` for each input. Inputs sit in the middle of a code
((k + 0.5) LSB), so every comparison has ±0.5 LSB of margin.

![timing](images/sar_timing.png)
![binary search](images/sar_binary_search.png)

**Result** (`results/spice/sar_summary.txt`):

```
   Vin [V]  ideal  spice  err  Vos[mV]
   1.20147    683    684    1   -1.426
   0.00088      0      1    1   -1.424
   0.00264      1      2    1   -1.424
   0.44912    255    256    1   -1.425
   0.89912    511    512    1   -1.427
   0.90088    512    513    1   -1.427
   0.90264    513    514    1   -1.427
   1.34912    767    768    1   -1.426
   1.79736   1022   1023    1   -1.425
   1.79912   1023   1023    0   -1.425
   ...
Top-plate switch charge-injection offset: -1.426 mV = -0.81 LSB
Code error vs ideal + measured offset: max |err| = 0 LSB -> PASS
```

The +1 on every code is fully explained by the measured −0.81 LSB offset, which
acts like a larger input. Code 1023 saturates. The offset is the same for every
input (±2 µV), as bottom-plate sampling should give.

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
| seed 1 | 0.20 LSB | 0.27 LSB | 511.93 LSB | 0.9916 |
| seed 2 | 0.34 LSB | 0.25 LSB | 512.03 LSB | 0.9916 |
| seed 3 | 0.20 LSB | 0.17 LSB | 512.08 LSB | 0.9916 |

The gain of 0.9916 is the attenuation from switch junction capacitance on x. It
affects only the comparator's input swing (see design.md §1).

## 5. RTL

`rtl/tb_sar_logic.v` connects the controller to a real-valued CDAC/comparator model.
It converts every mid-code input from 0 to 1023 and checks `dout == code`, and on
every clock it checks that `ref_en & gnd_en == 0`.

```
SAR logic test: 1024 codes checked, 0 errors -> PASS
```

## 6. Known limitations

- The comparator is ideal: no noise, offset, kickback or metastability.
- VREF is an ideal source: the code-dependent charge drawn from the reference is not modelled.
- Simulation is schematic level only: no layout parasitics (Cpx is just the switch junction caps).
- The Vin switch is a plain transmission gate, not bootstrapped, which limits linearity at high input frequency.
