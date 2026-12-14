import unittest
import sys
from pathlib import Path
from importlib.util import spec_from_file_location,module_from_spec
from abenext_merchant.support.voice import normalize_recording
from abenext_merchant.support.calling import interpret

spec=spec_from_file_location("worker_installer",Path(__file__).resolve().parents[1]/"scripts"/"install_whatsapp_worker.py")
installer=module_from_spec(spec)
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
try:
    spec.loader.exec_module(installer)
finally:
    sys.path.pop(0)


class VoiceDeploymentTest(unittest.TestCase):
    def test_permission_never_starts_call(self):
        data={"permission":{"status":"temporary","expiration_time":101},
              "actions":[{"action_name":"start_call","can_perform_action":True}]}
        self.assertTrue(interpret(data,now=100)["provider_allows_call"])
        self.assertFalse(interpret(data,now=101)["provider_allows_call"])
        self.assertFalse(interpret(data,now=100)["call_ready"])

    def test_invalid_recording_never_scanned(self):
        with self.assertRaises(ValueError):
            normalize_recording(b"invalid","audio/webm",lambda _:self.fail("unexpected scan"))

    def test_worker_idempotent_and_preserves_other_jobs(self):
        line,marker=installer.job_line(Path("/home/frappe/frappe-bench"),"example.invalid","/usr/bin/bench")
        original="MAILTO=admin\n0 1 * * * other-job\n"
        added=installer.replace_job(original,line,marker)
        self.assertEqual(installer.replace_job(added,line,marker),added)
        self.assertEqual(installer.replace_job(added,line,marker,True),original)

    def test_cron_injection_rejected(self):
        with self.assertRaises(ValueError):
            installer.job_line(Path("/tmp/bench"),"invalid%site","/usr/bin/bench")
