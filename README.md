# Enterprise Network Lifecycle Refresh Using Ansible & Netmiko

**Project Demonstration:** [Watch me walk through and demonstrate this project on YouTube](https://youtu.be/QU3D4UmjYbw?si=794heo44_y1gOIjc)

This project simulates a real-world enterprise network lifecycle refresh by staging five replacement Cisco switches in Cisco Modeling Labs (CML). Using **Ansible, Python (Netmiko), and Bash**, the project demonstrates how network automation can streamline device provisioning, configuration validation, failover testing, and troubleshooting. The workflow concludes with a deployment readiness report to ensure the infrastructure is prepared for production installation.

Built using lightweight **Cisco IOL-L2** switches, the entire lab runs on approximately 6 GB of RAM. The primary objective is to demonstrate how automation can reduce manual configuration errors, minimize downtime, standardize deployments, and improve operational efficiency at scale.

## Topology

![Topology](documentation/network_topology2.png)

## Business scenario

A company is replacing aging switches at a corporate site. Before the equipment ships, the network engineer configures, standardizes, validates and failure-tests all five switches so installation is fast, consistent and low-risk.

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

## Results (fill in from your lab)

| Item | Result |
|---|---|
| Idempotent rerun (changed=0 on 5/5) | |
| Final Netmiko check | __/__ checks, __% |
| DSW-01 failure convergence | __ s |
| Access uplink failover | __ s |
| EtherChannel member failure | __ lost pings |
| Drift caught by Netmiko check (Tests 4-5) | yes / no |

## Resume bullet

Automated an enterprise network lifecycle refresh across five Cisco switches, using Ansible for standardized VLAN, trunk, STP, LACP, HSRP and ACL configuration and a Python/Netmiko script to retrieve and verify interface configuration against the plan, with documented failover testing and deployment readiness reporting.
