# Getting started

## Tools

| Tool | Version used | Purpose |
|---|---|---|
| SkyWater sky130 PDK (`sky130A`) | via volare | device models |
| ngspice | 44 (needs XSPICE, the default build) | transistor-level simulation |
| Icarus Verilog | 11+ | RTL simulation |
| Yosys | 0.9+ | synthesis |
| Python 3 | numpy, matplotlib | model, netlist generation, plots |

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
make figures     # rebuild docs/images from the results
make all         # everything above except spice-mc
```

### Options
```bash
python3 model/cdac_model.py --mc 1000 --seed 7
python3 spice/gen_cdac.py sar --n 20 --corner ss         # 20 random extra inputs, slow corner
python3 spice/gen_cdac.py weights --mc 10 --seed 100     # 10 mismatch runs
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
| Switch sizing | `switch_m()` and `analog_core()` in `spice/gen_cdac.py` |
| Resolution | `NB` / `NBITS` (all files), `N` parameter of `sar_logic.v` |
