#!/usr/bin/env python3
"""Configure only read-only provider checks, locally as the bench owner."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abenext_merchant.support.twilio_provider import config_dir,valid_config,verify,load_config


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bench",required=True)
    p.add_argument("--site",required=True)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    root=Path(args.bench).resolve()
    if os.geteuid()==0 or not root.is_dir() or root.stat().st_uid!=os.geteuid():
        sys.exit("Run as the existing bench owner, not root.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",args.site) or ".." in args.site:
        sys.exit("Invalid site.")
    site=root/"sites"/args.site
    if not (site/"site_config.json").is_file():
        sys.exit("Site not found.")
    private=site/"private"
    if args.check:
        print(json.dumps(verify(load_config(private))))
        return
    if not sys.stdin.isatty():
        sys.exit("An interactive terminal is required.")
    print("Read-only Twilio account verification. No calls, messages or porting requests.")
    print("Use the Account SID and Auth Token for the same Twilio account/subaccount.")
    c={"account_sid":getpass.getpass("Account SID: ").strip(),
       "auth_token":getpass.getpass("Auth Token: ").strip(),
       "phone_number_sid":input("Phone Number SID (PN..., optional until acquired/ported): ").strip(),
       "business_number":input("Business phone (+country code, optional until acquired/ported): ").strip()}
    if not valid_config(c) or bool(c["phone_number_sid"])!=bool(c["business_number"]):
        sys.exit("Invalid credentials or incomplete phone details; nothing saved.")
    result=verify(c)
    print(json.dumps(result))
    if not result["account_active"] or (result["number_configured"] and not result["number_verified"]):
        sys.exit("Verification failed; nothing saved.")
    folder=config_dir(private,create=True)
    if (folder/"config.json").exists() and input("Replace existing Twilio configuration? [y/N] ").lower()!="y":
        sys.exit("No changes made.")
    fd,tmp=tempfile.mkstemp(prefix=".twilio-",dir=folder)
    try:
        with os.fdopen(fd,"w") as f:
            json.dump(c,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,folder/"config.json")
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print("Verified Twilio configuration saved privately. All live features remain disabled.")


if __name__=="__main__":
    main()
