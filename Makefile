PDK_ROOT ?= $(HOME)/pdk
LIB := $(PDK_ROOT)/sky130A/libs.ref/sky130_fd_sc_hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
export PDK_ROOT

OL_IMAGE := efabless/openlane:14b94a668289d8dc42bc15beb55ec9b3877b870c
OL_DIR   ?= $(HOME)/openlane

.PHONY: all model rtl synth spice-sar spice-mc comparator layout openlane postlayout figures clean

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

comparator:     ## comparator characterisation (offset MC, hysteresis, delay)
	cd spice && python3 comp_char.py --mc 8

openlane:       ## SAR controller RTL -> GDS (OpenLane in Docker), then copy the final artifacts
	cd openlane/sar_logic && python3 make_template.py
	docker run --rm -v $(HOME):$(HOME) -v $(OL_DIR):$(OL_DIR) -v $(OL_DIR)/empty:$(OL_DIR)/install \
	  -w $(OL_DIR) -e PDK_ROOT=$(PDK_ROOT) -e PDK=sky130A --user $(shell id -u):$(shell id -g) \
	  $(OL_IMAGE) ./flow.tcl -design $(CURDIR)/openlane/sar_logic -tag run -overwrite
	cd openlane/sar_logic && for d in gds lef def mag; do cp runs/run/results/final/$$d/sar_logic.* final/$$d/; done
	cp openlane/sar_logic/runs/run/results/final/verilog/gl/sar_logic.v openlane/sar_logic/final/verilog/gl/

layout:         ## CDAC + comparator layout, parasitic extraction, full chip (DRC + LVS)
	cd layout && python3 cdac_layout.py && python3 comparator_layout.py && python3 pex.py && python3 top_layout.py

postlayout:     ## comparator + closed loop + linearity on the extracted layout
	cd spice && python3 comp_char.py --pex --mc 0
	cd spice && python3 gen_cdac.py sar --pex --n 6
	cd spice && python3 gen_cdac.py weights --pex --corner tt --mc 1

figures:        ## rebuild docs/images from results/
	python3 docs/make_figures.py
	python3 docs/schematics.py

clean:
	rm -rf rtl/tb.vvp rtl/*.vcd rtl/synth.log rtl/sar_logic_synth.v spice/*_tb*.spice
