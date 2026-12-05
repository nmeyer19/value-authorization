#!/usr/bin/env bash
# Drop NEW inbound TCP connections from the public and VPC interfaces, except SSH (22).
# Reason: the MCP gateway listens on 0.0.0.0 on a random port during each run.
# Not persistent: a reboot removes these rules. Remove by hand with: firewall.sh off
# Usage: firewall.sh on | off | status     (status only lists the rules)
set -euo pipefail
op="${1:-on}"
case "$op" in
  on|off) ;;
  status) sudo iptables -S INPUT; sudo ip6tables -S INPUT; exit 0 ;;
  *) echo "usage: firewall.sh on | off | status" >&2; exit 2 ;;
esac
for ifc in eth0 eth1; do
  rule=(INPUT -i "$ifc" -p tcp ! --dport 22 -m conntrack --ctstate NEW -j DROP)
  for ipt in iptables ip6tables; do
    if [[ "$op" == "on" ]]; then
      sudo "$ipt" -C "${rule[@]}" 2>/dev/null || sudo "$ipt" -A "${rule[@]}"
    else
      sudo "$ipt" -D "${rule[@]}" 2>/dev/null || true
    fi
  done
done
sudo iptables -S INPUT
