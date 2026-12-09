# Enterprise Network Lifecycle Refresh Using Ansible & Netmiko

**Project Demonstration:** [Watch me walk through and demonstrate this project on YouTube](https://youtu.be/QU3D4UmjYbw?si=794heo44_y1gOIjc)

This project simulates a real-world enterprise network lifecycle refresh by staging five replacement Cisco switches in Cisco Modeling Labs (CML). Using **Ansible, Python (Netmiko), and Bash**, the project demonstrates how network automation can streamline device provisioning, configuration validation, failover testing, and troubleshooting. The workflow concludes with a deployment readiness report to ensure the infrastructure is prepared for production installation.

Built using lightweight **Cisco IOL-L2** switches, the entire lab runs on approximately 6 GB of RAM. The primary objective is to demonstrate how automation can reduce manual configuration errors, minimize downtime, standardize deployments, and improve operational efficiency at scale.

## Technologies & Tools

| Technology | Purpose |
|---|---|
| Cisco Modeling Labs (CML) | Enterprise network simulation |
| Cisco IOL-L2 (IOS) | Switch configuration and network operations |
| Ansible | Automated network provisioning and configuration management |
| Python & Netmiko | Configuration retrieval, parsing, and validation |
| Bash | Command-line automation and workflow execution |
| YAML | Inventory, playbooks, and configuration variables |
| Jinja2 | Dynamic configuration templating |
| Git & GitHub | Version control and project documentation |
| GitHub Actions | Continuous integration and automated testing |

## Topology

![Topology](documentation/network_topology2.png)

## Business scenario

A company is replacing aging switches at a site. Before the equipment ships, the network engineer configures, standardizes, validates and failure-tests all five switches so installation is fast, consistent and low-risk.

## What's built

| Area | Implementation |
|---|---|
| Segmentation | VLANs 10 CORPORATE, 20 FINANCE, 30 GUEST, 99 MANAGEMENT, 999 BLACKHOLE |
| Layer 2 redundancy | Rapid-PVST+ (DSW-01 root, DSW-02 secondary), dual uplinks from every access switch |
| Distribution interconnect | LACP Port-channel1 (2 members) |
| Gateway redundancy | HSRPv2 on VLANs 10/20/30/99, VIP .1, preempt |
| Security | Pruned 802.1Q trunks, native VLAN 999, DTP off, PortFast + BPDU Guard, unused ports parked and shut, Guest ACL |
| Configuration | Ansible `cisco.ios` resource modules, data-driven from `group_vars`/`host_vars`, idempotent |
| Verification | Netmiko script: retrieves running-config and status from all switches in parallel, parses every interface, checks 10 categories against the Ansible plan, writes CSV + readiness report |
| Testing | 5 failover/break-fix scenarios with measurement method and RCA |
| CI | GitHub Actions: yamllint, `--syntax-check`, offline tests of the Netmiko checks on sample output |

## Automation Workflow

```mermaid
%%{init: {"flowchart": {"padding": 20, "nodeSpacing": 40, "rankSpacing": 40}}}%%
flowchart TD
    A["YAML Inventory<br/>&amp; Variables"] --> B["Jinja2<br/>Templates"]
    B --> C["Ansible<br/>Playbooks"]
    C --> D["5 Cisco Switches<br/>in CML"]
    D --> E["Idempotency<br/>Check"]
    E --> F["Python / Netmiko<br/>Validation"]
    F --> G["Failover &amp;<br/>Break-Fix Testing"]
    G --> H["Deployment<br/>Readiness Report"]
    F -- "Validation Fails" --> C
```

1. **Define** the intended state in YAML, including inventory, VLANs, HSRP groups, and interface assignments.
2. **Render** device configurations using Jinja2 templates.
3. **Provision** all five Cisco switches using Ansible.
4. **Verify idempotency** by re-running the playbook and confirming no unnecessary configuration changes.
5. **Validate** live device configurations against the intended state using Python and Netmiko.
6. **Test failover** and break-fix scenarios to verify network redundancy and resilience.
7. **Report** deployment readiness for handoff to network engineers and field technicians.

## Repository layout

```
ansible/          inventory, ansible.cfg, group_vars, host_vars, templates, playbooks (backup/provision/verify)
netmiko/          get_interfaces.py, requirements.txt
cml/              lifecycle_refresh_lab.yaml (import into CML), bootstrap/ day-0 configs, generator script
documentation/    topology, IP plan, standards + checklist, failover tests, RCA, install guide, rollback, build guide
tests/            data-model test, sample switch output generator
backups/ reports/ screenshots/   evidence produced by the runs
```

## Design decisions

- **One source of truth.** `group_vars`/`host_vars` drive Ansible, and the Netmiko script reads the same files to know what each port should be.
- **Out-of-band management.** Ansible and Netmiko use Ethernet0/0 in VRF `MGMT`, so failover tests never cut off the tooling.
- **Idempotency by design.** Resource modules where they exist. `ios_config` lines match the running-config text exactly: explicit STP priority instead of the `root primary` macro, and a non-default HSRP priority on DSW-02.
- **Honest reporting.** A category reports PASS only if it was checked and every check passed. Unreachable switches show `UNREACHABLE` and block READY.

## Project Results

| Metric | Scope |
|---|---|
| Network devices provisioned | 5 Cisco switches |
| Distribution switches | 2 |
| Access switches | 3 |
| VLANs implemented | 5 |
| Configuration validation categories | 10 |
| Failover and break-fix scenarios | 5 |
| Gateway redundancy (HSRP) groups | 4 |
| Lab resource consumption | Approximately 6 GB RAM |
| Full provisioning time | < 2 minutes |
| Validation runtime | TBD |
| Failover recovery time | TBD |
| Validation checks passed | TBD |

The project demonstrates a repeatable, data-driven approach to network provisioning and validation that can be adapted to larger enterprise environments without manually configuring each device.

## Business Impact

This project demonstrates how network automation can improve enterprise infrastructure lifecycle management by:

- Reducing repetitive manual device configuration.
- Minimizing configuration inconsistencies and human error.
- Standardizing network deployments across multiple locations.
- Reducing potential downtime through pre-deployment failover testing.
- Improving configuration compliance and deployment readiness.
- Providing documented validation results for network engineers and field technicians.
- Enabling scalable infrastructure refresh initiatives through reusable automation.

While this lab consists of five Cisco switches, the underlying automation framework can be adapted to support larger enterprise deployments by expanding the inventory and configuration variables without rewriting the core automation logic.
