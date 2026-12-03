# Presentation pipeline: EVL validation -> YAML IR -> Python services (all in build.xml) -> running demo.
# `make all` runs the Ant build; `make demo` runs the example in Docker.
#
# Models used:
#   MODEL      the order demo model. Ant validates it with EVL, writes the IR, then writes
#   example/   the app from the IR as a skeleton of stubs; the route to
#              paste in for the demo is in README.md (Demo).
# Override paths with e.g. `make all PAPYRUS_PLUGINS=/path/to/plugins`.
# Each step prints one line; full output is in .build/logs/. `VERBOSE=1` streams it instead.

PAPYRUS_PLUGINS ?= $(HOME)/Applications/papyrus-7.1/Papyrus/plugins
MODEL           ?= MicroServiceModels/OrderMicroserviceDemo.uml
IR              := output/system.yaml
# The generator replaces these whole every run and never touches the hand-written package.
GENERATED_CODE  := example/order-application/order_application_generated example/compose.yaml
# Created once as stubs and never overwritten, so code pasted in for the demo survives.
CLIENT_CODE     := example/order-application/order_application
# Present only while CustomerRouter.get_customer is still the generated stub.
STUB_MARKER     := raise NotImplementedOperation('CustomerRouter.get_customer')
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
SUM_EVL      = sed -n "s/.*Errors : \([0-9]*\).*/$(notdir $(MODEL)): \1 EVL errors/p"
SUM_FILES    = echo "$$(find $(GENERATED_CODE) -type f -not -path "*/__pycache__/*" | wc -l | tr -d " ") files in $(EXAMPLE)/ (your code kept)"

.DEFAULT_GOAL := help
.PHONY: help all generate demo demo-requests demo-down example-reset clean

help: ## List targets.
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'
	@printf '\nModel (override with make all MODEL=...):\n'
	@printf '  %-18s %s\n' MODEL $(MODEL)

all: ## Validate the model, write the IR and generate the services.
	@$(call header,Ant build: EVL validation -> $(IR) -> services in $(EXAMPLE)/)
	@$(MAKE) -s --no-print-directory generate
	@printf '\n$(BOLD)$(GREEN)All steps passed.$(RESET) $(DIM)Logs: .build/logs/$(RESET)\n'

# Ant resolves only its own defaults to absolute paths; a relative model path breaks profile hrefs.
# The summaries read the same log: EVL's error count, then the files on disk.
generate: ## Ant build: validate MODEL with EVL, write output/system.yaml, generate example/.
	@$(STEP) generate 'Validate + generate' '{ $(SUM_EVL); $(SUM_FILES); } | paste -sd ";" - | sed "s/;/; /"' -- \
	    $(ANT) -Dmodel.file=$(abspath $(MODEL)) -Doutput.file=$(abspath $(IR)) -Dcode.dir=$(abspath $(EXAMPLE))

$(SECRET):
	@mkdir -p $(dir $@)
	@umask 077 && openssl rand -hex 16 > $@

demo: generate $(SECRET) ## Generate and run example/, call its API, open /docs (leaves it running).
	@$(STEP) demo-up 'Start app + database' 'echo "app on $(API), postgres on 127.0.0.1:5433"' -- \
	    $(COMPOSE) up --build --wait
	@$(MAKE) -s --no-print-directory demo-requests
	@printf '\n  Swagger UI: $(BOLD)$(API)/docs$(RESET)\n'
	@# open is macOS, xdg-open is Linux; elsewhere the URL above is enough.
	@if command -v open >/dev/null; then open $(API)/docs; \
	 elif command -v xdg-open >/dev/null; then xdg-open $(API)/docs; fi
	@printf '\n$(DIM)Still running. Stop with: make demo-down$(RESET)\n'

# ON CONFLICT keeps this re-runnable against a database that already holds the row.
# Stage is detected from the source: the skeleton answers 501 everywhere; once the route from
# README.md (Demo) is pasted in, customers return 200 or 404 and orders stay 501.
demo-requests: ## Seed a customer and call the API; expectations follow the skeleton/implemented stage.
	@$(STEP) demo-seed 'Seed customer 1 (Ada)' 'grep -o "INSERT [0-9 ]*"' -- \
	    $(COMPOSE) exec -T order-database psql -U app -d orders_db \
	    -c "INSERT INTO \"Customer\" (id, name) VALUES (1, 'Ada') ON CONFLICT (id) DO NOTHING"
	@if grep -qF "$(STUB_MARKER)" $(CLIENT_CODE)/routers.py; then \
	    printf '\n  Stage: $(BOLD)skeleton$(RESET), every route is a generated stub.\n'; \
	    printf '  $(DIM)Paste the route from README.md (Demo), then run make demo again.$(RESET)\n'; \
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

clean: ## Remove generated code and logs (keeps your code and output/system.yaml).
	rm -rf $(GENERATED_CODE) .build/logs .build/generated
