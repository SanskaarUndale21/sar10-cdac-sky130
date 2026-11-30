# Getting started

## Tools

| Tool | Version used | Purpose |
|---|---|---|
| SkyWater sky130 PDK (`sky130A`) | via volare | device models |
| ngspice | 44 (needs XSPICE, the default build) | transistor-level simulation |
| Icarus Verilog | 11+ | RTL simulation |
| Yosys | 0.9+ | synthesis |
| Python 3 | numpy, matplotlib | model, netlist generation, plots |
| Magic | 8.3.4xx | layout generation, DRC, extraction (PEX) |
| Netgen | 1.5.2xx | LVS |
| KLayout | 0.28+ | layout images (`docs/render_layout.py`) |
| OpenLane 1 (Docker image `efabless/openlane:14b94a6…`) | | SAR controller RTL → GDS |

### Installing the PDK
```bash
pip install volare
volare enable --pdk sky130 --pdk-root ~/pdk <version-hash>
export PDK_ROOT=~/pdk            # gen_cdac.py uses $PDK_ROOT/sky130A
```

### ngspice settings
The sky130 models need `ngbehavior=hsa`. `spice/.spiceinit` sets this, and ngspice
picks it up automatically because the netlists run from the `spice/` folder.

## Running

```bash
make model       # behavioural model  -> results/model/
make rtl         # SAR controller test (iverilog)
make synth       # yosys synthesis, prints cell count / area
make spice-sar   # closed-loop transistor sim -> results/spice/sar_summary.txt
make spice-mc    # mismatch Monte-Carlo     -> results/spice/
make comparator  # comparator offset / hysteresis / delay / Monte Carlo
make openlane    # SAR controller RTL -> GDS (Docker), copies final artifacts
make layout      # CDAC + comparator layout, PEX, full chip with DRC + LVS
make postlayout  # comparator + closed loop + linearity on the extracted layout
make figures     # rebuild docs/images from the results
make all         # model, rtl, synth, spice-sar, figures
```

### Options
```bash
python3 model/cdac_model.py --mc 1000 --seed 7
python3 spice/gen_cdac.py sar --n 20 --corner ss         # 20 random extra inputs, slow corner
python3 spice/gen_cdac.py weights --mc 10 --seed 100     # 10 mismatch runs
python3 spice/gen_cdac.py sar --comp ideal                # ideal comparator instead of StrongARM
python3 spice/gen_cdac.py sar --pex                       # simulate the extracted layout
```

Each conversion takes about 10 s and each Monte-Carlo run about 40 s. Loading the
sky130 model library takes about 14 s per ngspice session.

## Changing the design

Parameters are at the top of each script:

| What | Where |
|---|---|
| Unit cap size | `CU_W`, `CU_L` in `spice/gen_cdac.py`, `UNIT_W/L` in `model/cdac_model.py` |
| VREF / VCM / VDD | `spice/gen_cdac.py` |
| Clock (bit period, sample time) | `TB`, `TS` in `spice/gen_cdac.py` |
| Switch sizing | `switch_nf()` / `cdac_subckt()` in `spice/gen_cdac.py`; keep `nf_of()` in `layout/cdac_layout.py` identical (LVS checks it) |
| Comparator sizes | `spice/comparator.spice` and the `Dev(...)` lists in `layout/comparator_layout.py` (LVS checks they match) |
| Resolution | `NB` / `NBITS` (all files), `N` parameter of `sar_logic.v` |

## Viewing the layout

```bash
layout/view_chip.sh              # full chip (sar_adc) in the Magic GUI
layout/view_chip.sh cdac         # just the CDAC
layout/view_chip.sh comparator   # just the comparator
klayout layout/top/sar_adc.gds   # or the GDS in KLayout
```

Magic keys: `v` fits the view, `z` / `Z` zoom in / out on the box, `x` / `Shift-x`
expand / unexpand the selected cell, `s` selects the cell under the cursor, and
`:drc check` reruns DRC.
