# Paths supplied here are relative to ratio_dse/. Unset options inherit CONFIG.
PYTHON ?= python3
MODELS ?= $(MODEL)
overrides := $(strip $(CONFIG) $(MODELS) $(LENGTHS) $(SCENARIOS) $(RECIPES) $(HARDWARE) $(ALPHA) $(BETA))
CONFIG ?= configs/operator_dse.json
# Keep single-model requests separate even when OUT is omitted.
output_key = $(if $(word 2,$(MODELS)),joint,$(or $(MODELS),$(CONFIG)))
OUT ?= results/$(basename $(notdir $(output_key)))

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

ifneq ($(overrides),)
plot: run
else
plot:
	$(PYTHON) dse/plot_operator_dse.py --result-dir "$(OUT)"
endif

test:
	$(PYTHON) -m unittest discover -s tests -v

help:
	@echo 'make [run|compute|plot|test] MODEL=workloads/models/qwen3_32b.json OUT=results/qwen3_32b'
	@echo 'Optional overrides: MODEL or MODELS, LENGTHS, RECIPES, SCENARIOS, HARDWARE, ALPHA, BETA, PYTHON'
	@echo 'Use space-separated lists. With OUT alone, plot redraws saved data. Input overrides rerun the analysis.'
