# Paths supplied here are relative to ratio_dse/. Unset options inherit CONFIG.
PYTHON ?= python3
CONFIG ?= configs/operator_dse.json
OUT ?= results/operator_dse_v3
MODELS ?= $(MODEL)

args = --config "$(CONFIG)" --output "$(OUT)" \
       $(if $(MODELS),--models $(foreach file,$(MODELS),"$(file)")) \
       $(if $(LENGTHS),--lengths $(foreach n,$(LENGTHS),"$(n)")) \
       $(if $(SCENARIOS),--scenarios $(foreach q,$(SCENARIOS),"$(q)")) \
       $(if $(RECIPES),--recipes "$(RECIPES)") \
       $(if $(HARDWARE),--hardware "$(HARDWARE)") \
       $(if $(ALPHA),--alpha "$(ALPHA)") $(if $(BETA),--beta "$(BETA)")

.PHONY: run compute plot test help
run compute:
	$(PYTHON) dse/run.py $(args) $(if $(filter run,$@),--plot)

plot:
	$(PYTHON) dse/plot_operator_dse.py --result-dir "$(OUT)"

test:
	$(PYTHON) -m unittest discover -s tests -v

help:
	@echo 'make [run|compute|plot|test] CONFIG=configs/operator_dse.json OUT=results/operator_dse_v3'
	@echo 'Optional overrides: MODEL or MODELS, LENGTHS, RECIPES, SCENARIOS, HARDWARE, ALPHA, BETA, PYTHON'
	@echo 'Use space-separated values for MODELS, LENGTHS and SCENARIOS. Plot reads OUT only.'
