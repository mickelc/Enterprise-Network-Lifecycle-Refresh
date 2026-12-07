# Configuration Standards and Pre-Deployment Checklist

Every standard below is enforced by `ansible/playbooks/provision.yml` and verified after provisioning by the Netmiko check (`netmiko/get_interfaces.py`). The "Audit check" column names the category in its readiness report.

## 1. Company configuration standards

| # | Standard | Value | Enforced by | Audit check |
|---|---|---|---|---|
| S1 | Hostname | Matches inventory (DSW-0X / ASW-0X) | day-0 bootstrap | Management connectivity |
| S2 | Management | OOB Et0/0 in MGMT VRF, SSH v2 only, HTTP/HTTPS servers off | day-0 bootstrap | Management connectivity |
| S3 | Authentication | Local privilege-15 user, `aaa new-model`, secrets encrypted | day-0 bootstrap | - |
| S4 | VLAN database | 10 CORPORATE, 20 FINANCE, 30 GUEST, 99 MANAGEMENT, 999 BLACKHOLE on **every** switch; VTP transparent | `ios_vlans` | VLAN configuration |
| S5 | Trunks | 802.1Q, `switchport nonegotiate`, native VLAN 999, allowed list pruned to only the VLANs needed | `ios_l2_interfaces` | Trunk configuration |
| S6 | Access ports | Static access VLAN, PortFast, BPDU Guard | `ios_l2_interfaces`, `ios_config` | Access port assignment |
| S7 | Unused ports | Access VLAN 999, description `UNUSED-VLAN999-SHUTDOWN`, admin shutdown | `ios_interfaces`, `ios_l2_interfaces` | Unused port security |
| S8 | Spanning tree | Rapid-PVST+ everywhere; DSW-01 priority 24576 (root), DSW-02 28672 (secondary) for VLANs 10,20,30,99,999 | `ios_config` | STP root placement |
| S9 | Distribution interconnect | Port-channel1, LACP mode active, Et0/1-0/2, trunk 10,20,30,99 | `ios_lag_interfaces` | EtherChannel (LACP) |
| S10 | Gateways | SVIs on DSWs only, HSRPv2 group = VLAN ID, VIP .1, DSW-01 priority 110 + preempt, DSW-02 priority 90 + preempt | `ios_l3_interfaces`, `ios_config` | Gateway redundancy |
| S11 | Guest isolation | `GUEST-RESTRICT` inbound on Vlan30: deny Guest to 10/20/99 subnets, permit rest | `ios_acls`, `ios_acl_interfaces` | Guest isolation ACL |
| S12 | Persistence | startup-config equals running-config before shipment | `ios_config save_when: modified` | Configuration persistence |
| S13 | Logging | Timestamps with milliseconds (needed to measure convergence) | `ios_config` | - |
| S14 | Idempotency | A second provisioning run reports `changed=0` on every switch | `make idempotency` | - |

## 2. Switchport assignments

### Distribution (identical layout on DSW-01 and DSW-02)

| Port | Connects to | Mode | VLANs |
|---|---|---|---|
| Et0/0 | MGMT-SW (OOB) | routed, MGMT VRF | - |
| Et0/1 | Peer DSW Et0/1 | Po1 member, LACP active | 10,20,30,99 (native 999) |
| Et0/2 | Peer DSW Et0/2 | Po1 member, LACP active | 10,20,30,99 (native 999) |
| Et0/3 | ASW-01 (Et0/1 from DSW-01, Et0/2 from DSW-02) | trunk | 10,99 |
| Et1/0 | ASW-02 | trunk | 20,99 |
| Et1/1 | ASW-03 | trunk | 30,99 |
| Et1/2-1/3 | unused | access, shutdown | 999 |

### Access

| Port | ASW-01 | ASW-02 | ASW-03 |
|---|---|---|---|
| Et0/0 | OOB mgmt | OOB mgmt | OOB mgmt |
| Et0/1 | trunk to DSW-01 Et0/3 (10,99) | trunk to DSW-01 Et1/0 (20,99) | trunk to DSW-01 Et1/1 (30,99) |
| Et0/2 | trunk to DSW-02 Et0/3 (10,99) | trunk to DSW-02 Et1/0 (20,99) | trunk to DSW-02 Et1/1 (30,99) |
| Et0/3 | access VLAN 10 (PC-CORP) | access VLAN 20 (PC-FIN) | access VLAN 30 (PC-GUEST) |
| Et1/0-1/3 | unused, VLAN 999, shutdown | unused, VLAN 999, shutdown | unused, VLAN 999, shutdown |

Design notes:
- STP root and HSRP active are both on DSW-01, so Layer 2 and Layer 3 forwarding paths line up and no traffic crosses Po1 in the normal state.
- Each access switch only carries its own user VLAN plus management. VLANs are still *defined* on every switch (S4) so a port can be re-assigned on site without a VLAN database change.
- DSW-02's HSRP priority is 90, not the default 100: IOS hides default values from the running-config, which would make `ios_config` push the line on every run and break idempotency.

## 3. Pre-deployment checklist

Tick each item and commit the evidence file named in the last column.

| # | Item | Evidence |
|---|---|---|
| ☐ 1 | IP plan approved by network leadership | `ip_addressing.md` |
| ☐ 2 | Topology and port map reviewed | `network_topology.png`, section 2 above |
| ☐ 3 | CML host has the IOL-L2 image and about 6 GB free RAM for the lab | screenshot of CML resource view |
| ☐ 4 | All 5 switches boot and accept day-0 config | `screenshots/` console captures |
| ☐ 5 | Automation server reaches all Et0/0 addresses | `make ping` output |
| ☐ 6 | SSH login works on every switch | `ssh admin@<ip>` test from build guide |
| ☐ 7 | Software version recorded (and approved) | `reports/software_versions.csv` |
| ☐ 8 | Initial configs backed up | `backups/initial/` |
| ☐ 9 | Provisioning dry run reviewed | `make check` output |
| ☐ 10 | Provisioning run completed, then rerun shows `changed=0` | `reports/idempotency_run.txt` |
| ☐ 11 | Netmiko interface check 100% / READY | `reports/deployment_readiness_*.md` |
| ☐ 12 | Five failover tests executed and documented | `failover_testing.md`, `root_cause_analysis.md` |
| ☐ 13 | Final configs exported | `backups/final/` |
| ☐ 14 | Installation guide and rollback plan handed to field technicians | `installation_guide.md`, `rollback_plan.md` |
