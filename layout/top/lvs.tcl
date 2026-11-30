
set ref [readnet spice /home/ttuser/pdk/sky130A/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice]
readnet spice cdac.spice $ref
readnet spice comparator.spice $ref
readnet verilog sar_logic.gl.v $ref
readnet spice sar_adc.top.spice $ref
set lay [readnet spice sar_adc.lay.spice]
lvs "$lay sar_adc" "$ref sar_adc" /home/ttuser/pdk/sky130A/libs.tech/netgen/sky130A_setup.tcl lvs.txt
