# Phase 5: Failover and Troubleshooting Tests

Five failures that can happen during or after installation, simulated in CML. For each one: break it, measure the impact, fix it, then record the root cause in `root_cause_analysis.md`.

> The **Expected** column is what the design should do. Fill in the **Measured** columns with what you actually see in your lab. Never copy the expected value into the measured column.

## Measurement method

1. **Logs with millisecond timestamps.** The baseline sets `service timestamps log datetime msec`, so every `%LINK`, `%LINEPROTO`, `%HSRP-5-STATECHANGE` and `%EC` message carries a precise time. Convergence = time of the first "down" message to the time of the message that restores forwarding (for example HSRP `Standby -> Active`).
   Turn on `terminal monitor` on DSW-01 and DSW-02 consoles, or read `show logging | include HSRP|LINK|EC` afterwards.
2. **Continuous ping from a test host.** On the PC console, ping across the routed path, e.g. from PC-CORP: `ping 192.168.20.10`. BusyBox ping sends one packet per second and numbers each reply (`seq=`). Lost packets = gap in `seq` numbers; approximate outage = lost packets x 1 s. If your ping supports `-i 0.2`, use it for 200 ms resolution.
3. **Before/after state** from the automation server:
   ```bash
   cd ansible
   ansible distribution -m cisco.ios.ios_command -a "commands='show standby brief'"
   ansible switches -m cisco.ios.ios_command -a "commands='show spanning-tree vlan 10 | include Root|Altn|Desg'"
   ansible distribution -m cisco.ios.ios_command -a "commands='show etherchannel summary'"
   ```
4. **Audit after recovery:** `make interfaces` must return READY again before you close the test.

Because management is out-of-band (Et0/0, MGMT VRF), the automation server stays connected during every test.

> **CML note:** how fast a neighbor notices a failure depends on whether it sees the link go down. Shutting an interface (`shutdown`) or stopping a node in CML usually signals link-down to the peer. If it doesn't, RSTP falls back to missing three hellos (about 6 s) and HSRP waits for its 10 s hold timer. Write down which method you used.

---

## Test 1: Primary distribution switch failure (DSW-01)

| | |
|---|---|
| **Simulate** | In CML, stop the DSW-01 node (or `reload` it from the console). Keep pings running from PC-CORP to 192.168.20.10 and from PC-FIN to 192.168.10.10. |
| **Expected** | Access switches move their root port to the uplink toward DSW-02 (RSTP alternate port, sub-second once link-down is seen). DSW-02 becomes STP root and HSRP goes `Standby -> Active` for VLANs 10/20/30/99 after the HSRP hold time (default 10 s). Total user impact is set by HSRP, about 10 s with default timers. |
| **Recovery** | Start DSW-01. Because of `preempt` and priority 110, it takes HSRP back as soon as it is up. Watch for a second, shorter outage during the takeback. |
| **Verify** | `show standby brief` (DSW-02 Active during failure, DSW-01 Active after recovery); `show spanning-tree root` on an ASW. |

| Measured item | Result |
|---|---|
| Method used (stop node / reload) | |
| Pings lost during failover | |
| HSRP Active on DSW-02 at (log timestamp) | |
| Convergence time (s) | |
| Pings lost during preempt/recovery | |
| Audit after recovery | |

**Possible improvement to test:** `standby <grp> timers msec 250 msec 750` cuts failover to under 1 s. Add `standby <grp> preempt delay minimum 60` so a rebooting DSW-01 doesn't take the gateway back before its uplinks are ready. Make the change in `group_vars/distribution.yml` if you adopt it.

---

## Test 2: Access switch uplink failure

| | |
|---|---|
| **Simulate** | On ASW-01: `interface Et0/1` then `shutdown` (the forwarding uplink to DSW-01). Ping from PC-CORP to 192.168.10.1 and to 192.168.20.10. |
| **Expected** | Et0/2 (RSTP alternate port toward DSW-02) becomes the root port almost immediately. HSRP doesn't change: traffic now flows ASW-01 -> DSW-02 -> Po1 -> DSW-01 (Active gateway). Expect 0-1 lost pings. |
| **Recovery** | `no shutdown`. Et0/1 returns as root port; RSTP proposal/agreement makes this fast. |
| **Verify** | `show spanning-tree vlan 10` on ASW-01 before, during and after. |

| Measured item | Result |
|---|---|
| Pings lost on failure | |
| Pings lost on restore | |
| New root port during failure | |
| Audit result during failure (expected: TRUNK FAIL, admin shutdown on ASW-01 Et0/1) | |

---

## Test 3: EtherChannel member failure

| | |
|---|---|
| **Simulate** | On DSW-01: `interface Et0/1` then `shutdown`. To force traffic across Po1, first repeat Test 2 (so ASW-01 uses DSW-02), then ping from PC-CORP. |
| **Expected** | Po1 stays up on the remaining member (`show etherchannel summary` shows Et0/1 down and Et0/2 `(P)`). STP sees no topology change because Po1 is one logical link. Expect 0 lost pings. |
| **Recovery** | `no shutdown`. LACP renegotiates and Et0/1 rejoins the bundle `(P)` in a few seconds. |
| **Verify** | `show etherchannel summary`, `show lacp neighbor`. |

| Measured item | Result |
|---|---|
| Po1 state during failure | |
| Pings lost | |
| Time for member to rejoin (s) | |

---

## Test 4: Incorrect VLAN assignment

| | |
|---|---|
| **Simulate** | A technician patches the Corporate PC into a Finance port, or mis-types the VLAN. On ASW-01: `interface Et0/3` then `switchport access vlan 20`. |
| **Expected** | PC-CORP (192.168.10.10) is now in the FINANCE broadcast domain and can't reach its gateway 192.168.10.1, so 100% loss until fixed. No STP or HSRP events: the network is "healthy" from the switches' point of view, which is why this kind of mistake is often missed. |
| **Detect** | `python3 netmiko/get_interfaces.py --device ASW-01` reports `ASW-01 Ethernet0/3 access ... FAIL (vlan=20 expected 10)`. |
| **Fix** | `cd ansible && ansible-playbook playbooks/provision.yml --limit ASW-01 --tags access` |

| Measured item | Result |
|---|---|
| Time from change to detection by audit | |
| Time to remediate with Ansible | |
| Audit after fix | |

---

## Test 5: Missing VLAN on a trunk

| | |
|---|---|
| **Simulate** | On ASW-02: `interface Et0/1` then `switchport trunk allowed vlan remove 20`. |
| **Expected** | This is the subtle one. With Rapid-**PVST**+, VLAN 20 has its own spanning tree. With VLAN 20 gone from Et0/1, Et0/2 becomes VLAN 20's root port and Finance traffic continues via DSW-02 -> Po1 -> DSW-01. Users notice at most a brief blip, and **the redundancy is silently gone**: a later DSW-02 or Et0/2 failure would take Finance down. |
| **Make it visible** | Also remove VLAN 20 from Et0/2 (`switchport trunk allowed vlan remove 20`) and PC-FIN loses its gateway completely. |
| **Detect** | `python3 netmiko/get_interfaces.py --device ASW-02` reports `ASW-02 Ethernet0/1 trunk ... FAIL (allowed=99 expected 20,99)` even while users report no problem. |
| **Fix** | `ansible-playbook playbooks/provision.yml --limit ASW-02 --tags trunks` (state `merged` adds the missing VLAN back) |

| Measured item | Result |
|---|---|
| Pings lost with one uplink pruned | |
| Pings lost with both uplinks pruned | |
| `show spanning-tree vlan 20` root port during fault | |
| Audit after fix | |

---

## Guest isolation check (run once, after provisioning)

| From PC-GUEST | Expected | Result |
|---|---|---|
| `ping 192.168.30.1` (own gateway) | success | |
| `ping 192.168.10.10` (PC-CORP) | fails (ACL deny) | |
| `ping 192.168.20.10` (PC-FIN) | fails (ACL deny) | |
| `ping 192.168.99.1` (management) | fails (ACL deny) | |

Confirm the hits: `show ip access-lists GUEST-RESTRICT` on DSW-01 (match counters on sequences 10-30 go up).

## Summary table (for the readiness report)

| # | Test | Expected impact | Measured impact | Recovered | Audit clean after |
|---|---|---|---|---|---|
| 1 | Primary distribution failure | ~10 s (HSRP hold) | | | |
| 2 | Access uplink failure | <1 s | | | |
| 3 | EtherChannel member failure | 0 s | | | |
| 4 | Incorrect VLAN assignment | full outage for host until fixed | | | |
| 5 | Missing VLAN on trunk | none to brief (redundancy lost) | | | |
