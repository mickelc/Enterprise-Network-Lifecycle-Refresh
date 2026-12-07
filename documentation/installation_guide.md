# Physical Cabling and Installation Guide (Field Technicians)

The five switches arrive pre-configured and labeled. **Do not change any configuration on site.** If something doesn't match this guide, stop and call the network engineer on the change ticket.

## 1. Before you start

- [ ] Change ticket number and maintenance window confirmed
- [ ] Each switch has a hostname label on the front and rear: DSW-01, DSW-02, ASW-01, ASW-02, ASW-03
- [ ] Printed copy of this guide and the rollback plan
- [ ] Console cable, laptop with terminal emulator (9600 8N1)
- [ ] Cables pre-labeled with both ends (format `DSW-01 Et0/3 <-> ASW-01 Et0/1`)
- [ ] Old switches' cabling photographed before removal

## 2. Rack placement and power

| Device | Suggested rack position | Power |
|---|---|---|
| DSW-01 | Top of distribution rack | Feed A |
| DSW-02 | Below DSW-01 | Feed **B** (different feed from DSW-01) |
| ASW-01 / 02 / 03 | Access racks or IDF per floor | Either feed, UPS-backed |

## 3. Cabling table

Connect in this order: interconnect first, then uplinks, then users.

| # | From | Port | To | Port | Cable | Purpose |
|---|---|---|---|---|---|---|
| 1 | DSW-01 | Et0/1 | DSW-02 | Et0/1 | Cat6 / fiber | Port-channel1 member 1 |
| 2 | DSW-01 | Et0/2 | DSW-02 | Et0/2 | Cat6 / fiber | Port-channel1 member 2 (separate path if possible) |
| 3 | DSW-01 | Et0/3 | ASW-01 | Et0/1 | uplink | Corporate primary uplink |
| 4 | DSW-02 | Et0/3 | ASW-01 | Et0/2 | uplink | Corporate backup uplink |
| 5 | DSW-01 | Et1/0 | ASW-02 | Et0/1 | uplink | Finance primary uplink |
| 6 | DSW-02 | Et1/0 | ASW-02 | Et0/2 | uplink | Finance backup uplink |
| 7 | DSW-01 | Et1/1 | ASW-03 | Et0/1 | uplink | Guest primary uplink |
| 8 | DSW-02 | Et1/1 | ASW-03 | Et0/2 | uplink | Guest backup uplink |
| 9 | ASW-01 | Et0/3 | Corporate patch panel | - | Cat6 | VLAN 10 users |
| 10 | ASW-02 | Et0/3 | Finance patch panel | - | Cat6 | VLAN 20 users |
| 11 | ASW-03 | Et0/3 | Guest patch panel | - | Cat6 | VLAN 30 users |
| 12 | each switch | Et0/0 | OOB management switch | - | Cat6 | Management (if the site has OOB) |

**Unused ports are disabled on purpose** (VLAN 999, shut down). Plugging a device into one does nothing. This is a security standard, not a fault.

## 4. Power-on sequence

1. Power DSW-01, wait for SYST LED green (several minutes).
2. Power DSW-02.
3. Power ASW-01, ASW-02, ASW-03.
4. Connect user cabling last.

## 5. On-site verification (read-only commands)

On each switch console (`admin` login):

| Command | Where | Expected |
|---|---|---|
| `show etherchannel summary` | DSW-01/02 | Po1 `(SU)`, Et0/1 and Et0/2 `(P)` |
| `show interfaces trunk` | all | DSW: Po1, Et0/3, Et1/0-1/1 trunking. ASW: Et0/1-0/2 trunking |
| `show spanning-tree root` | any | Root bridge = DSW-01 for VLANs 10, 20, 30, 99 |
| `show standby brief` | DSW-01 | `Active` for groups 10, 20, 30, 99 |
| `show standby brief` | DSW-02 | `Standby` for groups 10, 20, 30, 99 |
| `show vlan brief` | all | VLANs 10, 20, 30, 99, 999 present |
| `show interfaces status` | ASW | Et0/3 `connected` once users are patched |

Then the network engineer runs `make interfaces` (Netmiko check) remotely. The installation is complete when the report says **READY FOR SHIPMENT** (here: ready for production) and a test user on each VLAN can reach their gateway.

## 6. If the site has no OOB management network

The staging lab manages switches through Et0/0 in MGMT VRF. If the site has no OOB switch, the network engineer (not the field tech) applies the in-band cutover before shipment: an SVI on VLAN 99 with the same `.11-.23` address on each switch, plus `ip default-gateway 192.168.99.1` on the access switches. Re-run the audit after the change.

## 7. Escalate immediately if

- Any Po1 member shows `(s)` suspended or `(I)` individual
- DSW-02 shows HSRP `Active` while DSW-01 is up
- Root bridge is not DSW-01
- Any trunk is missing or shows `notconnect`

Escalation follows `rollback_plan.md`.
