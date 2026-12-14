#!/usr/bin/env python3
"""Install or inspect one gated periodic WhatsApp worker as the bench owner."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

from whatsapp_worker_health import inspect_heartbeat, run_worker


def job_line(bench,site,bench_bin,python_bin=None):
    python_bin=python_bin or sys.executable
    script=bench/"apps"/"abenext_merchant"/"scripts"/"install_whatsapp_worker.py"
    for value in (str(bench),site,str(bench_bin),str(python_bin),str(script)):
        if not value or any(c in value for c in "\r\n%"):
            raise ValueError("Unsupported cron value")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",site) or ".." in site:
        raise ValueError("Invalid site")
    marker="# abenext-merchant-wa:"+site
    args=[str(python_bin),str(script),"--bench",str(bench),"--site",site,
          "--run","--bench-bin",str(bench_bin)]
    command="umask 077 && "+" ".join(shlex.quote(x) for x in args)+" >/dev/null 2>&1"
    return "* * * * * "+command+" "+marker,marker


def replace_job(existing,line,marker,remove=False):
    lines=[row for row in existing.splitlines() if not row.rstrip().endswith(" "+marker)]
    if not remove:
        lines.append(line)
    return "\n".join(lines)+("\n" if lines else "")


def cron_state(existing,line,marker):
    matches=[row for row in existing.splitlines() if row.rstrip().endswith(" "+marker)]
    return {"installed":bool(matches),"current":matches==[line],"entries":len(matches)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--bench",required=True)
    parser.add_argument("--site",required=True)
    parser.add_argument("--bench-bin",help=argparse.SUPPRESS)
    mode=parser.add_mutually_exclusive_group()
    for flag in ("install","remove","status","run"):
        mode.add_argument("--"+flag,action="store_true")
    args=parser.parse_args()
    root=Path(args.bench).resolve()
    if os.geteuid()==0 or not root.is_dir() or root.stat().st_uid!=os.geteuid():
        sys.exit("Run as the existing bench owner, not root.")
    bench_bin=args.bench_bin or shutil.which("bench")
    if not bench_bin or not Path(bench_bin).is_absolute() or not os.access(bench_bin,os.X_OK):
        sys.exit("An executable absolute bench path is required.")
    line,marker=job_line(root,args.site,bench_bin)
    site_dir=root/"sites"/args.site
    if not (site_dir/"site_config.json").is_file():
        sys.exit("Site not found in this bench.")
    if args.run:
        sys.exit(run_worker(root,args.site,Path(bench_bin)))
    cron=shutil.which("crontab")
    if not cron:
        sys.exit("crontab must be installed.")
    current=subprocess.run([cron,"-l"],text=True,capture_output=True)
    if current.returncode!=0 and "no crontab for" not in current.stderr.lower():
        sys.exit("Cannot read existing crontab; no change made.")
    before=current.stdout if current.returncode==0 else ""
    if args.status:
        print(json.dumps({"cron":cron_state(before,line,marker),
              "heartbeat":inspect_heartbeat(site_dir/"private"),
              "note":"Heartbeat measures command completion, not provider delivery or business success."}))
        return
    if not args.install and not args.remove:
        print("Dry run: "+line)
        print("No changes made. Use --install to add the job.")
        return
    after=replace_job(before,line,marker,args.remove)
    if before!=after:
        subprocess.run([cron,"-"],input=after,text=True,check=True)
    print("Worker job removed." if args.remove else "Worker job installed; site feature flags unchanged.")


if __name__=="__main__":
    main()
