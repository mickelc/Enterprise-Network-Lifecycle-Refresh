#!/usr/bin/env python3
"""Generate the CML lab file and the day-0 bootstrap configs.

  python3 cml/build_topology.py
    -> cml/bootstrap/<DEVICE>.cfg          day-0 config per switch (Phase 2)
    -> cml/lifecycle_refresh_lab.yaml      import into CML: Tools -> Import / Lab Manager -> Import

Change SWITCH_NODE_DEF if your CML uses a different IOL-L2 node definition ID
(check Tools -> Node and Image Definitions).
"""
import pathlib
import yaml

HERE = pathlib.Path(__file__).resolve().parent
SWITCH_NODE_DEF = "ioll2-xe"          # IOL-L2 (IOS XE layer-2 switch, lightweight container)
SWITCH_IFACES = ["Ethernet0/0", "Ethernet0/1", "Ethernet0/2", "Ethernet0/3",
                 "Ethernet1/0", "Ethernet1/1", "Ethernet1/2", "Ethernet1/3"]
USERNAME, PASSWORD = "admin", "Cisco123!"   # lab-only credentials, change for anything real

SWITCHES = {
    "DSW-01": {"ip": "192.168.99.11", "xy": (-240, -60)},
    "DSW-02": {"ip": "192.168.99.12", "xy": (240, -60)},
    "ASW-01": {"ip": "192.168.99.21", "xy": (-400, 200)},
    "ASW-02": {"ip": "192.168.99.22", "xy": (0, 200)},
    "ASW-03": {"ip": "192.168.99.23", "xy": (400, 200)},
}
PCS = {  # host, access switch, vlan, ip
    "PC-CORP":  ("ASW-01", 10, "192.168.10.10"),
    "PC-FIN":   ("ASW-02", 20, "192.168.20.10"),
    "PC-GUEST": ("ASW-03", 30, "192.168.30.10"),
}
# (node A, port A, node B, port B)
DATA_LINKS = [
    ("DSW-01", "Ethernet0/1", "DSW-02", "Ethernet0/1"),   # Po1 member
    ("DSW-01", "Ethernet0/2", "DSW-02", "Ethernet0/2"),   # Po1 member
    ("DSW-01", "Ethernet0/3", "ASW-01", "Ethernet0/1"),
    ("DSW-01", "Ethernet1/0", "ASW-02", "Ethernet0/1"),
    ("DSW-01", "Ethernet1/1", "ASW-03", "Ethernet0/1"),
    ("DSW-02", "Ethernet0/3", "ASW-01", "Ethernet0/2"),
    ("DSW-02", "Ethernet1/0", "ASW-02", "Ethernet0/2"),
    ("DSW-02", "Ethernet1/1", "ASW-03", "Ethernet0/2"),
    ("ASW-01", "Ethernet0/3", "PC-CORP", "eth0"),
    ("ASW-02", "Ethernet0/3", "PC-FIN", "eth0"),
    ("ASW-03", "Ethernet0/3", "PC-GUEST", "eth0"),
]


def bootstrap(name, ip):
    """Day-0: just enough for Ansible and Netmiko to log in over SSH."""
    return f"""! ===== {name} day-0 bootstrap (Phase 2) =====
hostname {name}
no ip domain lookup
ip domain name lab.local
service timestamps log datetime msec
service timestamps debug datetime msec
service password-encryption
!
username {USERNAME} privilege 15 secret {PASSWORD}
enable secret {PASSWORD}
aaa new-model
aaa authentication login default local
aaa authorization exec default local
!
! ---- Out-of-band management: Ethernet0/0 as a routed port in VRF MGMT ----
vrf definition MGMT
 address-family ipv4
 exit-address-family
interface Ethernet0/0
 description OOB-MGMT-TO-AUTOMATION-SERVER
 no switchport
 vrf forwarding MGMT
 ip address {ip} 255.255.255.0
 no shutdown
!
! ---- SSH for Ansible ----
crypto key generate rsa modulus 2048
ip ssh version 2
ip ssh time-out 60
line con 0
 logging synchronous
 exec-timeout 0 0
line vty 0 15
 transport input ssh
 exec-timeout 30 0
!
no ip http server
no ip http secure-server
end
"""


def ubuntu_cloud_init():
    return """#cloud-config
hostname: automation
manage_etc_hosts: true
system_info:
  default_user:
    name: cisco
password: cisco
chpasswd: { expire: false }
ssh_pwauth: true
write_files:
  - path: /etc/netplan/60-lab.yaml
    permissions: '0600'
    content: |
      network:
        version: 2
        ethernets:
          ens2:
            dhcp4: true          # internet via the External Connector (NAT)
          ens3:
            dhcp4: false
            addresses: [192.168.99.100/24]   # OOB management network
packages: [git, jq, curl, python3-venv, python3-pip, sshpass, tree]
package_update: true
runcmd:
  - netplan apply
"""


def alpine_config(name, vlan, ip):
    gw = ip.rsplit(".", 1)[0] + ".1"
    return f"""# sourced at boot by the CML Alpine node
hostname {name}
USERNAME=cisco
PASSWORD=cisco
# VLAN {vlan} test host - gateway is the HSRP virtual IP
ip link set dev eth0 up
ip address add {ip}/24 dev eth0
ip route add default via {gw}
"""


def main():
    (HERE / "bootstrap").mkdir(exist_ok=True)
    nodes, links, ifmap = [], [], {}

    def node(label, nd, xy, config, iface_labels):
        nid = f"n{len(nodes)}"
        ifs = []
        for slot, lab in enumerate(iface_labels):
            iid = f"i{slot}"
            ifs.append({"id": iid, "label": lab, "slot": slot, "type": "physical"})
            ifmap[(label, lab)] = (nid, iid)
        nodes.append({"id": nid, "label": label, "node_definition": nd,
                      "x": xy[0], "y": xy[1], "configuration": config,
                      "tags": [], "interfaces": ifs})

    sw_ifaces = SWITCH_IFACES
    for name, d in SWITCHES.items():
        cfg = bootstrap(name, d["ip"])
        (HERE / "bootstrap" / f"{name}.cfg").write_text(cfg)
        node(name, SWITCH_NODE_DEF, d["xy"], cfg, sw_ifaces)
    for pc, (sw, vlan, ip) in PCS.items():
        x = SWITCHES[sw]["xy"][0]
        node(pc, "alpine", (x, 380), alpine_config(pc, vlan, ip), ["eth0"])
    node("MGMT-SW", "unmanaged_switch", (0, -300), "", [f"port{i}" for i in range(8)])
    node("AUTOMATION", "ubuntu", (-320, -300), ubuntu_cloud_init(), ["ens2", "ens3"])
    node("INTERNET", "external_connector", (-560, -300), "NAT", ["port"])

    def link(a, pa, b, pb):
        n1, i1 = ifmap[(a, pa)]
        n2, i2 = ifmap[(b, pb)]
        links.append({"id": f"l{len(links)}", "n1": n1, "i1": i1, "n2": n2, "i2": i2,
                      "label": f"{a}:{pa} <-> {b}:{pb}"})

    for l in DATA_LINKS:
        link(*l)
    for port, name in enumerate(SWITCHES):
        link(name, "Ethernet0/0", "MGMT-SW", f"port{port}")
    link("AUTOMATION", "ens3", "MGMT-SW", "port5")
    link("AUTOMATION", "ens2", "INTERNET", "port")

    lab = {
        "lab": {
            "title": "Enterprise Network Lifecycle Refresh",
            "description": "Staging five replacement switches (IOL-L2) with Ansible provisioning and Netmiko verification.",
            "notes": ("Out-of-band management: every switch Ethernet0/0 (VRF MGMT) + AUTOMATION ens3 on MGMT-SW, "
                      "192.168.99.0/24. Data plane: LACP Po1 between DSWs, dual uplinks from each ASW. "
                      f"Switch login {USERNAME}/{PASSWORD}; Ubuntu and Alpine login cisco/cisco. "
                      "IOL-L2 nodes are lightweight containers; the whole lab fits in about 6 GB of RAM."),
            "version": "0.2.2",
        },
        "nodes": nodes,
        "links": links,
        "annotations": [],
    }
    out = HERE / "lifecycle_refresh_lab.yaml"

    class Literal(str):
        pass

    yaml.add_representer(Literal, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|"))
    for n in nodes:
        if "\n" in n["configuration"]:
            n["configuration"] = Literal(n["configuration"])
    out.write_text(yaml.dump(lab, sort_keys=False, width=120))
    print(f"wrote {out.relative_to(HERE.parent)} ({len(nodes)} nodes, {len(links)} links) and cml/bootstrap/*.cfg")


if __name__ == "__main__":
    main()
