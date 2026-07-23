#!/usr/bin/env python3
"""Opt-in health-only load probe; dry-run by default and activation-safe."""
from __future__ import annotations
import argparse, resource, sys, time, urllib.error, urllib.parse, urllib.request
ALLOWED_ROUTE = "/v1/health"
BLOCKED_HOST = "glasses.example.com"
def parse_args(argv: list[str]) -> argparse.Namespace:
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("--execute",action="store_true"); p.add_argument("--base-url"); p.add_argument("--allowlist-file"); p.add_argument("--allow-public",action="store_true"); p.add_argument("--requests",type=int,default=1); p.add_argument("--route",default=ALLOWED_ROUTE,choices=[ALLOWED_ROUTE]); a=p.parse_args(argv)
 if not 1<=a.requests<=20:p.error("--requests must be between 1 and 20")
 if a.execute and not a.base_url:p.error("--execute requires --base-url")
 if a.execute:
  u=urllib.parse.urlparse(a.base_url)
  if u.scheme not in {"http","https"} or not u.netloc:p.error("--base-url must be absolute http(s)")
  host=(u.hostname or "").lower()
  if host==BLOCKED_HOST and not a.allow_public:p.error("known production host is blocked; explicit --allow-public required")
  if not a.allow_public:
   if not a.allowlist_file:p.error("--execute requires a locally configured approved --allowlist-file or --allow-public")
   try: allowed={x.strip().rstrip("/") for x in open(a.allowlist_file,encoding="utf-8") if x.strip() and not x.startswith("#")}
   except OSError as e:p.error(f"cannot read allowlist: {e}")
   if a.base_url.rstrip("/") not in allowed:p.error("base URL is not in the approved allowlist")
 return a
def main(argv=None):
 a=parse_args(argv or sys.argv[1:])
 if not a.execute: print("dry-run: no network requests sent"); return 0
 url=a.base_url.rstrip("/")+a.route; statuses=[]; start=time.monotonic()
 for _ in range(a.requests):
  try:
   with urllib.request.urlopen(urllib.request.Request(url),timeout=5) as r: r.read(1024); statuses.append(r.status)
  except urllib.error.HTTPError as e: statuses.append(e.code)
  except urllib.error.URLError: statuses.append(0)
 print(f"requests={a.requests} statuses={statuses} elapsed_ms={round((time.monotonic()-start)*1000,1)} maxrss_kib={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}")
 return 0 if all(x==200 for x in statuses) else 1
if __name__ == "__main__": raise SystemExit(main())
