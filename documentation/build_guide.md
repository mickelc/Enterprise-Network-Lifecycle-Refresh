# Build Guide: End-to-End in Cisco CML (IOL-L2 + Ansible + Netmiko)

Step-by-step walkthrough of all six phases. **Ansible does all configuration.** A **Netmiko** Python script then retrieves the configured interfaces and checks them against the plan. Commands run on the **AUTOMATION** Ubuntu node unless noted. Suggested pace: about 2 hours a day for 8 days.

---

## Phase 0: Check your CML host (Day 1)

The lab uses **IOL-L2** switches: IOS XE layer-2 switches that run as lightweight containers instead of full VMs.

| Node | Count | Approx. RAM each | Total |
|---|---|---|---|
| IOL-L2 switch | 5 | ~0.5 GB | ~2.5 GB |
| Ubuntu | 1 | 2 GB | 2 GB |
| Alpine PC | 3 | ~0.25 GB | ~0.75 GB |
| **Lab total** | | | **about 5-6 GB** + CML overhead |

IOL-L2 needs CML 2.7 or later. Check the node definition ID: **Tools -> Node and Image Definitions -> search "IOL"**. If yours isn't `ioll2-xe`, change `SWITCH_NODE_DEF` in `cml/build_topology.py` and run `python3 cml/build_topology.py`.

IOL-L2 notes that shape the design:
- Interfaces are named `Ethernet0/0` to `Ethernet1/3` (8 per switch in this lab).
- There is no dedicated management port, so `Ethernet0/0` is made a routed port (`no switchport`) in a `MGMT` VRF.
- Trunks need `switchport trunk encapsulation dot1q` before `switchport mode trunk`. `provision.yml` handles that.
- No RESTCONF/NETCONF, which is why verification uses Netmiko over SSH.

---

## Phase 1: Pre-deployment planning (Day 1)

Already done in the repo. Review and adjust before building:

1. `documentation/network_topology.png`: topology
2. `documentation/ip_addressing.md`: VLANs, subnets, management IPs
3. `documentation/configuration_standards.md`: standards, port map, **pre-deployment checklist**
4. `ansible/group_vars/*.yml` + `ansible/host_vars/*.yml`: the same plan, as code. Netmiko checks against these files too.

```bash
git init -b main && git add . && git commit -m "Phase 1: planning, standards, automation skeleton"
git remote add origin https://github.com/<you>/Enterprise-Network-Lifecycle-Refresh.git
git push -u origin main
```

---

## Phase 2: Initial device preparation (Day 2)

### 2.1 Import and start the lab
1. CML Dashboard -> **Import** -> upload `cml/lifecycle_refresh_lab.yaml`.
2. Start the whole lab. IOL-L2 boots in under a minute.

Each switch's day-0 config (`cml/bootstrap/<HOST>.cfg`) sets: hostname, local admin user, AAA, `Ethernet0/0` as a routed port in VRF `MGMT` with the management IP, RSA key and SSH v2.

### 2.2 Check each switch (console, login `admin` / `Cisco123!`)
```
show run | include hostname
show ip interface brief | include Ethernet0/0
show ip ssh
show version | include Version
```
If the day-0 config didn't apply, paste `cml/bootstrap/<HOST>.cfg` in `configure terminal`, then `write memory`.

### 2.3 Prepare the automation server
Log in to AUTOMATION (`cisco` / `cisco`). Cloud-init has configured ens2 (internet via NAT) and ens3 (192.168.99.100).
```bash
ip -br addr                       # ens3 should show 192.168.99.100/24
git clone https://github.com/<you>/Enterprise-Network-Lifecycle-Refresh.git
cd Enterprise-Network-Lifecycle-Refresh
make setup                        # venv + ansible-core + cisco.ios + netmiko
source ~/.venvs/netauto/bin/activate
```

### 2.4 Prove management connectivity
```bash
ping -c2 192.168.99.11
ssh admin@192.168.99.11 "show clock"
export NET_PASSWORD='Cisco123!'
make ping                         # Ansible to all 5
```

### 2.5 Verify software and back up
```bash
cd ansible && ansible-playbook playbooks/verify.yml --tags version && cd ..
cat reports/software_versions.csv
make backup-initial               # -> backups/initial/
```

**Screenshots:** CML topology running, `make ping` success.

---

## Phase 3: Automated provisioning with Ansible (Days 3-4)

```bash
make check          # dry run: --check --diff shows every line Ansible would push
make provision      # build it
make idempotency    # rerun, must end with: IDEMPOTENT: changed=0 on all hosts
```

| Play | Hosts | Configures |
|---|---|---|
| 1 | all switches | VTP transparent, rapid-PVST, VLANs 10/20/30/99/999, descriptions, dot1q encapsulation, access ports (+PortFast/BPDU Guard), pruned trunks with native 999 and DTP off, unused ports to VLAN 999 + shutdown |
| 2 | distribution | `ip routing`, STP priority 24576/28672, LACP Po1, SVIs, HSRPv2, GUEST-RESTRICT ACL |
| 3 | all switches | `write memory` only if something changed |

From PC-GUEST: `ping 192.168.30.1` works, `ping 192.168.10.10` fails (ACL). From PC-CORP: `ping 192.168.20.10` works (inter-VLAN routing).

**If the idempotency run shows changes:** run `make check` and read the `--diff` for the task that keeps changing. It's almost always an `ios_config` line that doesn't match the running-config text exactly (`show run | section <feature>`).

**Screenshots:** first run recap (changed > 0), second run recap (changed=0).

---

## Phase 4: Retrieve and verify interfaces with Netmiko (Day 5)

```bash
make interfaces-only     # just list every configured interface on every switch
make interfaces          # list + check against the plan + deployment readiness report
python3 netmiko/get_interfaces.py --device ASW-01   # one switch
```

What `netmiko/get_interfaces.py` does:
1. Reads the inventory and the planned port maps from `ansible/` (the same files Ansible built from).
2. Connects to all five switches in parallel over SSH (Netmiko `ConnectHandler`, `device_type="cisco_xe"`).
3. Runs `show running-config`, `show interfaces status`, `show etherchannel summary`, `show standby brief`, and `show archive config differences nvram:startup-config system:running-config`.
4. Parses each interface block (description, mode, access VLAN, allowed/native VLANs, shutdown, channel-group, PortFast/BPDU Guard, SVI IP, HSRP, ACL).
5. Prints a table of configured interfaces with link status, checks every port and category, and prints the readiness summary.
6. Saves `reports/interfaces_<ts>.csv`, `reports/deployment_readiness_<ts>.md`, and the raw output under `reports/raw/<ts>/`.

Raw output can be re-checked later without the lab: `python3 netmiko/get_interfaces.py --from-dir reports/raw/<ts>`.

**First live run: compare the parsers with your image.** The offline sample output in `tests/sample_outputs/` is generated from the plan, not captured from a switch. If a check fails while the switch looks right, compare `reports/raw/<ts>/<HOST>/running_config.txt` with the sample and adjust the matching regex in `parse_running_config()`.

Demo without the lab (also what CI runs):
```bash
make demo           # READY FOR SHIPMENT
make demo-drift     # NOT READY with five findings
```

**Screenshots:** the interfaces table and the readiness summary.

---

## Phase 5: Failover and troubleshooting (Day 6)

Follow `documentation/failover_testing.md` (5 tests, measurement method, result tables). Record each incident in `documentation/root_cause_analysis.md`. Run `make interfaces` after each test: the drift tests (4 and 5) must be caught by the Netmiko check, and every test must end with READY again.

---

## Phase 6: Deployment readiness and handoff (Days 7-8)

```bash
make verify                    # operational evidence + persistence (Ansible)
make interfaces                # final check -> reports/deployment_readiness_<ts>.md
make backup-final              # -> backups/final/
git add -f reports/deployment_readiness_*.md reports/interfaces_*.csv reports/verify backups/final
git commit -m "Phase 6: final check READY, backups exported" && git push
```

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `vrf definition MGMT` or `no switchport` rejected on Ethernet0/0 | Your IOL-L2 build may differ. Configure Ethernet0/0 as a plain routed port without the VRF, then change the in-band VLAN 99 SVI addresses on the DSWs so they don't overlap the management subnet. |
| `ping 192.168.99.x` fails from AUTOMATION | Check `ip -br addr` (ens3), that the MGMT-SW links are up, and `show ip int br` on the switch's Ethernet0/0 |
| Ansible: `unable to open shell` / timeouts | Raise `command_timeout` in `ansible.cfg`; confirm `ssh admin@<ip>` works by hand |
| `An interface whose trunk encapsulation is "Auto" can not be configured to "trunk" mode` | The encapsulation task didn't run first. Make sure `trunk_encapsulation: dot1q` is set in `group_vars/all.yml` |
| Netmiko: `NetmikoAuthenticationException` | Wrong `NET_PASSWORD`, or the enable secret differs from the login password |
| Netmiko: `ReadTimeout` on `show running-config` | Slow node: raise `read_timeout` in `collect_live()` |
| HSRP both Active | Po1 down or VLAN missing on Po1, so hellos can't reach the peer. Check `show etherchannel summary` and `show interfaces trunk` |
