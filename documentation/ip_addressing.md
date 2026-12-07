# IP Addressing Plan

Approved by network leadership before staging (simulated). Source of truth in code: `ansible/group_vars/all.yml` and `ansible/group_vars/distribution.yml`.

## VLANs and subnets

| VLAN | Name | Subnet | Gateway (HSRP VIP) | DSW-01 SVI | DSW-02 SVI | Purpose |
|---|---|---|---|---|---|---|
| 10 | CORPORATE | 192.168.10.0/24 | 192.168.10.1 | 192.168.10.2 | 192.168.10.3 | Corporate users (ASW-01) |
| 20 | FINANCE | 192.168.20.0/24 | 192.168.20.1 | 192.168.20.2 | 192.168.20.3 | Finance users (ASW-02) |
| 30 | GUEST | 192.168.30.0/24 | 192.168.30.1 | 192.168.30.2 | 192.168.30.3 | Guest users (ASW-03), isolated by ACL |
| 99 | MANAGEMENT | 192.168.99.0/24 | 192.168.99.1 | 192.168.99.2 | 192.168.99.3 | In-band management VLAN |
| 999 | BLACKHOLE | none | none | none | none | Unused ports + trunk native VLAN |

Address convention per subnet: `.1` HSRP virtual IP, `.2` DSW-01, `.3` DSW-02, `.10-.99` test hosts, `.100+` servers.

## Device management addresses

During staging every switch is managed **out-of-band** on `Ethernet0/0` in the `MGMT` VRF. This keeps Ansible and Netmiko connected while Phase 5 deliberately breaks the data plane.

| Device | Role | Mgmt IP (Et0/0, MGMT VRF) | Mgmt switch port |
|---|---|---|---|
| DSW-01 | Primary distribution | 192.168.99.11/24 | MGMT-SW port0 |
| DSW-02 | Secondary distribution | 192.168.99.12/24 | MGMT-SW port1 |
| ASW-01 | Corporate access | 192.168.99.21/24 | MGMT-SW port2 |
| ASW-02 | Finance access | 192.168.99.22/24 | MGMT-SW port3 |
| ASW-03 | Guest access | 192.168.99.23/24 | MGMT-SW port4 |
| AUTOMATION | Ubuntu automation server | 192.168.99.100/24 (ens3) | MGMT-SW port5 |

> **Why the same /24 appears twice:** the OOB addresses live in `MGMT` VRF, while the VLAN 99 SVIs (.1/.2/.3) live in the global routing table on the distribution switches. Separate VRFs, so there is no overlap conflict. The `.11-.23` and `.100` addresses are reserved in the IPAM so they can move to in-band VLAN 99 interfaces at the production site if that site has no OOB network (see `installation_guide.md`).

## Test hosts (CML Alpine nodes)

| Host | Switch / port | VLAN | IP | Gateway |
|---|---|---|---|---|
| PC-CORP | ASW-01 Et0/3 | 10 | 192.168.10.10/24 | 192.168.10.1 |
| PC-FIN | ASW-02 Et0/3 | 20 | 192.168.20.10/24 | 192.168.20.1 |
| PC-GUEST | ASW-03 Et0/3 | 30 | 192.168.30.10/24 | 192.168.30.1 |
