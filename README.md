# 10-bit SAR ADC in SkyWater sky130: from model to DRC/LVS-clean GDS

![PDK](https://img.shields.io/badge/PDK-SkyWater%20sky130-1f3b73)
![DRC](https://img.shields.io/badge/Magic%20DRC-0%20errors-2a8a3a)
![LVS](https://img.shields.io/badge/Netgen%20LVS-match-2a8a3a)
![ngspice](https://img.shields.io/badge/ngspice-44%20%2B%20XSPICE-e07b00)
![OpenLane](https://img.shields.io/badge/digital-OpenLane-555555)

A complete **mixed-signal VLSI chip**: a 10-bit successive-approximation ADC
built around a **charge-redistribution capacitive DAC**, designed in the
open-source SkyWater 130 nm PDK. It goes from a Python behavioural model, through
transistor-level and post-layout SPICE, to a **DRC-clean, LVS-matched full-chip
GDS** (197.8 × 308 µm). The layout is produced entirely by scripts.

<p align="center"><img src="docs/images/layout/sar_adc_annotated.png" width="900"></p>

## The chip

| Block | Implementation | Size | DRC | LVS |
|---|---|---|---|---|
| **CDAC**: 1024 × 20 fF MIM, bottom-plate switches, top-plate switch | custom layout, Python → Magic | 171 × 207 µm | 0 | match |
| **Comparator**: StrongARM + buffers + NOR SR latch | custom, mirror-symmetric channel router | 110 × 33 µm | 0 | match |
| **SAR controller** | Verilog → OpenLane (185 std cells, 50 MHz) | 130 × 70 µm | 0 | 0 errors |
| **`sar_adc` top level** | scripted integration and routing | **197.8 × 308 µm = 0.061 mm²** | **0** | **"Circuits match uniquely"** |

**Start here:** [docs/REPORT.md](docs/REPORT.md) has every schematic, layout view and result in one document.

Final GDS: [`layout/top/sar_adc.gds`](layout/top/sar_adc.gds). The physical design is
described in [docs/chip.md](docs/chip.md).

## Specification and results

| | |
|---|---|
| Resolution / range | 10 bit, 0 – 1.8 V single-ended, LSB = 1.758 mV |
| Supply / references | VDD = VREF = 1.8 V, VCM = 0.9 V |
| Conversion | 2 sample cycles + 10 bit cycles at 50 MHz → ≈ 3.8 MS/s |
| CDAC | binary-weighted, 32 × 32 common-centroid MIM array, 20.5 pF |
| Linearity, mismatch Monte Carlo (500 runs, model) | mean max\|DNL\| **0.32 LSB**, max\|INL\| **0.24 LSB** |
| Linearity, **post-layout** (extracted parasitics) | max\|DNL\| **0.14 LSB**, max\|INL\| **0.09 LSB** |
| Closed-loop conversions, schematic and **post-layout** | **16/16 bit-exact** after removing a constant offset |
| Comparator (post-layout) | offset +1.3 mV, decision in 1.2 ns, no hysteresis |
| SNDR / ENOB (model, mismatch + kT/C + comparator noise) | 60.3 dB / 9.73 bit |
| Controller signoff | setup slack +3.58 ns, hold slack +0.14 ns, 0 antenna violations |

## How a conversion works

The SAR logic does a binary search. Each cycle it puts one more trial bit on
the DAC, and the comparator decides whether that trial is above or below the
sampled input:

<p align="center"><img src="docs/images/sar_binary_search.png" width="820"></p>
<p align="center"><img src="docs/images/sar_timing.png" width="820"></p>

<p align="center"><img src="docs/images/cdac_architecture.png" width="860"></p>

## Design decisions backed by simulation

**1. Binary-weighted rather than split-capacitor CDAC.** The split array needs 16×
less capacitance, but each MSB unit then weighs 32 LSB. With sky130 MIM matching
(σ = 2.8 %·µm) the DNL fails. At 10 bit in sky130 the CDAC is matching-limited,
not kT/C-limited.

<p align="center"><img src="docs/images/model_dnl_inl_binary_vs_split.png" width="800"></p>

| 500-run Monte Carlo | Total C | mean max\|DNL\| | mean max\|INL\| | yield (DNL & INL < 0.5 LSB) |
|---|---|---|---|---|
| **Binary (this design)** | 1024 Cu | **0.32 LSB** | **0.24 LSB** | **82.6 %** |
| Split 5 + 5 | 65 Cu | 1.41 LSB | 1.25 LSB | 0.8 % |

**2. A mirror-symmetric comparator layout.** Post-layout simulation of the
first comparator layout showed a **+8 LSB offset**. Extraction traced it to up to
4.8 fF imbalance between matched nodes, caused by asymmetric routing. Rebuilding
the cell mirror-symmetric, with shared or shielded lanes for matched pairs, cut
the imbalance to ≤ 0.5 fF and the offset from ~14 mV to 1.3 mV:

<p align="center"><img src="docs/images/postlayout_summary.png" width="900"></p>

## Bugs found by verification

| # | Where | Symptom | Root cause | Fix |
|---|---|---|---|---|
| 1 | closed-loop SPICE | full scale reads −9 LSB | `conv` and the MSB trial rose together, so a `gnd_en` glitch grounded the MSB and x hit −0.75 V | load the MSB trial during SAMPLE (RTL) |
| 2 | closed-loop SPICE | near-zero input reads +1 LSB | make-before-break: x overshot to 2.26 V | drop the rejected bit before raising the next trial |
| 3 | closed-loop SPICE | full scale reads −66 LSB | decision latched after the trial pulse ended | decide 3 ns before the end of the cycle |
| 4 | comparator SPICE | wrong decisions at ±1 mV | tail too strong (input pair collapsed in 150 ps); a NAND latch loaded the core with history-dependent capacitance | weak tail; buffered NOR SR latch |
| 5 | post-layout SPICE | +8 LSB offset | asymmetric comparator routing | mirror-symmetric layout (above) |
| 6 | full-chip LVS | VPWR open, `dout` pins missing | power-strap coordinates not offset to the block's position; Tcl expanded `dout[0]` | fixed in `top_layout.py` / `maglib.py` |

The full debug stories are in [docs/verification.md](docs/verification.md).

## Repository layout

```
sar10_cdac/
├── model/cdac_model.py         behavioural CDAC model: binary vs split, mismatch MC, FFT
├── spice/
│   ├── gen_cdac.py             sky130 netlists + runner (sar | weights, --pex for post-layout)
│   ├── cdac.spice              CDAC subcircuit (generated; LVS reference)
│   ├── comparator.spice        StrongARM comparator + SR latch
│   └── comp_char.py            comparator offset / hysteresis / delay / Monte Carlo
├── rtl/                        SAR controller + exhaustive testbench
├── layout/
│   ├── maglib.py               Python -> Magic layout layer (devices, vias, ports)
│   ├── rowcell.py              mirror-symmetric two-row channel router
│   ├── cdac_layout.py          CDAC generator (array + switch bank)
│   ├── comparator_layout.py    comparator generator
│   ├── top_layout.py           full-chip integration, DRC, LVS
│   ├── pex.py                  parasitic extraction
│   └── {cdac,comparator,top}/  generated GDS / Magic views + DRC/LVS reports
├── openlane/sar_logic/         OpenLane config, DEF pin template, final artifacts
├── docs/                       design, verification, chip docs + figures
└── results/                    simulation summaries and plots
```

## Reproduce

Tools needed: the sky130 PDK, ngspice ≥ 42 (XSPICE), Magic, Netgen, KLayout,
OpenLane (Docker), Icarus Verilog, Yosys, and Python 3 with numpy and matplotlib.
See [docs/getting_started.md](docs/getting_started.md).

```bash
export PDK_ROOT=~/pdk
make model rtl synth            # model, RTL test, quick synthesis
make spice-sar spice-mc         # transistor-level verification
make layout                     # CDAC + comparator layout, PEX, full chip (DRC + LVS)
make postlayout                 # post-layout closed loop + linearity
make figures                    # regenerate docs/images
```

## Documentation

- **[docs/REPORT.md](docs/REPORT.md): the complete illustrated report, with every schematic, layout image and result in one document**
- [docs/design.md](docs/design.md): theory, equations, sizing, timing, comparator design
- [docs/chip.md](docs/chip.md): physical design of every block and the top level
- [docs/verification.md](docs/verification.md): every simulation, results, and the bugs found
- [docs/getting_started.md](docs/getting_started.md): tools and running the flow

## Roadmap

- [x] Transistor-level StrongARM comparator
- [x] Common-centroid CDAC layout, PEX, post-layout simulation
- [x] OpenLane controller and full-chip DRC/LVS
- [ ] Pad ring + ESD, KLayout DRC and metal fill for a shuttle submission
- [ ] Bootstrapped input switch
- [ ] Differential array with VCM-based / monotonic switching (512 Cu, rail margin)
- [ ] Offset calibration and a reference buffer

## License

Apache-2.0, the same license as the SkyWater sky130 PDK. See [LICENSE](LICENSE).
