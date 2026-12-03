# Presentation pipeline: model check -> EVL validation -> YAML IR -> Python services -> running demo.
# `make all` runs every offline step; `make demo` runs the OrderApplication example in Docker.
#
# Models used:
#   MODEL      the good model (order demo). Checked, validated by EVL, turned into the IR.
#   BAD_MODEL  a model that breaks the rules (booking). EVL must reject it.
#   example/   `make generate` writes the app from the IR as a skeleton of stubs; the route to
#              paste in for the demo is in example/README.md.
# Override paths with e.g. `make all PAPYRUS_PLUGINS=/path/to/plugins`.
# Each step prints one line; full output is in .build/logs/. `VERBOSE=1` streams it instead.

PAPYRUS_PLUGINS ?= $(HOME)/Applications/papyrus-7.1/Papyrus/plugins
MODEL           ?= MicroServiceModels/OrderMicroserviceDemo.uml
BAD_MODEL       ?= MicroServiceModels/MicroServiceModels.uml
IR              := output/system.yaml
# The generator replaces these whole every run and never touches the hand-written package.
GENERATED_CODE  := example/order-application/order_application_generated example/compose.yaml
# Created once as stubs and never overwritten, so code pasted in for the demo survives.
CLIENT_CODE     := example/order-application/order_application
# Present only while CustomerRouter.get_customer is still the generated stub.
STUB_MARKER     := raise NotImplementedOperation('CustomerRouter.get_customer')
NEGATIVE_IR     := .build/negative/system.yaml
EXAMPLE         := example
COMPOSE         := docker compose -f $(EXAMPLE)/compose.yaml
SECRET          := $(EXAMPLE)/secrets/order-database-password
API             := http://127.0.0.1:1000
STEP            := sh tools/step.sh
ANT             := ant -f build.xml -Depsilon.plugins=$(PAPYRUS_PLUGINS)

export PAPYRUS_PLUGINS
export EPSILON_PLUGINS := $(PAPYRUS_PLUGINS)

# $(shell) captures stdout, so test stderr to see whether we are writing to a terminal.
ifeq ($(NO_COLOR)$(shell test -t 2 || echo no),)
BOLD  := \033[1m
DIM   := \033[2m
GREEN := \033[32m
RED   := \033[31m
CYAN  := \033[36m
RESET := \033[0m
endif

header = printf '\n$(BOLD)$(CYAN)%s$(RESET)\n' '$(1)'

# Summaries read a step's log on stdin and print one short line (see tools/step.sh).
SUM_CHECK    = sed -n "s/.*(\([0-9]* stereotype applications\)).*/$(notdir $(MODEL)): \1/p"
SUM_PASSED   = sed -n "s/^Passed \([0-9]* [a-z ]*cases\).*/\1 passed (built-in test models)/p"
SUM_EVL      = sed -n "s/^Passed \([0-9]*\) behavioral cases; all \([0-9]*\) constraints.*/\1 cases, all \2 constraints covered/p"
SUM_IR       = sed -n "s/.*Errors : \([0-9]*\).*/$(notdir $(MODEL)): \1 errors, wrote $(subst /,\/,$(IR))/p"
SUM_GENERATE = echo "$$(find $(GENERATED_CODE) -type f -not -path "*/__pycache__/*" | wc -l | tr -d " ") generated files in $(EXAMPLE)/; your code in order_application/ kept"
SUM_PYTEST   = grep -o "[0-9]* passed"
SUM_LINT     = sed -n "s/^\([0-9]*\) files already formatted/\1 files: ruff, format, ty clean/p"
SUM_NEGATIVE = sed -n "s/^SUMMARY /$(notdir $(BAD_MODEL)): /p"

.DEFAULT_GOAL := help
.PHONY: help all check-model test-validation test-model-check ir generate test-generator \
        lint-example negative demo demo-up demo-requests demo-down example-reset clean

help: ## List targets.
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'
	@printf '\nModels (override with make all MODEL=... BAD_MODEL=...):\n'
	@printf '  %-18s %s\n' MODEL $(MODEL) BAD_MODEL $(BAD_MODEL)

all: ## Run every offline step (the EVL test suite is separate: make test-validation).
	@$(call header,1. Check the model files)
	@$(MAKE) -s --no-print-directory check-model test-model-check
	@$(call header,2. Validate with EVL and write the IR)
	@$(MAKE) -s --no-print-directory ir negative
	@$(call header,3. Generate Python services from $(IR))
	@$(MAKE) -s --no-print-directory generate test-generator lint-example
	@printf '\n$(BOLD)$(GREEN)All steps passed.$(RESET) $(DIM)Logs: .build/logs/$(RESET)\n'

check-model: ## Check Papyrus saved MODEL's profile data intact.
	@$(STEP) check-model 'Profile data saved intact' '$(SUM_CHECK)' -- \
	    python3 tools/model-check/check_model.py $(MODEL)

test-model-check: ## Run the model-check tool's own tests.
	@$(STEP) test-model-check 'Model-check tool tests' '$(SUM_PASSED)' -- \
	    python3 tools/model-check/run_tests.py

test-validation: ## Run the EVL constraint tests (CON-01..CON-55) headless.
	@$(STEP) test-validation 'EVL constraint tests' '$(SUM_EVL)' -- \
	    python3 validation/run_tests.py

# Ant resolves only its own defaults to absolute paths; a relative model path breaks profile hrefs.
ir: ## Validate MODEL with EVL; only if it passes, write output/system.yaml.
	@$(STEP) ir 'Good model passes EVL' '$(SUM_IR)' -- \
	    $(ANT) -Dmodel.file=$(abspath $(MODEL)) -Doutput.file=$(abspath $(IR))

negative: ## Check EVL rejects BAD_MODEL; passes only if EVL reports violations.
	@$(STEP) negative 'EVL catches broken model' '$(SUM_NEGATIVE)' -- \
	    sh tools/expect-evl-failure.sh $(ANT) -Dmodel.file=$(abspath $(BAD_MODEL)) \
	    -Doutput.file=$(abspath $(NEGATIVE_IR))

# Uses the committed output/system.yaml, so it needs no Papyrus; run `make ir` first to refresh it.
generate: ## Generate the example's services from output/system.yaml into example/.
	@$(STEP) generate 'Generate services' '$(SUM_GENERATE)' -- \
	    uv run --project generator microservice-generator $(IR) $(EXAMPLE)

# The generator tests type-check example/, which needs its generated package.
test-generator: generate ## Run the generator's tests.
	@$(STEP) test-generator 'Generator tests' '$(SUM_PYTEST)' -- \
	    sh -c 'cd generator && uv run pytest'

lint-example: generate ## Lint, format-check and type-check example/order-application.
	@$(STEP) lint-example 'Example app checks' '$(SUM_LINT)' -- \
	    sh -c 'cd $(EXAMPLE)/order-application && uv run ruff check . && uv run ruff format --check . && uv run ty check .'

$(SECRET):
	@mkdir -p $(dir $@)
	@umask 077 && openssl rand -hex 16 > $@

demo: ## Generate and run example/, call its API, open /docs (leaves it running).
	@$(call header,4. Run the generated app from $(EXAMPLE)/)
	@$(MAKE) -s --no-print-directory demo-up demo-requests
	@printf '\n  Swagger UI: $(BOLD)$(API)/docs$(RESET)\n'
	@# open is macOS, xdg-open is Linux; elsewhere the URL above is enough.
	@if command -v open >/dev/null; then open $(API)/docs; \
	 elif command -v xdg-open >/dev/null; then xdg-open $(API)/docs; fi
	@printf '\n$(DIM)Still running. Stop with: make demo-down$(RESET)\n'

demo-up: generate $(SECRET) ## Generate, build and start the example with Docker Compose.
	@$(STEP) demo-up 'Start app + database' 'echo "app on $(API), postgres on 127.0.0.1:5433"' -- \
	    $(COMPOSE) up --build --wait

# ON CONFLICT keeps this re-runnable against a database that already holds the row.
# Stage is detected from the source: the skeleton answers 501 everywhere; once the route from
# example/README.md is pasted in, customers return 200 or 404 and orders stay 501.
demo-requests: ## Seed a customer and call the API; expectations follow the skeleton/implemented stage.
	@$(STEP) demo-seed 'Seed customer 1 (Ada)' 'grep -o "INSERT [0-9 ]*"' -- \
	    $(COMPOSE) exec -T order-database psql -U app -d orders_db \
	    -c "INSERT INTO \"Customer\" (id, name) VALUES (1, 'Ada') ON CONFLICT (id) DO NOTHING"
	@if grep -qF "$(STUB_MARKER)" $(CLIENT_CODE)/routers.py; then \
	    printf '\n  Stage: $(BOLD)skeleton$(RESET), every route is a generated stub.\n'; \
	    printf '  $(DIM)Paste the route from $(EXAMPLE)/README.md (section 3), then run make demo again.$(RESET)\n'; \
	else \
	    printf '\n  Stage: $(BOLD)implemented$(RESET), CustomerRouter.get_customer is hand-written.\n'; \
	fi
	@printf '\n  $(DIM)%-22s %-8s %-6s %s$(RESET)\n' REQUEST EXPECTED GOT BODY
	@if grep -qF "$(STUB_MARKER)" $(CLIENT_CODE)/routers.py; then \
	    cases='customers/1:501 customers/2:501 orders/1:501'; \
	else \
	    cases='customers/1:200 customers/2:404 orders/1:501'; \
	fi; \
	failed=0; for case in $$cases; do \
	    path=$${case%%:*}; want=$${case##*:}; \
	    got=$$(curl -s -o .build/logs/response -w '%{http_code}' $(API)/$$path); \
	    if [ "$$got" = "$$want" ]; then colour='$(GREEN)'; else colour='$(RED)'; failed=1; fi; \
	    printf "  %-22s %-8s $$colour%-6s$(RESET) %s\n" "GET /$$path" "$$want" "$$got" "$$(cat .build/logs/response)"; \
	done; exit $$failed

demo-down: ## Stop the example and delete its database volume.
	@$(STEP) demo-down 'Stop + remove volume' 'echo done' -- $(COMPOSE) down -v

example-reset: ## Delete code pasted into example/ and regenerate the skeleton of stubs.
	rm -rf $(CLIENT_CODE)
	@$(MAKE) -s --no-print-directory generate

clean: ## Remove generated code, logs and the negative-test output (keeps your code and output/system.yaml).
	rm -rf $(GENERATED_CODE) .build/negative .build/logs .build/generated
