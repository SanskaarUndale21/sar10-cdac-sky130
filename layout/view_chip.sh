#!/bin/bash
# Open the full 10-bit SAR ADC chip (layout/top/sar_adc.mag) in the Magic GUI.
# Usage:  layout/view_chip.sh [cell]      cell = sar_adc (default) | cdac | comparator
HERE="$(cd "$(dirname "$0")" && pwd)"
export PDK_ROOT="${PDK_ROOT:-$HOME/pdk}"
CELL="${1:-sar_adc}"
case "$CELL" in
  sar_adc)    DIR="$HERE/top" ;;
  cdac)       DIR="$HERE/cdac" ;;
  comparator) DIR="$HERE/comparator" ;;
  *) echo "unknown cell $CELL"; exit 1 ;;
esac
cd "$DIR"
sed "s/^load sar_adc/load $CELL/" "$HERE/view_chip.tcl" > /tmp/view_${CELL}_$$.tcl
sed -i "s#^set here .*#set here $HERE#" /tmp/view_${CELL}_$$.tcl
exec magic -d XR -rcfile "$PDK_ROOT/sky130A/libs.tech/magic/sky130A.magicrc" /tmp/view_${CELL}_$$.tcl
