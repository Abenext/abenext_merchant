import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location("worker_health_test",
    Path(__file__).resolve().parents[1]/"scripts"/"whatsapp_worker_health.py")
health=importlib.util.module_from_spec(spec)
spec.loader.exec_module(health)


class WorkerHealthTest(unittest.TestCase):
    def test_heartbeat_lifecycle(self):
        with tempfile.TemporaryDirectory() as root:
            private=Path(root)
            self.assertEqual(health.inspect_heartbeat(private,100)["state"],"not_observed")
            folder=health.private_folder(private,True)
            health.write_heartbeat(folder,{"state":"running","started":90})
            self.assertEqual(health.inspect_heartbeat(private,100)["state"],"running")
            self.assertEqual(health.inspect_heartbeat(private,300)["state"],"stale_running")
            health.write_heartbeat(folder,{"state":"ok","started":90,"finished":95,"exit_code":0})
            self.assertEqual(health.inspect_heartbeat(private,100)["state"],"ok")
            self.assertEqual(health.inspect_heartbeat(private,300)["state"],"stale")
            self.assertEqual((folder/"worker-health.json").stat().st_mode & 0o077,0)

    def test_worker_return_code_only(self):
        with tempfile.TemporaryDirectory() as root:
            bench=Path(root)
            private=bench/"sites"/"test.invalid"/"private"
            private.mkdir(parents=True)
            with patch.object(health.subprocess,"run",return_value=SimpleNamespace(returncode=2)) as run:
                self.assertEqual(health.run_worker(bench,"test.invalid",Path("/usr/bin/bench")),2)
            self.assertEqual(health.inspect_heartbeat(private)["state"],"error")
            self.assertEqual(run.call_args.args[0][-1],"abenext_merchant.support.worker.tick")

    def test_unsafe_heartbeat_symlink(self):
        with tempfile.TemporaryDirectory() as root:
            private=Path(root)
            folder=health.private_folder(private,True)
            target=private/"other"
            target.write_text("{}")
            os.symlink(target,folder/"worker-health.json")
            self.assertEqual(health.inspect_heartbeat(private)["state"],"unavailable")
