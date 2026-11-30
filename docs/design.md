# Design notes — 10-bit capacitive DAC

## 1. Charge-redistribution principle

The CDAC does two jobs at once: it is the **sample-and-hold** and the **DAC**
of the SAR ADC. All capacitors share one top-plate node *x*, which drives the
comparator. Each bottom plate can be switched to `Vin`, `VREF` or `GND`.

![architecture](images/cdac_architecture.png)

### Phases

| Phase | Top plate *x* | Bottom plates | Charge on *x* |
|---|---|---|---|
| Sample | VCM (switch φs,e closed) | Vin | Q = C_tot·(VCM − Vin) |
| Hold | floating (φs,e opens **first**) | Vin (φs opens 1 ns later) | conserved |
| Bit cycle *i* | floating | C_i → VREF, decided bits keep their value, rest → GND | conserved |

Charge conservation on *x* gives

```
V(x) = VCM − Vin + Σ b_k · (C_k / C_tot) · VREF        (C_tot includes dummy + parasitic Cp)
```

Comparator rule: **V(x) < VCM ⇒ DAC ≤ Vin ⇒ keep the bit**, otherwise return
C_i to GND. With a parasitic Cp on *x*, Vin and the DAC are attenuated by the
same factor C_arr / (C_arr + Cp). So Cp reduces the comparator's input swing but
introduces **no gain or linearity error** (the extracted factor here is 0.9916).

### Why bottom-plate sampling
The top-plate switch opens first, while the bottom plates still sit at Vin. Its
channel charge goes onto a node whose potential is always VCM, so the injected
charge is **independent of Vin**: a pure offset. In simulation it is −1.43 mV
(−0.81 LSB), constant within ±2 µV over the whole input range.

### Why go straight from sample to the MSB trial
If all bottom plates first went to GND (a "hold" state), x would drop to
VCM − Vin = −0.9 V for Vin = 1.8 V and forward-bias the NMOS drain junctions.
Starting directly with the MSB at VREF keeps

```
V(x) ∈ [VCM − VREF/2, VCM + VREF/2] = [0, 1.8 V]
```

This touches both rails at the ends of the input range, so **any glitch on a
bottom-plate driver turns into charge loss** (see [verification.md](verification.md)).

## 2. Unit capacitor and array choice

| Parameter | Value | Source |
|---|---|---|
| Device | `sky130_fd_pr__cap_mim_m3_1` | PDK |
| Size | 3 × 3 µm → 20.0 fF | measured in ngspice |
| Matching | σ(C)/C = 2.8 % / √(W·L·mf) → **0.93 %** per unit | PDK model `AGAUSS` term |
| kT/C noise of 20.5 pF | 14 µV rms (0.008 LSB) | √(kT/C) |

### Mismatch requirement
For a binary array the worst DNL is at the mid-code transition (511 → 512),
where the error is the difference between C₉ (512 units) and the sum of all the
others (511 units + dummy):

```
σ(DNL_mid) ≈ √1023 · σ_u  ≈ 32 · 0.93 % ≈ 0.30 LSB
```

That fits a 0.5 LSB target with ~80 % yield, as the Monte-Carlo confirms (82.6 %).

### Split-capacitor array (rejected)
A 5 + 5 split array with bridge capacitor C_a = 32/31 · Cu needs only 65 Cu.
But each MSB-side unit now carries 32 LSB of weight:

```
σ(DNL_mid) ≈ 32 · σ_u · √31  ≈ 1.6 LSB   → missing codes
```

To fix that you would need ~31× larger unit caps, which removes the area
advantage. It is also sensitive to the parasitic Cpy on the LSB-side node:
1 Cu of Cpy already causes 0.92 LSB DNL.

![split parasitic](images/split_cpy_sensitivity.png)

## 3. Switch sizing

The settling of each branch is set by R_on(switch) · C_branch. Scaling the switch
width with the cap size keeps one time constant for every bit:

| Switch | Device | Size per branch of n units |
|---|---|---|
| Vin (transmission gate) | nfet_01v8 + pfet_01v8 | m = max(1, n/2) × (1/0.15 µm N, 2/0.15 µm P) |
| VREF | pfet_01v8 | m = max(1, n/2) × 2/0.15 µm |
| GND | nfet_01v8 | m = max(1, n/2) × 1/0.15 µm |
| Top plate → VCM | TG | N 40 × 5/0.15 µm, P 80 × 5/0.15 µm |

The resulting branch τ is ≈ 0.1 ns. A 20 ns bit cycle (17 ns before the decision)
is more than ln(2¹¹) ≈ 7.6 τ, so every bit settles well below ½ LSB. Since VREF = VDD,
the VREF/GND pair is simply an inverter with split gates, which gives
break-before-make control.

## 4. Timing

| Event | Time |
|---|---|
| φs (bottom) and φs,e (top) high | 0 – 40 ns (φs,e falls at 39 ns) |
| `conv` rises | 40.5 ns |
| Trial pulse for bit *b* (cycle k = 9 − b) | 40.5 + 20k − 0.3 ns … +20 ns − 0.6 ns |
| Comparator decision for bit *b* | 3 ns before the end of its cycle |
| Conversion done | 240.5 ns |

These offsets of a few hundred ps are **required, not cosmetic**: they ensure
that (a) `gnd_en` never glitches when conversion starts, (b) a rejected bit
leaves VREF before the next trial bit rises, and (c) the latched decision is
stable before the trial pulse ends.

## 5. SAR controller

`rtl/sar_logic.v` is a 4-state FSM (IDLE → SAMPLE → CONV × N → DONE) with a
one-hot `ring` register pointing at the bit under test:

```verilog
code <= (cmp_keep ? code : (code & ~ring)) | (ring >> 1);   // resolve + next trial
ring <= ring >> 1;
```

`ref_en = conv ? code : 0` and `gnd_en = conv ? ~code : 0`. The MSB trial is
loaded into `code` during SAMPLE, so `code` is already stable when `conv` rises.
This is the RTL form of the glitch fix described in verification.md.
Synthesis with sky130_fd_sc_hd gives 111 cells / 1466 µm².
