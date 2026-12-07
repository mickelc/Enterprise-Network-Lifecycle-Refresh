# Root Cause Analysis: Phase 5 Incidents

One record per simulated incident. Root cause and corrective action are known because the failure was injected on purpose. Timeline and impact must come from your measurements in `failover_testing.md`.

Format: **Summary, Impact, Detection, Timeline, Root cause, Corrective action, Preventive action.**

---

## INC-01: Primary distribution switch failure

- **Summary:** DSW-01 (STP root, HSRP active) went offline.
- **Impact:** _measured_ seconds of lost connectivity for VLANs 10/20/30/99 until DSW-02 took over the gateway.
- **Detection:** `%HSRP-5-STATECHANGE: Vlan10 Grp 10 state Standby -> Active` on DSW-02; access switches log a root port change.
- **Timeline:** failure _hh:mm:ss.mmm_ / DSW-02 Active _hh:mm:ss.mmm_ / DSW-01 restored _hh:mm:ss.mmm_ / preempt complete _hh:mm:ss.mmm_
- **Root cause:** Loss of the primary distribution switch (simulated hardware/power failure).
- **Corrective action:** Redundancy worked as designed: HSRP failover to DSW-02 and RSTP re-rooting. DSW-01 restored, and HSRP preempt returned it to Active.
- **Preventive action:** Evaluate sub-second HSRP timers and a preempt delay (see Test 1). Put DSW-01 and DSW-02 on separate power feeds at the site.

## INC-02: Access switch uplink failure

- **Summary:** ASW-01 uplink Et0/1 to DSW-01 went down.
- **Impact:** _measured_ (expected under 1 s).
- **Detection:** `%LINK-3-UPDOWN` on ASW-01 Et0/1; the Netmiko check flags the trunk as shutdown.
- **Root cause:** Uplink failure (simulated cable/optic fault, administratively shut).
- **Corrective action:** RSTP promoted the alternate port Et0/2. Link restored with `no shutdown`.
- **Preventive action:** Label both uplinks per `installation_guide.md`. Alert on any access switch running on a single uplink.

## INC-03: EtherChannel member failure

- **Summary:** One of two Po1 members between the distribution switches failed.
- **Impact:** _measured_ (expected none). Po1 bandwidth halved.
- **Detection:** `%EC-5-BUNDLE`/`UNBUNDLE` logs; `show etherchannel summary` shows one member down. The Netmiko check also flags it, because it reads the member's bundle flag (not `P`), even though the config is intact.
- **Root cause:** Physical member failure (simulated).
- **Corrective action:** Member restored. LACP re-bundled it automatically.
- **Preventive action:** Monitor Po1 member count (SNMP/telemetry). Use diverse cable paths between DSW-01 and DSW-02.

## INC-04: Incorrect VLAN assignment

- **Summary:** ASW-01 Et0/3 (Corporate) was configured in VLAN 20.
- **Impact:** _measured_. PC-CORP lost its gateway completely.
- **Detection:** No alarms on the switches. Found by `netmiko/get_interfaces.py`: `vlan=20 expected 10`.
- **Root cause:** Manual configuration change outside the automation workflow (human error).
- **Corrective action:** `ansible-playbook playbooks/provision.yml --limit ASW-01 --tags access` restored VLAN 10. The audit returned to PASS.
- **Preventive action:** All port changes go through `host_vars` + Ansible. Run the Netmiko check on a schedule (cron or CI) to catch manual drift.

## INC-05: Missing VLAN on a trunk

- **Summary:** VLAN 20 was removed from ASW-02's uplink Et0/1.
- **Impact:** _measured_. With one uplink pruned, Finance kept working through DSW-02, but **without redundancy**.
- **Detection:** No user complaints. Found by `netmiko/get_interfaces.py`: `allowed=99 expected 20,99`.
- **Root cause:** Trunk allowed-list edited by hand (simulated `switchport trunk allowed vlan remove 20`). A common real-world variant is forgetting the `add` keyword, which *replaces* the whole list.
- **Corrective action:** `ansible-playbook playbooks/provision.yml --limit ASW-02 --tags trunks` re-added VLAN 20.
- **Preventive action:** Trunk allowed lists live only in `host_vars`. The audit compares the exact allowed list, not just "VLAN exists", so silent loss of redundancy is caught.

---

## Lessons learned

1. Redundancy hides config errors. INC-05 shows why a config audit is needed in addition to ping tests.
2. Config drift (INC-04, INC-05) is caught by the Netmiko config check. Operational failures (INC-01 to INC-03) are caught by logs and show commands. A readiness sign-off needs both.
3. Keep management out-of-band during testing so the tooling keeps working while the data plane is broken.
