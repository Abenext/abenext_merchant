#!/usr/bin/env python3
"""Configure one operator and one consented test number, without enabling live flags."""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abenext_merchant.support.twilio_provider import load_config,config_dir,verify
from abenext_merchant.support.twilio_pilot import configured,callback,NUMBER


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--bench",required=True)
    parser.add_argument("--site",required=True)
    args=parser.parse_args()
    root=Path(args.bench).resolve()
    if os.geteuid()==0 or not root.is_dir() or root.stat().st_uid!=os.geteuid() or not sys.stdin.isatty():
        sys.exit("Run interactively as the existing bench owner.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",args.site) or ".." in args.site:
        sys.exit("Invalid site")
    site=root/"sites"/args.site
    if not (site/"site_config.json").is_file():
        sys.exit("Site not found")
    private=site/"private"
    c=load_config(private)
    verified=verify(c)
    if not verified.get("number_verified"):
        sys.exit("First verify the acquired Twilio business number using configure_twilio.py.")
    print("Configure one consented test recipient and one authorized CRM operator. No activation.")
    c["public_origin"]="https://"+args.site
    c["test_user"]=input("CRM User ID: ").strip()
    c["test_recipient"]=input("Registered test customer number (+country code): ").strip()
    c["api_key_sid"]=input("Twilio standard API Key SID (SK..., optional for voice): ").strip()
    c["api_key_secret"]=getpass.getpass("API Key Secret (optional for voice): ").strip()
    c["twiml_app_sid"]=input("TwiML App SID (AP..., optional for voice): ").strip()
    c["whatsapp_sender"]=input("Approved WhatsApp sender (+number, optional): ").strip()
    if not configured(c,"sms") or (any(c[k] for k in ("api_key_sid","api_key_secret","twiml_app_sid")) and not configured(c,"voice")):
        sys.exit("Invalid pilot configuration; nothing saved.")
    if c["whatsapp_sender"] and not configured(c,"whatsapp"):
        sys.exit("WhatsApp sender must match the verified business number.")
    if c["api_key_sid"] and not verified.get("voice_capable"):
        sys.exit("Business number is not voice capable.")
    folder=config_dir(private,True)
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
    print("Pilot configuration saved. No live flags changed.")
    for method in ("voice","call_done","message","message_status"):
        print(method+": "+callback(c,method))


if __name__=="__main__":
    main()
