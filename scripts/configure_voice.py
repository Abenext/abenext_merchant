#!/usr/bin/env python3
"""Configure voice credentials privately; does not activate live calls."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from abenext_merchant.support.twilio_provider import config_dir, load_config, verify

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", required=True)
    parser.add_argument("--site", required=True)
    args = parser.parse_args()
    root = Path(args.bench).resolve()
    if os.geteuid() == 0 or root.stat().st_uid != os.geteuid() or not sys.stdin.isatty():
        sys.exit("Run interactively as bench owner.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", args.site) or ".." in args.site:
        sys.exit("Invalid site")
    site = root / "sites" / args.site
    if not (site / "site_config.json").is_file():
        sys.exit("Site not found")
    private = site / "private"
    provider = load_config(private)
    if not verify(provider).get("voice_capable"):
        sys.exit("Verify the Twilio provider and voice number first.")
    folder = config_dir(private)
    target = folder / "voice.json"
    if target.exists():
        sys.exit("Existing voice configuration preserved; use an administrator-managed update.")
    key = input("Standard API Key SID: ").strip()
    secret = getpass.getpass("API Key Secret: ").strip()
    app = input("TwiML App SID: ").strip()
    if not re.fullmatch(r"SK[0-9a-fA-F]{32}", key) or not re.fullmatch(r"AP[0-9a-fA-F]{32}", app) or not secret:
        sys.exit("Invalid credentials")
    user = input("Initial agent user ID: ").strip()
    if not user or user == "Guest":
        sys.exit("Invalid agent")
    cfg = {"enabled":False,"api_key_sid":key,"api_key_secret":secret,
           "application_sid":app,"public_base_url":"https://"+args.site,
           "agents":{user:{"enabled":True,"incoming":True,"outgoing":True,"numbers":[provider["business_number"]]}},
           "test_destinations":[],"music":{"hold":True,"transfer":True,"queue":True,"type":"corporate","volume":60}}
    fd, tmp = tempfile.mkstemp(prefix=".voice-",dir=folder)
    try:
        with os.fdopen(fd,"w") as stream:
            json.dump(cfg,stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(tmp,target)
    finally:
        os.unlink(tmp)
    print("Private configuration saved. Voice remains disabled pending integration.")
if __name__ == "__main__":
    main()
