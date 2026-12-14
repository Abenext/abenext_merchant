"""Local cron invocation heartbeat. Never stores payloads or provider credentials."""
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import time


def private_folder(private,create=False):
    private=Path(private)
    if not private.is_dir() or private.is_symlink():
        raise ValueError("Unsafe private site directory")
    folder=private/"merchant-whatsapp"
    if create:
        folder.mkdir(mode=0o700,exist_ok=True)
    info=folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o077:
        raise ValueError("Unsafe worker directory")
    return folder


def write_heartbeat(folder,data):
    fd,name=tempfile.mkstemp(prefix=".worker-",dir=folder)
    try:
        with os.fdopen(fd,"w") as stream:
            json.dump(data,stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name,folder/"worker-health.json")
    finally:
        if os.path.exists(name):
            os.unlink(name)


def inspect_heartbeat(private,now=None):
    now=int(time.time()) if now is None else now
    try:
        folder=private_folder(private)
        fd=os.open(folder/"worker-health.json",os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"r") as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o077 or info.st_size>4096:
                raise ValueError("Unsafe heartbeat file")
            data=json.load(stream)
        started=data["started"]
        finished=data.get("finished")
        state=data["state"]
        if type(started) is not int or started<0 or started>now or state not in ("running","ok","error"):
            raise ValueError("Invalid heartbeat")
        if state=="running":
            return {"state":"running" if now-started<=180 else "stale_running","age_seconds":now-started}
        if type(finished) is not int or not started<=finished<=now:
            raise ValueError("Invalid completion")
        code=data["exit_code"]
        if type(code) is not int or (state=="ok")!=(code==0):
            raise ValueError("Invalid exit status")
        return {"state":state if now-finished<=180 else "stale",
                "last_result":state,"age_seconds":now-finished,"exit_code":code}
    except FileNotFoundError:
        return {"state":"not_observed"}
    except (ValueError,TypeError,KeyError,OSError):
        return {"state":"unavailable"}


def run_worker(bench,site,bench_bin):
    """Cron only: serialize whole invocations, leave existing feature gates intact."""
    folder=private_folder(bench/"sites"/site/"private",create=True)
    fd=os.open(folder/"worker-cron.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Unsafe worker lock")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        started=int(time.time())
        write_heartbeat(folder,{"state":"running","started":started})
        env=os.environ.copy()
        env["PATH"]=os.pathsep.join(dict.fromkeys([str(bench_bin.parent),
            str(bench/"env"/"bin"),"/usr/local/bin","/usr/bin","/bin"]))
        code=1
        try:
            completed=subprocess.run([str(bench_bin),"--site",site,"execute",
                "abenext_merchant.support.worker.tick"],cwd=bench,env=env,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False,
                pass_fds=(fd,))
            code=completed.returncode
        finally:
            write_heartbeat(folder,{"state":"ok" if code==0 else "error",
                "started":started,"finished":int(time.time()),"exit_code":code})
        return code
    finally:
        os.close(fd)
