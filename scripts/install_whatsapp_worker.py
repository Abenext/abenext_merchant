#!/usr/bin/env python3
"""Install/remove one disabled-by-config periodic job in the current user's crontab.
Dry-run by default. Run only as the owner of the existing Frappe bench.
"""
import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys


def job_line(bench,site,bench_bin):
    # Reject newline/percent (special cron syntax) and ambiguous paths.
    for value in (str(bench),site,str(bench_bin)):
        if not value or any(c in value for c in "\r\n%"):
            raise ValueError("Unsupported cron value")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",site) or ".." in site:
        raise ValueError("Invalid site")
    marker="# abenext-merchant-wa:"+site
    private=bench/"sites"/site/"private"
    command=("cd "+shlex.quote(str(bench))+" && umask 077 && "+
        shlex.quote(str(bench_bin))+" --site "+shlex.quote(site)+
        " execute abenext_merchant.support.worker.tick >/dev/null 2>&1")
    return "* * * * * "+command+" "+marker,marker


def replace_job(existing,line,marker,remove=False):
    lines=[row for row in existing.splitlines() if not row.rstrip().endswith(" "+marker)]
    if not remove:
        lines.append(line)
    return "\n".join(lines)+("\n" if lines else "")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--bench",required=True)
    parser.add_argument("--site",required=True)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--install",action="store_true")
    mode.add_argument("--remove",action="store_true")
    args=parser.parse_args()
    root=Path(args.bench).resolve()
    if os.geteuid()==0 or not root.is_dir() or root.stat().st_uid!=os.geteuid():
        sys.exit("Run as the existing bench owner, not root.")
    bench_bin=shutil.which("bench")
    cron=shutil.which("crontab")
    if not bench_bin or not cron:
        sys.exit("bench and crontab must be installed.")
    line,marker=job_line(root,args.site,bench_bin)
    if not (root/"sites"/args.site/"site_config.json").is_file():
        sys.exit("Site not found in this bench.")
    current=subprocess.run([cron,"-l"],text=True,capture_output=True)
    if current.returncode!=0 and "no crontab for" not in current.stderr.lower():
        sys.exit("Cannot read existing crontab; no change made.")
    before=current.stdout if current.returncode==0 else ""
    after=replace_job(before,line,marker,args.remove)
    if not args.install and not args.remove:
        print("Dry run: "+line)
        print("No changes made. Use --install to add the job.")
        return
    if before!=after:
        subprocess.run([cron,"-"],input=after,text=True,check=True)
    print("Worker job removed." if args.remove else "Worker job installed; site feature flags unchanged.")


if __name__=="__main__":
    main()
