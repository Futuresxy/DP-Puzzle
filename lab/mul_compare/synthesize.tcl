# Clockless, flattened comparison. Run from the experiment's private run directory.
if {[catch {
source inputs/resolved.tcl
set_svf -off
set_host_options -max_cores 4
set_app_var sh_command_log_file logs/command.log
set_app_var alib_library_analysis_path work/alib
set_app_var search_path [concat $include_dirs $search_path]
set_app_var target_library $target_dbs
set_app_var link_library [concat [list *] $target_dbs]
set_app_var verilogout_no_tri true
define_design_lib WORK -path work/WORK
set_units -time ns -capacitance pf
set analyze_command [list analyze -format $rtl_language -work WORK]
if {[llength $rtl_defines]} {lappend analyze_command -define $rtl_defines}
eval [concat $analyze_command [list $rtl_sources]]
elaborate $top -work WORK
current_design $top
uniquify
if {![link]} {error "Link failed"}
set_operating_conditions -library $operating_library $operating_condition
set_wire_load_model -name ZeroWireload -library $operating_library
# Identical flattening on both sides, before optimization; no preservation of bank boundaries.
ungroup -all -flatten
source inputs/dc_constraints.tcl
set_fix_multiple_port_nets -all -buffer_constants
if {$multi_vt} {
  set_attribute [get_lib_cells $base_library/*] threshold_voltage_group base
  set_attribute [get_lib_cells $lvt_library/*] threshold_voltage_group lvt
  set_multi_vth_constraint -lvth_groups {lvt} -lvth_percentage $max_lvt_percent -type hard
  set_leakage_optimization true
}
# Area recovery remains subject to the same 1 ns end-to-end constraint.
set_max_area 0
compile_ultra
optimize_netlist -area
compile -incremental_mapping -only_design_rule
change_names -rules verilog -hierarchy
redirect -file reports/check_design.rpt {set design_ok [check_design]}
redirect -file reports/check_timing.rpt {
  check_timing -override_defaults {unconstrained_endpoints loops generic} -verbose
}
report_units > reports/units.rpt
report_area -nosplit > reports/area.rpt
report_qor -significant_digits 9 > reports/qor.rpt
report_timing -from [all_inputs] -to [all_outputs] -delay_type max -max_paths 10 -input_pins -nets -transition_time -capacitance -significant_digits 9 > reports/timing.rpt
report_constraint -all_violators -significant_digits 9 > reports/constraints.rpt
report_port -verbose > reports/ports.rpt
report_reference -hierarchy > reports/reference.rpt
if {$multi_vt} {report_threshold_voltage_group > reports/threshold_voltage_group.rpt}
set unresolved 0
set sequential 0
set lvt_count 0
set total_area 0.0
set cell_file [open reports/cells.tsv w]
puts $cell_file "instance\treference\tlibrary\tarea_um2"
set leaves [get_cells -hierarchical -quiet -filter "is_hierarchical == false"]
foreach_in_collection cell $leaves {
  set ref [get_attribute $cell ref_name]
  set found ""
  foreach lib $target_library_names {
    if {[sizeof_collection [get_lib_cells -quiet $lib/$ref]] == 1} {set found $lib; break}
  }
  if {$found eq ""} {incr unresolved; continue}
  set libcell [get_lib_cells $found/$ref]
  if {[get_attribute $libcell is_sequential]} {incr sequential}
  if {$multi_vt && $found eq $lvt_library} {incr lvt_count}
  set area [get_attribute $libcell area]
  set total_area [expr {$total_area + $area}]
  puts $cell_file "[get_object_name $cell]\t$ref\t$found\t$area"
}
close $cell_file
set paths [get_timing_paths -from [all_inputs] -to [all_outputs] -delay_type max -max_paths 1]
if {[sizeof_collection $paths] != 1} {error "Missing combinational timing path"}
set worst [index_collection $paths 0]
set unconstrained 0
foreach_in_collection port [all_outputs] {
  set path [get_timing_paths -to $port -delay_type max -max_paths 1]
  if {[sizeof_collection $path] == 0} {incr unconstrained}
}
set metrics [open reports/metrics.tsv w]
foreach {key value} [list design_check_pass $design_ok \
    area_um2 $total_area cell_count [sizeof_collection $leaves] \
    sequential_cells $sequential unmapped_cells $unresolved \
    hierarchy_cells [sizeof_collection [get_cells -hierarchical -quiet -filter "is_hierarchical == true"]] \
    clocks [sizeof_collection [get_clocks -quiet *]] \
    unconstrained_outputs $unconstrained lvt_cells $lvt_count \
    input_bits [sizeof_collection [all_inputs]] output_bits [sizeof_collection [all_outputs]] \
    delay_ns [get_attribute $worst arrival] slack_ns [get_attribute $worst slack] \
    startpoint [get_object_name [get_attribute $worst startpoint]] \
    endpoint [get_object_name [get_attribute $worst endpoint]]] {
  puts $metrics "$key\t$value"
}
close $metrics
write -format verilog -hierarchy -output netlist/${top}_mapped.v
write -format ddc -hierarchy -output netlist/${top}.ddc
write_sdc netlist/${top}.sdc
if {!$design_ok || $unresolved || $sequential || $unconstrained} {
  error "Invalid combinational mapping; inspect reports"
}
puts "MUL_COMPARE_SYNTHESIS_COMPLETE"
} error_text]} {
  puts stderr "MUL_COMPARE_FAILED: $error_text"
  exit 2
}
exit 0
