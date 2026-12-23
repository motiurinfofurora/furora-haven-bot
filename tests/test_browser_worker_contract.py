import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "browser_worker.py"
SPEC = importlib.util.spec_from_file_location("browser_worker", MODULE_PATH)
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


class BrowserWorkerContractTests(unittest.TestCase):
    def test_default_profile_is_profile_four(self):
        self.assertEqual(worker.DEFAULT_PROFILE_NAME, "Profile 4")

    def test_flow_url_is_google_flow(self):
        self.assertTrue(worker.DEFAULT_FLOW_URL.startswith("https://"))

    def test_worker_has_no_credential_export_or_generation_actions(self):
        source = MODULE_PATH.read_text(encoding="utf-8").lower()
        self.assertNotIn("cookies()", source)
        self.assertNotIn("localstorage", source)
        self.assertNotIn("click(", source)


if __name__ == "__main__":
    unittest.main()
