# Open the full sar_adc chip in Magic (called by view_chip.sh)
set here [file dirname [file normalize [info script]]]
addpath $here/cdac
addpath $here/comparator
addpath $here/devlib
addpath $here/../openlane/sar_logic/final/mag
load sar_adc
select top cell
expand
view
puts "sar_adc loaded: press 'v' to fit the view, 'x'/'shift-x' to expand/unexpand cells,"
puts "'z'/'Z' to zoom, ':drc check' to run DRC"
