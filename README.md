# 10-bit SAR ADC Capacitive DAC — SkyWater sky130

![PDK](https://img.shields.io/badge/PDK-SkyWater%20sky130-1f3b73)
![ngspice](https://img.shields.io/badge/ngspice-44%20%2B%20XSPICE-e07b00)
![Verilog](https://img.shields.io/badge/RTL-Verilog%20%7C%20iverilog%20%7C%20yosys-2a8a3a)
![Python](https://img.shields.io/badge/model-Python%20%2F%20numpy-555555)

A mixed-signal VLSI project: the **charge-redistribution capacitive DAC (CDAC)** of a
10-bit successive-approximation ADC. It is designed in the open-source SkyWater
130 nm PDK and verified at three levels of abstraction: a behavioural model,
transistor-level SPICE, and synthesisable RTL.

<p align="center"><img src="docs/images/cdac_architecture.png" width="900"></p>

## Highlights

| | |
|---|---|
| **Resolution / range** | 10 bit, 0 – 1.8 V single-ended, LSB = 1.758 mV |
| **Array** | binary-weighted, 1024 × 20 fF sky130 MIM unit caps (≈ 20.5 pF) |
| **Sampling** | bottom-plate, top plate reset to VCM = 0.9 V |
| **Speed** | 40 ns sample + 10 × 20 ns bit cycles ≈ 4 MS/s |
| **Linearity (500-run MC)** | mean max\|DNL\| **0.32 LSB**, max\|INL\| **0.24 LSB** |
| **SNDR / ENOB (model, mismatch + noise)** | **60.3 dB / 9.73 bit** |
| **Transistor-level conversions** | **16/16 bit-exact** after the −0.81 LSB top-switch offset |
| **SAR controller** | 1024/1024 codes pass, 111 sky130 std cells, 1466 µm² |

## How a conversion works

The SAR logic does a binary search. Each cycle it tries one more bit on the
DAC and asks the comparator whether that trial is above or below the sampled
input. This is the real waveform from the transistor-level simulation:

<p align="center"><img src="docs/images/sar_binary_search.png" width="820"></p>
<p align="center"><img src="docs/images/sar_timing.png" width="820"></p>

## Key result — why binary-weighted and not split-capacitor?

The split (bridge) array uses **16× less capacitance**, but each MSB unit then
weighs 32 LSB. With sky130 MIM matching (σ = 2.8 %·µm) its mismatch error lands
straight in the MSB transitions:

<p align="center"><img src="docs/images/model_dnl_inl_binary_vs_split.png" width="820"></p>
<p align="center"><img src="docs/images/mc_histograms.png" width="720"></p>

| 500-run Monte-Carlo | Total C | mean max\|DNL\| | mean max\|INL\| | yield (DNL & INL < 0.5 LSB) |
|---|---|---|---|---|
| **Binary (this design)** | 1024 Cu | **0.32 LSB** | **0.24 LSB** | **82.6 %** |
| Split 5 + 5 | 65 Cu | 1.41 LSB | 1.25 LSB | 0.8 % |

At 10 bit in sky130 the CDAC is **matching-limited, not noise-limited**: the
kT/C noise of 20 pF is only 14 µV. Details are in [docs/design.md](docs/design.md).

## Transistor-level linearity (sky130 `tt_mm`, mismatch on)

<p align="center"><img src="docs/images/spice_dnl_inl.png" width="760"></p>

Each bit weight is extracted from the real netlist with the PDK mismatch models on.
Over 3 Monte-Carlo runs: max|DNL| 0.20 – 0.34 LSB and max|INL| 0.17 – 0.27 LSB,
which agrees with the behavioural model.

## Bugs found by closed-loop verification

Three real failures only appeared once real switches and digital logic drove
the array. Each one was a ~1 ns timing problem that pushed the top plate past a
supply rail, forward-biased a switch junction and destroyed charge:

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 1 | Full scale reads −9 LSB | `conv` and the MSB trial rose together, so the `gnd_en` glitch grounded the MSB | load the MSB trial during SAMPLE |
| 2 | Near-zero input reads +1 LSB extra | make-before-break: x overshot to 2.26 V | drop the rejected bit before raising the next trial |
| 3 | Full scale reads −66 LSB | decision latched after the trial pulse ended | decide 3 ns before the end of the cycle |

The full debug story with waveforms is in [docs/verification.md](docs/verification.md).

## Repository layout

```
sar10_cdac/
├── model/cdac_model.py     behavioural CDAC model: binary vs split, mismatch MC, parasitics, FFT
├── spice/gen_cdac.py       sky130 netlist generator + runner
│                             sar     : closed-loop conversion (XSPICE SAR logic)
│                             weights : bit-weight extraction / Monte-Carlo
├── spice/.spiceinit        ngspice settings required by the sky130 models
├── rtl/sar_logic.v         synthesisable 10-bit SAR controller
├── rtl/tb_sar_logic.v      exhaustive 1024-code testbench with a real-valued CDAC model
├── docs/                   design notes, verification report, figures
└── results/                simulation outputs (summaries, plots)
```

## Quick start

Requires the sky130 PDK, ngspice ≥ 42 with XSPICE, Icarus Verilog, Yosys,
Python 3 with numpy and matplotlib. See [docs/getting_started.md](docs/getting_started.md).

```bash
export PDK_ROOT=~/pdk          # folder that contains sky130A/
make model      # behavioural model + plots             (~10 s)
make rtl        # SAR controller, all 1024 codes         (~1 s)
make synth      # yosys -> sky130_fd_sc_hd               (~2 s)
make spice-sar  # transistor-level closed-loop SAR       (~3 min)
make spice-mc   # transistor-level mismatch Monte-Carlo  (~1 min/run)
make figures    # regenerate docs/images
```

## Documentation

- [docs/design.md](docs/design.md): theory, equations, sizing, architecture trade-offs
- [docs/verification.md](docs/verification.md): every simulation, results, and the bugs found
- [docs/getting_started.md](docs/getting_started.md): tool installation and running the flow

## Roadmap

- [ ] Transistor-level comparator (StrongARM latch + preamp): noise, offset, kickback
- [ ] Bootstrapped input switch
- [ ] Differential array with VCM-based / monotonic switching (512 Cu, rail margin)
- [ ] Common-centroid layout in Magic, PEX, post-layout Monte-Carlo
- [ ] Reference buffer + decoupling model
- [ ] Xschem schematics

## License

Apache-2.0, the same license as the SkyWater sky130 PDK. See [LICENSE](LICENSE).
