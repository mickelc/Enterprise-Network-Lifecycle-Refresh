#!/usr/bin/env bash
# One-time setup of the Ubuntu automation server (AUTOMATION node in CML).
# Run from the repo root:  bash scripts/setup_automation_server.sh
set -euo pipefail

echo "==> System packages"
sudo apt-get update -y
sudo apt-get install -y git python3-venv python3-pip sshpass tree make

echo "==> Python virtual environment for Ansible + Netmiko (~/.venvs/netauto)"
python3 -m venv ~/.venvs/netauto
# shellcheck disable=SC1090
source ~/.venvs/netauto/bin/activate
pip install --upgrade pip
pip install "ansible-core>=2.16" ansible-pylibssh paramiko yamllint ansible-lint jinja2 pyyaml -r netmiko/requirements.txt

echo "==> Ansible collections"
ansible-galaxy collection install -r ansible/requirements.yml

grep -q 'venvs/netauto' ~/.bashrc || echo 'source ~/.venvs/netauto/bin/activate' >> ~/.bashrc

echo "==> Reachability to the switches (OOB management)"
for ip in 192.168.99.11 192.168.99.12 192.168.99.21 192.168.99.22 192.168.99.23; do
  if ping -c1 -W1 "$ip" >/dev/null 2>&1; then echo "  $ip reachable"; else echo "  $ip NOT reachable yet"; fi
done

echo
echo "Done. Open a new shell (or: source ~/.venvs/netauto/bin/activate), then: make help"
