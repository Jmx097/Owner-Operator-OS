#!/usr/bin/env bash
# Read-only deployment verifier. No service/configuration changes are made.
set -u
MODE="${1:---preflight}"
[ "$#" -eq 1 ] && [[ "$MODE" =~ ^--(preflight|local|local-contract|public)$ ]] || { echo 'Usage: verify_deployment.sh [--preflight|--local-contract|--local|--public]' >&2; exit 2; }
listener() { ss -ltn "sport = :$1" 2>/dev/null | awk 'NR>1 {found=1} END {exit !found}'; }
probe() { local url="$1" expected="$2" label="$3" status; status=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 10 "$url") || { echo "$label request failed" >&2; return 1; }; echo "$label HTTP $status"; [ "$status" = "$expected" ]; }
preflight() {
 local failed=0
 echo '== Read-only deployment preflight =='
 for unit in plinko-founder-cockpit openclaw-bridge openclaw-api-wrapper; do systemctl show "$unit" --no-pager -p LoadState -p ActiveState 2>/dev/null || true; done
 nginx -t >/dev/null 2>&1 || { echo 'nginx syntax: INVALID' >&2; failed=1; }
 for port in 8787 4320; do if listener "$port"; then echo "loopback prerequisite port $port: present"; else echo "loopback prerequisite port $port: absent (expected before approval)"; fi; done
 return "$failed"
}
case "$MODE" in
 --preflight) preflight ;;
 --local-contract) echo 'cockpit local contract: GET http://127.0.0.1:4320/healthz expects HTTP 200 (offline/read-only; no listener required)' ;;
 --local) listener 8787 || { echo 'bridge 8787 is absent' >&2; exit 1; }; listener 4320 || { echo 'cockpit 4320 is absent' >&2; exit 1; }; probe http://127.0.0.1:4320/healthz 200 'cockpit health'; probe http://127.0.0.1:8787/v1/health 200 'bridge health' ;;
 --public) : "${FOUNDER_COCKPIT_G2_PUBLIC_URL:?set public URL in environment}"; probe "${FOUNDER_COCKPIT_G2_PUBLIC_URL%/}/v1/health" 200 'public bridge health' ;;
esac
