# Enterprise Network Lifecycle Refresh Using Ansible & Netmiko

**Project Demonstration:** [Watch me walk through and demonstrate this project on YouTube](https://youtu.be/QU3D4UmjYbw?si=794heo44_y1gOIjc).e

Staging five replacement Cisco switches in Cisco Modeling Labs (CML) the way a real lifecycle refresh is done: plan, configure everything with **Ansible**, retrieve and verify the configured interfaces with a **Netmiko** Python script, break things on purpose, and hand off a deployment readiness report. Built on lightweight **IOL-L2** switches, so the whole lab runs in about 6 GB of RAM.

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

## Quick start

1. Import `cml/lifecycle_refresh_lab.yaml` into CML (2.7+, IOL-L2 image) and start the lab.
2. On the AUTOMATION node: clone this repo, run `make setup`, then `export NET_PASSWORD='Cisco123!'`.
3. Run the phases:

```bash
make ping              # Phase 2: Ansible reaches all switches
make backup-initial    # Phase 2: day-0 backups
make check             # Phase 3: dry run with diff
make provision         # Phase 3: build
make idempotency       # Phase 3: rerun must show changed=0
make interfaces        # Phase 4: Netmiko retrieves + verifies interfaces, readiness report
make backup-final      # Phase 6: export configs
```

Full walkthrough: **[documentation/build_guide.md](documentation/build_guide.md)**

## Netmiko output

`make demo` runs the script against generated sample output, so this is **illustrative, not lab results**:

```
DEVICE   INTERFACE       ROLE       DESCRIPTION               MODE    VLAN(S)          STATUS       COMPLIANCE
------------------------------------------------------------------------------------------------------------
DSW-01   Ethernet0/3     trunk      DOWNLINK-ASW-01-Et0/1     trunk   10,99 n999       connected    PASS
DSW-01   Ethernet0/1     po-member  PO1-MEMBER                trunk   10,20,30,99 n999 connected    PASS
ASW-01   Ethernet0/3     access     PC-CORP                   access  10               connected    PASS
ASW-01   Ethernet1/0     unused     UNUSED-VLAN999-SHUTDOWN   access  999              down(admin)  PASS
...
Devices audited                5/5
VLAN checks                    25/25
All checks                     89/89
Compliance                     100%
Deployment status: READY FOR SHIPMENT
```

`make demo-drift` injects the five Phase 5 faults:

```
Findings:
  - [VLAN] DSW-02 VLAN 30: name=GUESTS expected GUEST
  - [LACP] DSW-02 Ethernet0/2: channel-group=None None expected 1 active; bundle flag (D) not P
  - [PERSIST] DSW-02 startup-config: running-config not saved
  - [ACCESS] ASW-01 Ethernet0/3: vlan=20 expected 10
  - [TRUNK] ASW-02 Ethernet0/1: allowed=99 expected 20,99
  - [UNUSED] ASW-03 Ethernet1/2: NOT shut down
```

Replace these with screenshots from your lab once it passes.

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
