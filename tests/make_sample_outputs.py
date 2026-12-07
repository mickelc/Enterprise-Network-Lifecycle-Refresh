#!/usr/bin/env python3
"""Build sample switch output so netmiko/get_interfaces.py can be tested offline.

  tests/sample_outputs/compliant/<HOST>/*.txt   matches the Ansible plan
  tests/sample_outputs/drift/<HOST>/*.txt       five injected faults (the Phase 5 incidents)

This is IOS-style text generated from the plan, NOT output captured from a lab.
After your first live run, compare it with reports/raw/<timestamp>/ and adjust
the parsers in get_interfaces.py if your IOL-L2 image prints anything differently.
"""
import copy
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "netmiko"))
from get_interfaces import load_plan, short_if  # noqa: E402

OUT = ROOT / "tests" / "sample_outputs"


def model(host, v):
    """Device state as plain dicts, easy to break on purpose."""
    pc = v.get("port_channel") if v["device_role"] == "distribution" else None
    ifs = {"Ethernet0/0": {"routed": True, "desc": "OOB-MGMT", "ip": v["ansible_host"]}}
    for t in v["trunk_ports"]:
        ifs[t["name"]] = {"desc": t["description"], "mode": "trunk", "allowed": t["allowed_vlans"]}
    if pc:
        for m in pc["members"]:
            ifs[m] = {"desc": f"PO{pc['id']}-MEMBER", "mode": "trunk", "allowed": pc["allowed_vlans"], "cg": pc["id"]}
        ifs[f"Port-channel{pc['id']}"] = {"desc": pc["description"], "mode": "trunk", "allowed": pc["allowed_vlans"]}
    for a in v["access_ports"]:
        ifs[a["name"]] = {"desc": a["description"], "mode": "access", "vlan": a["vlan"], "edge": True}
    for u in v["unused_ports"]:
        ifs[u] = {"desc": "UNUSED-VLAN999-SHUTDOWN", "mode": "access", "vlan": v["blackhole_vlan"], "shut": True}
    svis = {}
    if pc:
        for s in v["svis"]:
            svis[s["vlan"]] = {"ip": f"{s['network']}.{v['svi_host_octet']}", "vip": f"{s['network']}.{v['hsrp_vip_octet']}",
                               "prio": v["hsrp_priority"], "state": "Active" if v["hsrp_priority"] > 100 else "Standby"}
    return {"host": host, "v": v, "ifs": ifs, "svis": svis, "vlans": {x["vlan_id"]: x["name"] for x in v["vlans"]},
            "po_flags": "SU", "saved": True}


def render(m):
    v = m["v"]
    rc = [f"hostname {m['host']}", "!", "vtp mode transparent", "!"]
    for vid, name in m["vlans"].items():
        rc += [f"vlan {vid}", f" name {name}", "!"]
    rc += ["spanning-tree mode rapid-pvst", "spanning-tree extend system-id"]
    if v.get("stp_priority"):
        rc.append(f"spanning-tree vlan {v['stp_vlans']} priority {v['stp_priority']}")
    rc.append("!")
    for name, i in m["ifs"].items():
        rc.append(f"interface {name}")
        rc.append(f" description {i['desc']}")
        if i.get("routed"):
            rc += [" no switchport", " vrf forwarding MGMT", f" ip address {i['ip']} 255.255.255.0", "!"]
            continue
        if i["mode"] == "trunk":
            rc += [f" switchport trunk allowed vlan {i['allowed']}", " switchport trunk encapsulation dot1q",
                   f" switchport trunk native vlan {v['trunk_native_vlan']}", " switchport mode trunk",
                   " switchport nonegotiate"]
            if i.get("cg"):
                rc.append(f" channel-group {i['cg']} mode active")
        else:
            rc += [f" switchport access vlan {i['vlan']}", " switchport mode access"]
            if i.get("edge"):
                rc += [" spanning-tree portfast", " spanning-tree bpduguard enable"]
            if i.get("shut"):
                rc.append(" shutdown")
        rc.append("!")
    for vid, s in m["svis"].items():
        rc += [f"interface Vlan{vid}", f" ip address {s['ip']} 255.255.255.0"]
        if vid == 30:
            rc.append(" ip access-group GUEST-RESTRICT in")
        rc += [" standby version 2", f" standby {vid} ip {s['vip']}", f" standby {vid} priority {s['prio']}",
               f" standby {vid} preempt", "!"]
    if m["svis"]:
        rc += ["ip access-list extended GUEST-RESTRICT",
               " 10 deny ip 192.168.30.0 0.0.0.255 192.168.10.0 0.0.0.255",
               " 20 deny ip 192.168.30.0 0.0.0.255 192.168.20.0 0.0.0.255",
               " 30 deny ip 192.168.30.0 0.0.0.255 192.168.99.0 0.0.0.255",
               " 40 permit ip any any", "!"]
    rc.append("end")

    st = ["Port      Name               Status       Vlan       Duplex  Speed Type"]
    for name, i in m["ifs"].items():
        if name.startswith("Port") or i.get("routed"):
            continue
        state = "disabled" if i.get("shut") else "connected"
        vlan = "trunk" if i["mode"] == "trunk" else str(i["vlan"])
        st.append(f"{short_if(name):<9} {i['desc'][:18]:<18} {state:<12} {vlan:<10} auto    auto  unknown")

    ec = ""
    if m["svis"]:
        mem = " ".join(f"{short_if(n)}({'P' if i.get('cg') else 'D'})" for n, i in m["ifs"].items() if "cg" in i or n in v["port_channel"]["members"])
        ec = ("Flags:  D - down        P - bundled in port-channel\n\nNumber of channel-groups in use: 1\n"
              "Group  Port-channel  Protocol    Ports\n------+-------------+-----------+------\n"
              f"1      Po1({m['po_flags']})       LACP        {mem}\n")
    sb = ""
    if m["svis"]:
        sb = "                     P indicates configured to preempt.\nInterface   Grp  Pri P State   Active          Standby         Virtual IP\n"
        for vid, s in m["svis"].items():
            sb += f"Vl{vid:<9} {vid:<4} {s['prio']:<3} P {s['state']:<7} local           unknown         {s['vip']}\n"
    pers = "!No changes were found\n" if m["saved"] else "!Contextual Config Diffs:\nvlan 30\n +name GUESTS\n -name GUEST\n"
    return {"running_config": "\n".join(rc) + "\n", "interfaces_status": "\n".join(st) + "\n",
            "etherchannel": ec, "standby": sb, "persistence": pers}


def drift(ms):
    ms["ASW-02"]["ifs"]["Ethernet0/1"]["allowed"] = "99"            # 1. missing VLAN on trunk
    ms["ASW-01"]["ifs"]["Ethernet0/3"]["vlan"] = 20                 # 2. wrong VLAN on user port
    ms["ASW-03"]["ifs"]["Ethernet1/2"].pop("shut")                  # 3. unused port left enabled
    del ms["DSW-02"]["ifs"]["Ethernet0/2"]["cg"]                    # 4. Po1 member removed
    ms["DSW-02"]["vlans"][30] = "GUESTS"                            # 5. VLAN typo, not saved
    ms["DSW-02"]["saved"] = False


def write(name, ms):
    root = OUT / name
    shutil.rmtree(root, ignore_errors=True)
    for host, m in ms.items():
        d = root / host
        d.mkdir(parents=True)
        for key, text in render(m).items():
            (d / f"{key}.txt").write_text(text)


if __name__ == "__main__":
    plan = load_plan()
    good = {h: model(h, v) for h, v in plan.items()}
    write("compliant", good)
    bad = copy.deepcopy(good)
    drift(bad)
    write("drift", bad)
    print("wrote tests/sample_outputs/compliant and tests/sample_outputs/drift")
