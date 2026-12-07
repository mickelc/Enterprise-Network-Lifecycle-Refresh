#!/usr/bin/env python3
"""Offline check of the Ansible data model - no switches or Ansible needed.

* Loads inventory, group_vars and host_vars with Ansible's precedence
  (all < parent group < group < host).
* Renders templates/device_model.j2 for every switch and validates the result.

Usage:  python3 tests/render_templates.py [--show HOST]
"""
import argparse
import json
import pathlib
import sys

import jinja2
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
ANS = ROOT / "ansible"


def load(path):
    return yaml.safe_load(path.read_text()) or {} if path.exists() else {}


def walk_groups(node, parents, out):
    """Return {host: [groups from outermost to innermost]}."""
    for gname, gdata in (node.get("children") or {}).items():
        chain = parents + [gname]
        for host, hvars in ((gdata or {}).get("hosts") or {}).items():
            out[host] = {"groups": chain, "inv": hvars or {}}
        walk_groups(gdata or {}, chain, out)
    return out


def host_vars():
    inv = load(ANS / "inventory.yml")["all"]
    hosts = walk_groups(inv, [], {})
    allv = load(ANS / "group_vars" / "all.yml")
    result, groups = {}, {"switches": []}
    for host, meta in hosts.items():
        v = dict(allv)
        for g in meta["groups"]:
            v.update(load(ANS / "group_vars" / f"{g}.yml"))
            groups.setdefault(g, []).append(host)
        v.update(meta["inv"])
        v.update(load(ANS / "host_vars" / f"{host}.yml"))
        v["inventory_hostname"] = host
        result[host] = v
    return result, groups


def env():
    e = jinja2.Environment(undefined=jinja2.StrictUndefined,
                           loader=jinja2.FileSystemLoader(str(ANS / "templates")),
                           extensions=["jinja2.ext.do"])
    e.filters["to_nice_json"] = lambda d, indent=4: json.dumps(d, indent=indent)
    return e


def check_model(host, m, v):
    errs = []
    names = [i["name"] for i in m["interfaces"]]
    if len(names) != len(set(names)):
        errs.append("duplicate interface in model")
    if {x["vlan_id"] for x in m["vlans"]} != {10, 20, 30, 99, 999}:
        errs.append("VLAN set mismatch")
    for u in v.get("unused_ports", []):
        i = next(x for x in m["interfaces"] if x["name"] == u)
        l2 = next(x for x in m["l2_interfaces"] if x["name"] == u)
        if i["enabled"] or l2["access"]["vlan"] != 999:
            errs.append(f"{u} not parked/shut")
    if v.get("trunk_encapsulation"):
        for t in [x for x in m["l2_interfaces"] if x["mode"] == "trunk"]:
            if t["trunk"].get("encapsulation") != v["trunk_encapsulation"]:
                errs.append(f"{t['name']} missing trunk encapsulation")
    if v["device_role"] == "distribution":
        for k in ("lag", "svi_l3", "guest_acl", "guest_acl_interfaces"):
            if k not in m:
                errs.append(f"missing {k}")
        aces = m["guest_acl"][0]["acls"][0]["aces"]
        if aces[-1]["grant"] != "permit" or not aces[-1]["source"].get("any"):
            errs.append("ACL must end with permit ip any any")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", metavar="HOST", help="print the rendered model for HOST")
    a = ap.parse_args()

    hv, groups = host_vars()
    e = env()
    failed = False
    for host, v in hv.items():
        model = yaml.safe_load(e.get_template("device_model.j2").render(**v))
        errs = check_model(host, model, v)
        print(f"{host:8} model OK ({len(model['interfaces'])} interfaces, "
              f"{len(model['l2_interfaces'])} L2 entries)" if not errs else f"{host:8} FAIL {errs}")
        failed |= bool(errs)
        if a.show == host:
            print(yaml.safe_dump(model, sort_keys=False))

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
