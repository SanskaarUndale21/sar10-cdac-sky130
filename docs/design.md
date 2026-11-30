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
charge is **independent of Vin**: a pure offset, constant within ±2 µV over the
whole input range. In simulation it was −1.43 mV (−0.81 LSB) with the first,
oversized top switch, and is −0.1 mV (−0.06 LSB) with the final 16 µm / 32 µm switch.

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
| Vin (transmission gate) | nfet_01v8 + pfet_01v8 | nf = max(1, n/32) fingers × (2/0.15 µm N, 4/0.15 µm P) |
| VREF | pfet_01v8 | nf × 4/0.15 µm |
| GND | nfet_01v8 | nf × 2/0.15 µm |
| Top plate → VCM | TG | N 8 × 2/0.15 µm, P 8 × 4/0.15 µm |

The total width is units/16 µm (N), so the MSB switch is 32 µm. The worst branch
τ is < 1 ns, and a bit cycle leaves 8 ns before the comparator fires, so every bit
settles far below ½ LSB. (The first version used units/2 µm: 8× oversized, with
256-finger devices that a layout could not hold.)
Because the top-plate switch is small, its charge-injection offset is only −0.1 mV.
Since VREF = VDD, the VREF/GND pair is an inverter with split gates, which gives
break-before-make control.

## 4. Timing

| Event | Time |
|---|---|
| φs (bottom) and φs,e (top) high | 0 – 40 ns (φs,e falls at 39 ns) |
| `conv` rises | 40.5 ns |
| Trial pulse for bit *b* (cycle k = 9 − b) | 40.5 + 20k − 0.3 ns … +20 ns − 0.6 ns |
| Comparator evaluates (StrongARM clock high) | 8 ns … 19.5 ns into each cycle |
| Decision latched by the SAR flip-flop | 3 ns before the end of its cycle |
| Conversion done | 240.5 ns |

(These are the transistor-level testbench timings. The RTL uses the same
order with 10 ns clock phases: DAC settles while `clk` is high, the comparator
evaluates while `clk` is low, and the decision is taken at the next rising edge.)

These offsets of a few hundred ps are **required, not cosmetic**: they ensure
that (a) `gnd_en` never glitches when conversion starts, (b) a rejected bit
leaves VREF before the next trial bit rises, and (c) the latched decision is
stable before the trial pulse ends.

## 5. Comparator

![comparator layout](images/layout/comparator.png)

`spice/comparator.spice` is a StrongARM latch followed by two inverters and a
NOR SR latch:

| Device | Size (W/L µm) | Role |
|---|---|---|
| M0a, M0b | 2/0.6 each, in parallel (= 2/0.3) | tail. Deliberately weak, so the input pair *integrates* the input difference instead of collapsing in 150 ps |
| M1, M2 | 2 × 4/0.3 | input pair: `inp` = VCM, `inn` = x |
| M3/M4, M5/M6 | 2/0.15 | cross-coupled NMOS / PMOS latch |
| M7–M10 | 2/0.15 | reset of dp, dn, outp_l, outn_l |
| IS, IR | inverters | isolate the latch core from the SR latch |
| NOR SR latch | 2/0.15 N, 4/0.15 P | holds the decision through the reset phase |

* **Timing:** the comparator is clocked by `comp_clk = conv & ~clk`. The DAC settles
  while `clk` is high, the comparator evaluates while `clk` is low, and the SR
  latch output `q` (= keep bit) is sampled at the next rising edge.
* **Why the buffers:** a NAND SR latch hung directly on the core loads the two
  outputs with gate capacitance that depends on the *previous* decision. That
  gives a history-dependent offset, found in simulation as wrong decisions at
  ±1 mV. With identical inverter loads both sides always see the same capacitance.
* **Results:**

| | Schematic | Post-layout |
|---|---|---|
| Systematic offset | ≈ 0 (±0.025 mV) | +1.3 mV |
| Hysteresis / memory | < 0.05 mV | < 0.05 mV |
| Decision delay (clk → q, 5 mV input) | 0.46 ns | 1.17 ns |
| Random offset (8-run MC, `tt_mm`) | σ = 6.3 mV | – |

Every offset is a constant input-referred ADC offset: it shifts all codes
equally and has no effect on DNL/INL. It is removed by the usual offset
calibration. A larger input pair would reduce the random part (σ ∝ 1/√(WL)).

## 6. SAR controller

`rtl/sar_logic.v` is a 4-state FSM (IDLE → SAMPLE → CONV × N → DONE) with a
one-hot `ring` register pointing at the bit under test:

```verilog
code <= (cmp_keep ? code : (code & ~ring)) | (ring >> 1);   // resolve + next trial
ring <= ring >> 1;
```

The analog interface is driven directly by the controller:

| Output | Meaning |
|---|---|
| `sn` / `sp` | Vin transmission gate (complementary) |
| `tn` / `tp` | top-plate transmission gate. It falls on the clock *negedge* of the last sample cycle, half a cycle before the bottom plates are released (bottom-plate sampling) |
| `rp_n[i]` = `~(conv & code[i])` | VREF pmos gate, active low |
| `gn[i]` = `conv & ~code[i]` | GND nmos gate |
| `gn_dum` | dummy unit cap to GND during conversion |
| `comp_clk` = `conv & ~clk` | comparator evaluate phase |

The MSB trial is loaded into `code` during SAMPLE, so `code` is already stable
when `conv` rises. This is the RTL form of the glitch fix described in
verification.md. Hardened with OpenLane at 50 MHz, the controller has
185 cells, setup slack +3.58 ns and hold slack +0.14 ns.
