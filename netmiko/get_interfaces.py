#!/usr/bin/env python3
"""
Post-provisioning verification with Netmiko.

Connects to every switch in ansible/inventory.yml, retrieves the configured
interfaces (and the VLAN, STP, LACP, HSRP, ACL and save state around them),
prints them as tables, and checks each one against the approved plan in
ansible/group_vars + ansible/host_vars (the same data Ansible built from).

Usage
  python3 netmiko/get_interfaces.py                    # live, prompts for password
  NET_PASSWORD='Cisco123!' python3 netmiko/get_interfaces.py
  python3 netmiko/get_interfaces.py --device ASW-01    # one switch
  python3 netmiko/get_interfaces.py --from-dir reports/raw/<timestamp>   # re-check saved output offline
  python3 netmiko/get_interfaces.py --no-check         # just show the configured interfaces

Outputs
  reports/raw/<ts>/<HOST>/*.txt          raw command output (replayable with --from-dir)
  reports/interfaces_<ts>.csv            one row per interface with its check result
  reports/deployment_readiness_<ts>.md   readiness summary for leadership / field techs
Exit code: 0 = READY, 1 = NOT READY, 2 = setup error
"""
import argparse
import csv
import datetime as dt
import getpass
import os
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ANSIBLE = ROOT / "ansible"
REPORTS = ROOT / "reports"

COMMANDS = {
    "running_config": "show running-config",
    "interfaces_status": "show interfaces status",
    "etherchannel": "show etherchannel summary",
    "standby": "show standby brief",
    "persistence": "show archive config differences nvram:startup-config system:running-config",
}

GREEN, RED, YEL, BOLD, RST = ("\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m") \
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR") else ("",) * 5


def paint(text, width=0):
    t = text.ljust(width)
    if text.startswith("PASS"):
        return GREEN + t + RST
    if text.startswith(("FAIL", "UNREACH")):
        return RED + t + RST
    return YEL + t + RST


# ----------------------------------------------------------------------------
# 1. The approved plan, read from the Ansible variables
# ----------------------------------------------------------------------------
def _load(path):
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}


def load_plan():
    """Return {host: vars} using Ansible precedence: all < group < host."""
    inv = _load(ANSIBLE / "inventory.yml")["all"]
    plan = {}

    def walk(node, chain):
        for gname, g in (node.get("children") or {}).items():
            g = g or {}
            for host, hv in (g.get("hosts") or {}).items():
                v = dict(_load(ANSIBLE / "group_vars" / "all.yml"))
                for grp in chain + [gname]:
                    v.update(_load(ANSIBLE / "group_vars" / f"{grp}.yml"))
                v.update(hv or {})
                v.update(_load(ANSIBLE / "host_vars" / f"{host}.yml"))
                plan[host] = v
            walk(g, chain + [gname])

    walk(inv, [])
    return plan


def expand_vlans(text):
    """'10,20-22' -> {10, 20, 21, 22}; 'ALL' / None -> {'ALL'}"""
    if not text or str(text).upper() == "ALL":
        return {"ALL"}
    out = set()
    for part in str(text).replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-")
            out.update(range(int(a), int(b) + 1))
        elif part:
            out.add(int(part))
    return out


def short_if(name):
    """Ethernet0/1 -> Et0/1, Port-channel1 -> Po1, GigabitEthernet1/0/1 -> Gi1/0/1"""
    for long, short in (("GigabitEthernet", "Gi"), ("Ethernet", "Et"), ("Port-channel", "Po"), ("Vlan", "Vl")):
        if name.startswith(long):
            return short + name[len(long):]
    return name


# ----------------------------------------------------------------------------
# 2. Retrieval (live with Netmiko, or replay saved output)
# ----------------------------------------------------------------------------
def collect_live(host, ip, user, password, raw_dir):
    from netmiko import ConnectHandler  # imported here so --from-dir works without netmiko

    out = {}
    with ConnectHandler(device_type="cisco_xe", host=ip, username=user, password=password,
                        secret=password, timeout=30, fast_cli=False) as conn:
        conn.enable()
        for key, cmd in COMMANDS.items():
            out[key] = conn.send_command(cmd, read_timeout=60)
    d = raw_dir / host
    d.mkdir(parents=True, exist_ok=True)
    for key, text in out.items():
        (d / f"{key}.txt").write_text(text)
    return out


def collect_saved(host, src):
    d = src / host
    if not d.is_dir():
        raise FileNotFoundError(f"no saved output for {host} in {src}")
    return {k: (d / f"{k}.txt").read_text() if (d / f"{k}.txt").exists() else "" for k in COMMANDS}


# ----------------------------------------------------------------------------
# 3. Parsing
# ----------------------------------------------------------------------------
def parse_running_config(text):
    cfg = {"hostname": None, "interfaces": {}, "vlans": {}, "stp_mode": "pvst", "stp_priority": {}, "acls": {}}
    block, acl = None, None
    for line in text.splitlines():
        if not line.strip() or line.startswith("!"):
            block = acl = None
            continue
        if not line.startswith(" "):
            block = acl = None
            m = re.match(r"hostname (\S+)", line)
            if m:
                cfg["hostname"] = m.group(1)
            m = re.match(r"interface (\S+)", line)
            if m:
                block = cfg["interfaces"].setdefault(m.group(1), {
                    "description": "", "mode": "dynamic", "access_vlan": 1, "allowed": "ALL", "native": 1,
                    "encapsulation": None, "shutdown": False, "channel_group": None, "channel_mode": None,
                    "nonegotiate": False, "portfast": False, "bpduguard": False, "ip": None, "acl_in": None,
                    "standby": {}})
            m = re.match(r"vlan (\d+)$", line)
            if m:
                block = {"_vlan": int(m.group(1))}
                cfg["vlans"][int(m.group(1))] = ""
            m = re.match(r"spanning-tree mode (\S+)", line)
            if m:
                cfg["stp_mode"] = m.group(1)
            m = re.match(r"spanning-tree vlan (\S+) priority (\d+)", line)
            if m:
                for v in expand_vlans(m.group(1)):
                    cfg["stp_priority"][v] = int(m.group(2))
            m = re.match(r"ip access-list extended (\S+)", line)
            if m:
                acl = cfg["acls"].setdefault(m.group(1), [])
            continue

        s = line.strip()
        if acl is not None:
            acl.append(s)
            continue
        if block is None:
            continue
        if "_vlan" in block:
            m = re.match(r"name (\S+)", s)
            if m:
                cfg["vlans"][block["_vlan"]] = m.group(1)
            continue
        rules = [
            (r"description (.+)", lambda m: block.update(description=m.group(1))),
            (r"switchport mode (\S+)", lambda m: block.update(mode=m.group(1))),
            (r"switchport access vlan (\d+)", lambda m: block.update(access_vlan=int(m.group(1)))),
            (r"switchport trunk allowed vlan add (\S+)", lambda m: block.update(allowed=block["allowed"] + "," + m.group(1))),
            (r"switchport trunk allowed vlan (?!add)(\S+)", lambda m: block.update(allowed=m.group(1))),
            (r"switchport trunk native vlan (\d+)", lambda m: block.update(native=int(m.group(1)))),
            (r"switchport trunk encapsulation (\S+)", lambda m: block.update(encapsulation=m.group(1))),
            (r"switchport nonegotiate", lambda m: block.update(nonegotiate=True)),
            (r"shutdown$", lambda m: block.update(shutdown=True)),
            (r"channel-group (\d+) mode (\S+)", lambda m: block.update(channel_group=int(m.group(1)), channel_mode=m.group(2))),
            (r"spanning-tree portfast", lambda m: block.update(portfast=True)),
            (r"spanning-tree bpduguard enable", lambda m: block.update(bpduguard=True)),
            (r"ip address (\S+) (\S+)", lambda m: block.update(ip=m.group(1))),
            (r"ip access-group (\S+) in", lambda m: block.update(acl_in=m.group(1))),
            (r"standby (\d+) ip (\S+)", lambda m: block["standby"].setdefault(int(m.group(1)), {}).update(vip=m.group(2))),
            (r"standby (\d+) priority (\d+)", lambda m: block["standby"].setdefault(int(m.group(1)), {}).update(priority=int(m.group(2)))),
            (r"standby (\d+) preempt", lambda m: block["standby"].setdefault(int(m.group(1)), {}).update(preempt=True)),
        ]
        for pattern, action in rules:
            m = re.match(pattern, s)
            if m:
                action(m)
                break
    return cfg


def parse_status(text):
    """show interfaces status -> {'Et0/1': 'connected', ...}"""
    out = {}
    for line in text.splitlines():
        m = re.match(r"(\S+)\s.*?\b(connected|notconnect|disabled|err-disabled|inactive|suspended|monitoring)\b", line)
        if m and not line.startswith("Port"):
            out[m.group(1)] = m.group(2)
    return out


def parse_etherchannel(text):
    po = {m.group(1): m.group(2) for m in re.finditer(r"\b(Po\d+)\(([A-Za-z]+)\)", text)}
    members = {m.group(1): m.group(2) for m in re.finditer(r"\b((?:Et|Gi)\d+/\d+(?:/\d+)?)\(([A-Za-z])\)", text)}
    return po, members


def parse_standby(text):
    """show standby brief -> {(vlan_if, group): state}"""
    out = {}
    for line in text.splitlines():
        m = re.match(r"(Vl\d+)\s+(\d+)\s+\d+\s+P?\s*(Active|Standby|Speak|Listen|Init|Learn)\b", line)
        if m:
            out[(m.group(1), int(m.group(2)))] = m.group(3)
    return out


# ----------------------------------------------------------------------------
# 4. Checks
# ----------------------------------------------------------------------------
def check_device(host, plan, raw):
    """Return (interface_rows, findings) where findings = [(category, item, ok, detail)]."""
    cfg = parse_running_config(raw["running_config"])
    status = parse_status(raw["interfaces_status"])
    po_state, member_state = parse_etherchannel(raw["etherchannel"])
    hsrp_state = parse_standby(raw["standby"])
    ifs = cfg["interfaces"]
    rows, findings = [], []

    def add(cat, item, errors):
        findings.append((cat, item, not errors, "; ".join(errors) or "-"))
        return errors

    add("MGMT", "hostname", [] if cfg["hostname"] == host else [f"hostname={cfg['hostname']}"])

    for v in plan["vlans"]:
        have = cfg["vlans"].get(v["vlan_id"])
        add("VLAN", f"VLAN {v['vlan_id']}", ["missing"] if have is None else
            ([] if have == v["name"] else [f"name={have or '(none)'} expected {v['name']}"]))

    pc = plan.get("port_channel") if plan.get("device_role") == "distribution" else None
    expected = []
    for t in plan.get("trunk_ports", []):
        expected.append(("TRUNK", t["name"], "trunk", t["allowed_vlans"], None))
    if pc:
        for m in pc["members"]:
            expected.append(("LACP", m, "po-member", pc["allowed_vlans"], pc["id"]))
        expected.append(("TRUNK", f"Port-channel{pc['id']}", "port-chan", pc["allowed_vlans"], None))
    for a in plan.get("access_ports", []):
        expected.append(("ACCESS", a["name"], "access", a["vlan"], None))
    for u in plan.get("unused_ports", []):
        expected.append(("UNUSED", u, "unused", plan["blackhole_vlan"], None))

    for cat, name, role, want, po in expected:
        i = ifs.get(name)
        if i is None:
            add(cat, name, ["interface not in running-config"])
            rows.append([host, name, role, "-", "-", "-", "-", "FAIL", "missing"])
            continue
        errs = []
        if role in ("trunk", "po-member", "port-chan"):
            vlans = f"{i['allowed']} n{i['native']}"
            if i["mode"] != "trunk":
                errs.append(f"mode={i['mode']}")
            if expand_vlans(i["allowed"]) != expand_vlans(want):
                errs.append(f"allowed={i['allowed']} expected {want}")
            if i["native"] != plan["trunk_native_vlan"]:
                errs.append(f"native={i['native']}")
            if i["shutdown"]:
                errs.append("shutdown")
            if role == "po-member" and (i["channel_group"] != po or i["channel_mode"] != "active"):
                errs.append(f"channel-group={i['channel_group']} {i['channel_mode']} expected {po} active")
            if role == "po-member" and member_state.get(short_if(name)) not in (None, "P"):
                errs.append(f"bundle flag ({member_state.get(short_if(name))}) not P")
        elif role == "access":
            vlans = str(i["access_vlan"])
            if i["mode"] != "access":
                errs.append(f"mode={i['mode']}")
            if i["access_vlan"] != want:
                errs.append(f"vlan={i['access_vlan']} expected {want}")
            if i["shutdown"]:
                errs.append("shutdown")
            if not (i["portfast"] and i["bpduguard"]):
                errs.append("portfast/bpduguard missing")
        else:
            vlans = str(i["access_vlan"])
            if i["access_vlan"] != want:
                errs.append(f"vlan={i['access_vlan']} expected {want}")
            if not i["shutdown"]:
                errs.append("NOT shut down")
        add(cat, name, errs)
        state = "down(admin)" if i["shutdown"] else status.get(short_if(name), "-")
        rows.append([host, name, role, i["description"][:24], i["mode"], vlans, state,
                     "PASS" if not errs else "FAIL", "; ".join(errs) or "-"])

    # STP
    errs = [] if cfg["stp_mode"] == plan["stp_mode"] else [f"mode={cfg['stp_mode']}"]
    if plan.get("stp_priority"):
        for v in expand_vlans(plan["stp_vlans"]):
            if cfg["stp_priority"].get(v, 32768) != plan["stp_priority"]:
                errs.append(f"vlan {v} priority={cfg['stp_priority'].get(v, 32768)}")
    add("STP", "spanning-tree", errs)

    if pc:
        po_name = f"Po{pc['id']}"
        flags = po_state.get(po_name, "missing")
        add("LACP", f"{po_name} state", [] if flags == "SU" else [f"{po_name} flags={flags} expected SU"])
        for s in plan["svis"]:
            name = f"Vlan{s['vlan']}"
            i = ifs.get(name, {})
            g = i.get("standby", {}).get(s["vlan"], {})
            want_ip = f"{s['network']}.{plan['svi_host_octet']}"
            want_state = "Active" if plan["hsrp_priority"] > 100 else "Standby"
            have_state = hsrp_state.get((f"Vl{s['vlan']}", s["vlan"]))
            errs = []
            if i.get("ip") != want_ip:
                errs.append(f"ip={i.get('ip')} expected {want_ip}")
            if g.get("vip") != f"{s['network']}.{plan['hsrp_vip_octet']}":
                errs.append(f"vip={g.get('vip')}")
            if g.get("priority", 100) != plan["hsrp_priority"]:
                errs.append(f"priority={g.get('priority', 100)}")
            if plan["hsrp_preempt"] and not g.get("preempt"):
                errs.append("preempt missing")
            if have_state != want_state:
                errs.append(f"state={have_state} expected {want_state}")
            add("HSRP", name, errs)
        acl = plan["guest_acl"]
        rules = cfg["acls"].get(acl["name"])
        errs = []
        if not rules:
            errs.append(f"{acl['name']} not defined")
        elif len(rules) != len(acl["aces"]):
            errs.append(f"{len(rules)} entries, expected {len(acl['aces'])}")
        if ifs.get(acl["interface"], {}).get("acl_in") != acl["name"]:
            errs.append(f"not applied {acl['direction']} on {acl['interface']}")
        add("ACL", acl["name"], errs)

    persisted = "No changes were found" in raw["persistence"]
    add("PERSIST", "startup-config", [] if persisted else ["running-config not saved"])
    return rows, findings


# ----------------------------------------------------------------------------
# 5. Main
# ----------------------------------------------------------------------------
CATS = [("MGMT", "Management connectivity"), ("VLAN", "VLAN configuration"), ("TRUNK", "Trunk configuration"),
        ("ACCESS", "Access port assignment"), ("UNUSED", "Unused port security"), ("STP", "STP root placement"),
        ("LACP", "EtherChannel (LACP)"), ("HSRP", "Gateway redundancy (HSRP)"), ("ACL", "Guest isolation ACL"),
        ("PERSIST", "Configuration persistence")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--device", action="append", help="limit to one or more switches")
    ap.add_argument("--from-dir", type=pathlib.Path, help="re-check saved raw output instead of connecting")
    ap.add_argument("--no-check", action="store_true", help="only show configured interfaces")
    a = ap.parse_args()

    plan = load_plan()
    hosts = a.device or list(plan)
    unknown = [h for h in hosts if h not in plan]
    if unknown:
        sys.exit(f"unknown device(s): {unknown}")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    raw_dir = REPORTS / "raw" / stamp
    user = os.environ.get("NET_USER", "admin")
    password = None
    if not a.from_dir:
        password = os.environ.get("NET_PASSWORD") or getpass.getpass(f"Password for {user}: ")

    def fetch(host):
        try:
            if a.from_dir:
                return host, collect_saved(host, a.from_dir), None
            return host, collect_live(host, plan[host]["ansible_host"], user, password, raw_dir), None
        except Exception as exc:  # report unreachable devices instead of crashing the run
            return host, None, f"{type(exc).__name__}: {exc}"

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(fetch, hosts))

    line = "=" * 108
    print(f"{line}\n{'NETWORK REFRESH - CONFIGURED INTERFACES (Netmiko)':^108}\n{line}")
    if a.from_dir:
        print(f"{YEL}Source: saved output in {a.from_dir} (not live devices){RST}")
    fmt = "{:<8} {:<15} {:<10} {:<25} {:<7} {:<16} {:<12} {}"
    print(fmt.format("DEVICE", "INTERFACE", "ROLE", "DESCRIPTION", "MODE", "VLAN(S)", "STATUS", "" if a.no_check else "COMPLIANCE"))
    print("-" * 108)

    all_rows, all_findings, reachable = [], [], 0
    for host, raw, err in results:
        if err:
            print(fmt.format(host, "-", "-", "-", "-", "-", "-", paint("UNREACHABLE")) + f"  ({err[:60]})")
            all_findings.append(("MGMT", host, "hostname", False, err[:120]))
            continue
        reachable += 1
        rows, findings = check_device(host, plan[host], raw)
        all_findings += [(c, host, item, ok, d) for c, item, ok, d in findings]
        for r in rows:
            result = "" if a.no_check else paint(r[7]) + ("" if r[7] == "PASS" else f"  ({r[8]})")
            print(fmt.format(*r[:7], result))
        all_rows += rows

    REPORTS.mkdir(exist_ok=True)
    csv_path = REPORTS / f"interfaces_{stamp}.csv"
    with csv_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["device", "interface", "role", "description", "mode", "vlans", "status", "result", "detail"])
        w.writerows(all_rows)

    if a.no_check:
        print(f"\nSaved: {csv_path.relative_to(ROOT)}")
        return 0

    # ---- readiness summary ----
    total = len(all_findings)
    passed = sum(1 for f in all_findings if f[3])
    vlan_f = [f for f in all_findings if f[0] == "VLAN"]
    print(f"\n{line}\n{'DEPLOYMENT READINESS REPORT':^108}\n{line}")
    print(f"{'Devices audited':<30} {reachable}/{len(hosts)}")
    print(f"{'VLAN checks':<30} {sum(f[3] for f in vlan_f)}/{len(plan[hosts[0]]['vlans']) * len(hosts)}")
    print(f"{'All checks':<30} {passed}/{total}")
    print(f"{'Compliance':<30} {passed * 100 // max(total, 1)}%\n")
    ready = reachable == len(hosts)
    cat_lines = []
    for key, label in CATS:
        fs = [f for f in all_findings if f[0] == key]
        if not fs:
            res = "NOT TESTED"
        elif any(not f[3] for f in fs):
            res = "FAIL"
        elif reachable < len(hosts) and key != "MGMT":
            res = "INCOMPLETE"
        else:
            res = "PASS"
        ready &= res == "PASS"
        cat_lines.append((label, res, f"{sum(f[3] for f in fs)}/{len(fs)}"))
        print(f"{label:<30} {paint(res, 11)} ({sum(f[3] for f in fs)}/{len(fs)})")

    status = "READY FOR SHIPMENT" if ready else "NOT READY - remediation required"
    print(f"\n{BOLD}{GREEN if ready else RED}Deployment status: {status}{RST}")
    bad = [f for f in all_findings if not f[3]]
    if bad:
        print("\nFindings:")
        for c, h, item, _, d in bad:
            print(f"  - [{c}] {h} {item}: {d}")

    md = REPORTS / f"deployment_readiness_{stamp}.md"
    with md.open("w") as f:
        f.write("# Deployment Readiness Report\n\n| Item | Value |\n|---|---|\n")
        f.write(f"| Generated | {dt.datetime.now():%Y-%m-%d %H:%M} |\n")
        f.write(f"| Data source | {'saved output ' + str(a.from_dir) if a.from_dir else 'live (Netmiko over SSH)'} |\n")
        f.write(f"| Devices audited | {reachable}/{len(hosts)} |\n| All checks | {passed}/{total} |\n")
        f.write(f"| **Deployment status** | **{status}** |\n\n## Categories\n\n| Category | Result | Passed |\n|---|---|---|\n")
        for label, res, cnt in cat_lines:
            f.write(f"| {label} | {res} | {cnt} |\n")
        f.write("\n## Findings\n\n" + ("\n".join(f"- **{c}** `{h}` {i}: {d}" for c, h, i, _, d in bad) or "None.") + "\n")
        f.write(f"\nPer-interface detail: `{csv_path.relative_to(ROOT)}`\n")
    print(f"\nSaved: {csv_path.relative_to(ROOT)}\n       {md.relative_to(ROOT)}")
    if not a.from_dir:
        print(f"       {raw_dir.relative_to(ROOT)}/ (replay with --from-dir)")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
