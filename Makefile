PDK_ROOT ?= $(HOME)/pdk
LIB := $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
export PDK_ROOT

.PHONY: all model rtl synth spice-sar spice-mc figures clean

all: model rtl synth spice-sar figures

model:          ## behavioural model: binary vs split CDAC, mismatch MC, FFT
	python3 model/cdac_model.py --mc 500

rtl:            ## SAR controller, exhaustive 1024-code test
	cd rtl && iverilog -g2012 -o tb.vvp sar_logic.v tb_sar_logic.v && vvp -n tb.vvp

synth:          ## SAR controller -> sky130_fd_sc_hd gates
	cd rtl && yosys -q -l synth.log -p "read_verilog sar_logic.v; synth -top sar_logic; \
	  dfflibmap -liberty $(LIB); abc -liberty $(LIB); opt_clean; stat -liberty $(LIB); \
	  write_verilog -noattr sar_logic_synth.v" && grep -E "Number of cells|Chip area" synth.log | tail -2

spice-sar:      ## transistor-level closed-loop conversions (sky130, tt)
	cd spice && python3 gen_cdac.py sar --n 6

spice-mc:       ## transistor-level bit-weight Monte Carlo (sky130 tt_mm)
	cd spice && python3 gen_cdac.py weights --mc 5

figures:        ## rebuild docs/images from results/
	python3 docs/make_figures.py

clean:
	rm -rf rtl/tb.vvp rtl/*.vcd rtl/synth.log rtl/sar_logic_synth.v spice/*_tb*.spice
