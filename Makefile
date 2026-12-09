# Presentation pipeline: EVL validation -> YAML IR -> Python services (all in build.xml) -> running demo.
# `make generate` runs the Ant build; `make demo` runs it, then the example in Docker.
#
# Models used:
#   MODEL      the order demo model. Ant validates it with EVL, writes the IR, then writes
#   example/   the app from the IR as a skeleton of stubs; `make demo-implement`
#              adds one route (tools/demo-implement.patch, shown in README.md, Demo).
# Override paths with e.g. `make demo PAPYRUS_PLUGINS=/path/to/plugins`.
# Each step prints one line; full output is in .build/logs/. `VERBOSE=1` streams it instead.

PAPYRUS_PLUGINS ?= $(HOME)/Applications/papyrus-7.1/Papyrus/plugins
MODEL           ?= MicroServiceModels/OrderMicroserviceDemo.uml
IR              := output/system.yaml
# The generator replaces these whole every run and never touches the hand-written package.
GENERATED_CODE  := example/order-application/order_application_generated example/compose.yaml
# Created once as stubs and never overwritten, so code added for the demo survives.
CLIENT_CODE     := example/order-application/order_application
# The uv project the Dockerfile builds from; it needs a uv.lock beside its pyproject.toml.
APP_PROJECT     := example/order-application
# Present only while CustomerRouter.get_customer is still the generated stub.
STUB_MARKER     := raise NotImplementedOperation('CustomerRouter.get_customer')
IMPL_PATCH      := tools/demo-implement.patch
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
YELLOW:= \033[33m
CYAN  := \033[36m
RESET := \033[0m
endif

header = printf '\n$(BOLD)$(CYAN)%s$(RESET)\n' '$(1)'

# Summaries read a step's log on stdin and print one short line (see tools/step.sh).
SUM_EVL      = sed -n "s/.*Errors : \([0-9]*\).*/$(notdir $(MODEL)): \1 EVL errors/p"
# One line per EVL rule, read from the 'rule OUTCOME Context.Name' lines the EVL post block prints.
SHOW_RULES   = sed -nE 's/.*\] rule (PASS|FAIL|WARN) /\1 /p' .build/logs/generate.log | \
               awk '{ c = $$1 == "PASS" ? "$(GREEN)" : $$1 == "WARN" ? "$(YELLOW)" : "$(RED)"; \
                      printf "      %s%s$(RESET) $(DIM)%s$(RESET)\n", c, $$1, $$2 }'
SUM_FILES    = echo "$$(find $(GENERATED_CODE) -type f -not -path "*/__pycache__/*" | wc -l | tr -d " ") files in $(EXAMPLE)/ (your code kept)"

.DEFAULT_GOAL := help
.PHONY: help generate demo demo-implement demo-calls demo-open demo-down example-reset clean

help: ## List targets.
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'
	@printf '\nModel (override with make demo MODEL=...):\n'
	@printf '  %-18s %s\n' MODEL $(MODEL)

# Ant resolves only its own defaults to absolute paths; a relative model path breaks profile hrefs.
# The summaries read the same log: EVL's error count, then the files on disk.
# The rules are listed whether or not the step passed, so a failing rule is visible by name.
generate: ## Ant build: validate MODEL with EVL, write output/system.yaml, generate example/.
	@$(call header,Ant build: EVL validation -> $(IR) -> services in $(EXAMPLE)/)
	@$(STEP) generate 'Validate + generate' '{ $(SUM_EVL); $(SUM_FILES); } | paste -sd ";" - | sed "s/;/; /"' -- \
	    $(ANT) -Dmodel.file=$(abspath $(MODEL)) -Doutput.file=$(abspath $(IR)) -Dcode.dir=$(abspath $(EXAMPLE)); \
	status=$$?; $(SHOW_RULES); exit $$status

$(SECRET):
	@mkdir -p $(dir $@)
	@umask 077 && openssl rand -hex 16 > $@

# The generator writes pyproject.toml but no lock; `uv lock` keeps an existing lock that still
# satisfies it, so this only resolves on the first run or after a dependency change.
demo: generate $(SECRET) ## Generate and run example/, call its API, open /docs (leaves it running).
	@$(STEP) demo-lock 'Lock dependencies' 'grep -o "Resolved [0-9]* packages"' -- \
	    uv lock --project $(APP_PROJECT)
	@$(STEP) demo-up 'Start app + database' 'echo "app on $(API), postgres on 127.0.0.1:5433"' -- \
	    $(COMPOSE) up --build --wait
	@$(MAKE) -s --no-print-directory demo-calls
	@$(MAKE) -s --no-print-directory demo-open

# The stub marker guards the patch so a second run skips it instead of failing; hand edits
# that leave the marker in place make patch fail loudly rather than half-apply.
demo-implement: generate $(SECRET) ## Add CustomerRouter.get_customer, rebuild, call its API, open /docs.
	@if grep -qF "$(STUB_MARKER)" $(CLIENT_CODE)/routers.py; then \
	    $(STEP) demo-implement 'Add CustomerRouter.get_customer' 'grep -c "^patching file" | sed "s/$$/ files patched/"' -- \
	        patch -p1 -d $(EXAMPLE)/order-application -i $(abspath $(IMPL_PATCH)); \
	else \
	    printf '  $(DIM)CustomerRouter.get_customer already implemented, patch skipped.$(RESET)\n'; \
	fi
	@$(STEP) demo-up 'Rebuild app + database' 'echo "app on $(API), postgres on 127.0.0.1:5433"' -- \
	    $(COMPOSE) up --build --wait
	@$(MAKE) -s --no-print-directory demo-calls
	@$(MAKE) -s --no-print-directory demo-open

# Shared by demo and demo-implement, so it has no ## and stays out of `make help`.
demo-open:
	@printf '\n  Swagger UI: $(BOLD)$(API)/docs$(RESET)\n'
	@# open is macOS, xdg-open is Linux; elsewhere the URL above is enough.
	@if command -v open >/dev/null; then open $(API)/docs; \
	 elif command -v xdg-open >/dev/null; then xdg-open $(API)/docs; fi
	@printf '\n$(DIM)Still running. Stop with: make demo-down$(RESET)\n'

# Shared by demo and demo-implement, so it has no ## and stays out of `make help`.
# ON CONFLICT keeps this re-runnable against a database that already holds the row.
# Stage is detected from the source: the skeleton answers 501 everywhere; once
# demo-implement adds the route, customers return 200 or 404 and orders stay 501.
demo-calls:
	@$(STEP) demo-seed 'Seed customer 1 (Ada)' 'grep -o "INSERT [0-9 ]*"' -- \
	    $(COMPOSE) exec -T order-database psql -U app -d orders_db \
	    -c "INSERT INTO \"Customer\" (id, name) VALUES (1, 'Ada') ON CONFLICT (id) DO NOTHING"
	@if grep -qF "$(STUB_MARKER)" $(CLIENT_CODE)/routers.py; then \
	    printf '\n  Stage: $(BOLD)skeleton$(RESET), every route is a generated stub.\n'; \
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

example-reset: ## Delete hand-written code in example/ and regenerate the skeleton of stubs.
	rm -rf $(CLIENT_CODE)
	@$(MAKE) -s --no-print-directory generate

clean: ## Remove generated code and logs (keeps your code and output/system.yaml).
	rm -rf $(GENERATED_CODE) .build/logs .build/generated
