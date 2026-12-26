#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
# Toggle lab fault scenarios:  lab/scenario.sh list | on <name...> | off <name...>|all
# Finds the lab containers whether the lab runs standalone or overlaid on the main stack.
svc() { docker ps -aq --filter "label=com.docker.compose.service=$1" | head -n 1; }
c=$(svc lab-snmpsim)
[ -n "$c" ] || { echo "lab-snmpsim is not running" >&2; exit 1; }

# `unreachable` cannot be faked inside snmpsim: the device must vanish from the
# network, so its dedicated container is stopped (ICMP + SNMP both fail).
case "$1" in
  on|off)
    for a in "$@"; do
      if [ "$a" = unreachable ] || { [ "$1" = off ] && [ "$a" = all ]; }; then
        r=$(svc lab-acc-04)
        [ -n "$r" ] || { echo "lab-acc-04 container not found" >&2; exit 1; }
        if [ "$1" = on ]; then docker stop -t 1 "$r" >/dev/null; else docker start "$r" >/dev/null; fi
      fi
    done ;;
esac
exec docker exec "$c" python labgen.py "$@"
