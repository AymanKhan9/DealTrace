# Hold one workspace lock across prerequisites, retrieval, verification and generation.
HEAVY := dev-eval eval replay verify smoke test llm-smoke llm-eval \
          v2-smoke v2-dev v2-eval v2-replay v2-verify v2-overnight v2-llm v2-llm-full \
          v3-pilot v3-smoke v3-dev v3-eval v3-verify v3-replay v3-run v4-dev v4-eval v4-report v4-audit v4-ablate
# V5 keeps the local demo node available. Its stages take the same exclusive lock.
VERSION ?= v6
ifneq ($(filter v5 v6,$(VERSION)),)
HEAVY := $(filter-out eval,$(HEAVY))
endif
ifneq ($(filter $(HEAVY),$(MAKECMDGOALS)),)
ifneq ($(DEALTRACE_GUARDED),1)
ifneq ($(filter serve serve-ship stop v2-stop v4-stop,$(MAKECMDGOALS)),)
$(error Run the server and stop commands separately from benchmarks)
endif
WRAP_BENCHMARK := yes
endif
endif
ifeq ($(WRAP_BENCHMARK),yes)
.PHONY: $(MAKECMDGOALS)
$(firstword $(MAKECMDGOALS)):
	bash scripts/resources.sh run make -j1 --no-print-directory $(MAKECMDGOALS)
$(filter-out $(firstword $(MAKECMDGOALS)),$(MAKECMDGOALS)): $(firstword $(MAKECMDGOALS))
else
.NOTPARALLEL:
.PHONY: setup db stop web serve dev-eval eval replay test smoke ui-test ship verify ship-status ship-verify serve-ship
export OPENBLAS_NUM_THREADS=1
export OMP_NUM_THREADS=3
export TOKENIZERS_PARALLELISM=false
PY=.venv/bin/python
setup:
	uv sync --frozen --python 3.12
db:
	bash scripts/resources.sh database demo
stop:
	bash scripts/resources.sh stop demo
web:
	npm --prefix web ci
	npm --prefix web run build
.PHONY: site site-test
site:
	bash scripts/build-browser.sh
	flock -n .cache/benchmark.lock bash scripts/resources.sh app npm --prefix web run demo
	flock -n .cache/benchmark.lock bash scripts/resources.sh app npm --prefix web run build
	flock -n .cache/benchmark.lock bash scripts/resources.sh app npm --prefix web run site
	rm -rf site && cp -r results/dealtrace-site site
site-test:
	flock -n .cache/benchmark.lock bash scripts/resources.sh app $(PY) scripts/check_design.py
serve: setup db web
	bash scripts/resources.sh app $(PY) -m uvicorn dealtrace.api:app --host 127.0.0.1 --port 8731
dev-eval: setup db
	$(PY) -um dealtrace.evaluate
ifeq ($(VERSION),v6)
eval: v6-eval
else ifeq ($(VERSION),v5)
eval: v5-eval
else ifeq ($(VERSION),v4)
eval: v4-eval
else ifeq ($(VERSION),v3)
eval: v3-eval
else ifeq ($(VERSION),v2)
eval: v2-eval
else ifeq ($(VERSION),v1)
eval: setup db
	$(PY) -um dealtrace.evaluate --test
else
$(error VERSION must be v1, v2, v3, v4, v5 or v6)
endif
smoke: setup db
	$(PY) -um dealtrace.evaluate --limit 1
SPLIT ?= test
replay: setup
	$(PY) -m dealtrace.score results/$(SPLIT)
verify: setup
	$(PY) -m dealtrace.official results/$(SPLIT)
test: setup db
	$(PY) -m pytest -q tests/test_dealtrace.py
	bash scripts/resources.sh release
	bash scripts/resources.sh database v2
	$(PY) -m pytest -q --ignore=tests/test_dealtrace.py
ui-test:
	$(PY) scripts/check_ui.py
ship-status: setup
	bash scripts/resources.sh app $(PY) -m dealtrace.ship_graph status
ship-verify: setup
	bash scripts/resources.sh app $(PY) -m dealtrace.ship_graph read
serve-ship: setup web
	DEALTRACE_GRAPH=ship bash scripts/resources.sh app $(PY) -m uvicorn dealtrace.api:app --host 127.0.0.1 --port 8732
ship: setup
	$(PY) -m dealtrace.ship
.PHONY: llm-smoke llm-eval
llm-smoke: setup
	test -f results/smoke/summary.json || $(MAKE) smoke
	bash scripts/resources.sh generate $(PY) -um dealtrace.generate --split smoke --limit 1
llm-eval: setup
	test -f results/test/summary.json || $(MAKE) eval VERSION=v1
	bash scripts/resources.sh generate $(PY) -um dealtrace.generate --split test

.PHONY: v2-smoke v2-dev v2-eval v2-replay v2-verify v2-overnight v2-llm v2-llm-full
v2-smoke: setup v2-db
	bash scripts/v2-job.sh evaluate smoke
v2-dev: setup v2-db
	bash scripts/v2-job.sh evaluate dev
v2-eval: v2-dev
	bash scripts/v2-job.sh evaluate test
v2-replay: setup
	bash scripts/v2-job.sh evaluate test --replay
v2-verify: setup
	$(PY) -um dealtrace.official results/v2-test
v2-llm: v2-eval
	bash scripts/resources.sh generate $(PY) -um dealtrace.generate_v2 --split test --per-category 2
v2-llm-full: v2-eval
	bash scripts/resources.sh generate $(PY) -um dealtrace.generate_v2 --split test --per-category 0
v2-overnight:
	bash scripts/v2-overnight.sh

.PHONY: v2-db v2-stop
v2-db:
	bash scripts/resources.sh database v2
v2-stop:
	bash scripts/resources.sh stop

.PHONY: v3-pilot v3-smoke v3-dev v3-eval v3-verify v3-replay v3-run
v3-pilot: setup v2-db
	$(PY) -um dealtrace.v3.pilot
v3-smoke: setup v2-db
	bash scripts/v3-job.sh smoke
v3-dev: setup v2-db
	bash scripts/v3-job.sh dev
v3-eval: v3-dev
	bash scripts/v3-job.sh test
v3-verify: setup
	$(PY) -um dealtrace.official results/v3-test
v3-replay: setup
	bash scripts/v3-job.sh test --replay
v3-run:
	bash scripts/v3-run.sh

.PHONY: v2-report v3-report v3-ui-test
v2-report:
	$(PY) -m dealtrace.report v2
v3-report:
	$(PY) -m dealtrace.report v3
v3-ui-test:
	$(PY) scripts/check_v2_ui.py --version v3


.PHONY: v4-dev v4-eval v4-report v4-stop v4-audit v4-ablate
v4-stop:
	bash scripts/resources.sh stop v4
v4-dev: setup
	DEALTRACE_V4_NODE=1 bash scripts/v4-eval.sh dev
v4-eval: setup
	DEALTRACE_V4_NODE=1 bash scripts/v4-eval.sh all
v4-audit: setup
	PYTHONPATH=. OMP_NUM_THREADS=1 $(PY) -u scripts/v4_audit.py
v4-ablate: setup
	PYTHONPATH=. OMP_NUM_THREADS=2 $(PY) -u scripts/v4_ablate.py
	PYTHONPATH=. OMP_NUM_THREADS=2 $(PY) -u scripts/v4_controls.py
v4-report: setup
	$(PY) -um dealtrace.timeqa_score report

.PHONY: v6-eval v6-train v6-validation v6-followup v6-replay v6-test v6-verify
v6-train: setup
	bash scripts/v6-bench.sh crossfit
	bash scripts/v6-bench.sh prompts
	bash scripts/v6-bench.sh train
v6-validation: v6-train db
	bash scripts/v6-bench.sh run validation
	bash scripts/v6-bench.sh score validation
	bash scripts/v6-bench.sh screen txt <dealtrace/nda/example.txt >results/v6-example.part && mv results/v6-example.part results/v6-example.json
v6-followup: v6-validation
	test -s results/v5-integrity.json || make --no-print-directory VERSION=v5 v5-eval
	bash scripts/v6-bench.sh run test
	bash scripts/v6-bench.sh score test
v6-eval: v6-followup v6-replay
v6-replay:
	bash scripts/v6-bench.sh score validation
	bash scripts/v6-bench.sh score test
	bash scripts/v6-bench.sh report
	bash scripts/v6-bench.sh pack
v6-test:
	bash scripts/resources.sh app $(PY) -m pytest -q tests/test_bench5.py tests/test_bench6.py
	node --test web/tests/nda.mjs
v6-verify:
	bash scripts/resources.sh app $(PY) -m dealtrace.nda.verify "$(SOURCE)" "$(EXPORT)"

.PHONY: v5-eval v5-impact v5-contracts v5-report v5-replay v5-bench-test
v5-impact: setup db
	test -f results/v5-impact/summary.json || bash scripts/v5-bench.sh impact
	bash scripts/v5-bench.sh check --split impact
v5-contracts: setup db
	bash scripts/v5-bench.sh public dev
	bash scripts/v5-bench.sh public test
v5-eval: v5-impact v5-contracts v5-report
v5-replay: v5-report
v5-report:
	bash scripts/v5-bench.sh check
	bash scripts/v5-bench.sh report
	bash scripts/v5-bench.sh pack
v5-bench-test:
	bash scripts/resources.sh app $(PY) -m pytest -q tests/test_bench5.py

.PHONY: v5-test v5-live-test v5-ui-test v5-verify
v5-test:
	@mkdir -p .cache
	flock -n .cache/benchmark.lock bash scripts/resources.sh app $(PY) -m pytest -q tests/test_desk.py tests/test_inbox.py tests/test_ship_graph.py
	node --test web/tests/*.mjs
v5-live-test: db
	flock -n .cache/benchmark.lock bash scripts/resources.sh app env DESK_LIVE=1 $(PY) -m pytest -q tests/test_desk.py
v5-ui-test: db
	flock -n .cache/benchmark.lock bash scripts/resources.sh app npm --prefix web run build
	flock -n .cache/benchmark.lock bash scripts/resources.sh app env PYTHONPATH=. $(PY) scripts/check_desk.py
v5-verify:
	$(PY) -m dealtrace.desk.verify "$(ZIP)"
endif
