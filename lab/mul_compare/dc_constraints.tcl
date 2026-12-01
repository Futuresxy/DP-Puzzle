# Common combinational constraints for the two frozen multiplier-only tops.
# Both selected N12/N22 profiles use ns and pF. Time datatype and enable too.
set_input_transition 0.10 [all_inputs]
set_load 0.01 [all_outputs]
set_max_delay 1.0 -from [all_inputs] -to [all_outputs]
