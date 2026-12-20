PYTHON ?= python

# On Windows use cmd.exe by default so the targets do not depend on an MSYS sh
# being able to create shared-memory objects.  On POSIX the normal shell is kept.
ifeq ($(OS),Windows_NT)
SHELL := cmd.exe
.SHELLFLAGS := /c
endif

.PHONY: data sql analyze network experiment attribution thresholds repurchase alerts quality dashboard test demo all clean-outputs check-env oneclick

data:
	$(PYTHON) scripts/generate_data.py
	$(PYTHON) scripts/build_db.py

sql:
	$(PYTHON) scripts/run_sql.py

analyze:
	$(PYTHON) scripts/run_all.py

network:
	$(PYTHON) scripts/run_network.py

experiment:
	$(PYTHON) scripts/run_experiment.py

attribution:
	$(PYTHON) scripts/run_attribution.py

thresholds:
	$(PYTHON) scripts/run_thresholds.py

repurchase:
	$(PYTHON) scripts/run_repurchase.py

alerts:
	$(PYTHON) scripts/run_alerts.py

quality:
	$(PYTHON) scripts/run_quality.py

dashboard:
	$(PYTHON) scripts/build_dashboard.py

test:
	$(PYTHON) -m pytest -q

demo:
	$(PYTHON) scripts/run_demo.py

all: data sql analyze dashboard test demo

oneclick:
	$(PYTHON) run_all.py

check-env:
	$(PYTHON) scripts/check_env.py

clean-outputs:
	$(PYTHON) scripts/clean_outputs.py
