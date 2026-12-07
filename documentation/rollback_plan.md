# Rollback Plan

## Decision criteria

Roll back if **any** of these remain true 30 minutes after cut-over, or at the end of the maintenance window, whichever comes first:

- Users on any VLAN can't reach their gateway
- Po1 doesn't come up, or DSW-01 isn't the STP root / HSRP active
- `make interfaces` reports NOT READY with a finding that can't be fixed by rerunning Ansible
- The change owner or network leadership calls a rollback

The change owner makes the decision and records it in the change ticket.

## Level 1: Fix forward with automation (preferred, minutes)

Use this when the problem is config drift on the new switches.

```bash
cd ansible
ansible-playbook playbooks/provision.yml --limit <HOST>      # re-apply the standard
cd .. && python3 netmiko/get_interfaces.py --device <HOST>   # confirm READY
```

## Level 2: Restore the staged configuration (switch-level, ~10 minutes)

Use this when a switch's config is damaged beyond a re-provision. The final backups taken before shipment are in `backups/final/`.

1. Copy `backups/final/<HOST>_final_<timestamp>.cfg` to a TFTP/SCP server reachable from the switch, or use a USB stick.
2. On the switch:
   ```
   copy scp://user@<server>/<HOST>_final.cfg flash:rollback.cfg
   configure replace flash:rollback.cfg force
   write memory
   ```
   `configure replace` swaps the whole running-config in place without a reload.
3. Run `make interfaces`.

## Level 3: Back out to the old switches (site-level, ~30-60 minutes)

Use this when the new hardware itself is the problem, or Levels 1-2 fail inside the window.

1. Announce the rollback on the bridge/ticket.
2. Disconnect user cabling from ASW-01/02/03.
3. Disconnect uplinks, then the DSW interconnect.
4. Re-rack and re-cable the old switches using the photos taken before removal (installation guide, section 1).
5. Power on the old distribution, then the old access switches.
6. Verify gateways and user connectivity on each VLAN.
7. Ship the new switches back to staging with a note of the failure for root cause analysis.

## Rollback evidence to keep

| Item | Location |
|---|---|
| Pre-change backups of the new switches | `backups/final/` |
| Day-0 backups | `backups/initial/` |
| Photos of old cabling | `screenshots/site/` |
| Audit output at time of rollback | `reports/` |
| Decision and timeline | change ticket |

## Practise it in the lab

Before shipping, rehearse Level 2 on one switch in CML: make a bad change, restore it with `configure replace`, and confirm the Netmiko check returns to READY. Record the time it takes here: ______ minutes.
