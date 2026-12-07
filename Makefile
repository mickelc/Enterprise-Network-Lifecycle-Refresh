# Enterprise Network Lifecycle Refresh - shortcuts (run on the automation server)
ANSIBLE = cd ansible && ansible-playbook

.PHONY: help setup ping backup-initial check provision idempotency verify interfaces \
        interfaces-only backup-final demo demo-drift test topology

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-16s %s\n", $$1, $$2}'

setup:           ## install Ansible, cisco.ios and Netmiko on the Ubuntu automation server
	bash scripts/setup_automation_server.sh

ping:            ## Ansible connectivity test (SSH + enable) to all five switches
	cd ansible && ansible switches -m cisco.ios.ios_command -a "commands='show version | include Version'"

backup-initial:  ## Phase 2: back up day-0 configs
	$(ANSIBLE) playbooks/backup.yml -e backup_label=initial

check:           ## Phase 3: dry run with diff
	$(ANSIBLE) playbooks/provision.yml --check --diff

provision:       ## Phase 3: build the standard configuration
	$(ANSIBLE) playbooks/provision.yml

idempotency:     ## Phase 3: rerun and fail unless every host reports changed=0
	@$(ANSIBLE) playbooks/provision.yml | tee ../reports/idempotency_run.txt
	@grep -E 'changed=[1-9]' reports/idempotency_run.txt && { echo "NOT idempotent"; exit 1; } || echo "IDEMPOTENT: changed=0 on all hosts"

verify:          ## operational evidence, software versions, persistence (Ansible)
	$(ANSIBLE) playbooks/verify.yml

interfaces:      ## Phase 4/6: Netmiko - retrieve configured interfaces + readiness report
	python3 netmiko/get_interfaces.py

interfaces-only: ## Netmiko - just list the configured interfaces, no compliance check
	python3 netmiko/get_interfaces.py --no-check

backup-final:    ## Phase 6: export final configs for handoff
	$(ANSIBLE) playbooks/backup.yml -e backup_label=final

demo:            ## offline demo of the Netmiko report on sample output (no lab needed)
	python3 netmiko/get_interfaces.py --from-dir tests/sample_outputs/compliant

demo-drift:      ## offline demo with five injected faults
	python3 netmiko/get_interfaces.py --from-dir tests/sample_outputs/drift || true

test:            ## offline tests: Ansible data model renders, Netmiko checks pass/fail correctly
	python3 tests/render_templates.py
	python3 tests/make_sample_outputs.py
	NO_COLOR=1 python3 netmiko/get_interfaces.py --from-dir tests/sample_outputs/compliant >/dev/null
	! NO_COLOR=1 python3 netmiko/get_interfaces.py --from-dir tests/sample_outputs/drift >/dev/null
	@echo "all offline tests passed"

topology:        ## regenerate CML lab YAML + bootstrap configs
	python3 cml/build_topology.py
