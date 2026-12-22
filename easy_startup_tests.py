"""Run with the launcher Python interpreter after installing its core dependencies."""
import io
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from biolancher.script.windows_gui_v2 import app_easymode as launcher


class EasyStartupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]

    def spawn(self, *args):
        process = subprocess.Popen([sys.executable, *args], cwd=self.root)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        return process

    def test_download_url_is_only_a_log_entry(self):
        message = "https://cdn.playwright.dev/builds/cft/161.0.8219.4/win64/chrome-win64.zip\x1b[22m\n"
        log = self.root / "startup.log"
        launcher.stream_process_logs(io.StringIO(message), log)
        self.assertEqual(log.read_text(), message)
        process = self.spawn("-c", "import time; time.sleep(10)")
        self.assertIn("did not become ready", launcher.wait_for_startup(process, self.port, 1))

    def test_unhealthy_listener(self):
        process = self.spawn("-m", "http.server", str(self.port), "--bind", "127.0.0.1")
        self.assertIn("did not become ready", launcher.wait_for_startup(process, self.port, 2))

    def test_exit(self):
        process = self.spawn("-c", "raise SystemExit(7)")
        self.assertIn("code 7", launcher.wait_for_startup(process, self.port, 10))

    def test_streamlit_and_unrelated_process(self):
        from streamlit_cookies_manager import EncryptedCookieManager
        self.assertTrue(callable(EncryptedCookieManager))
        (self.root / "app.py").write_text("import streamlit as st\nst.write('Ready')\n")
        process = self.spawn("-m", "streamlit", "run", "app.py",
                             "--server.address=127.0.0.1", "--server.headless=true",
                             "--server.port", str(self.port))
        self.assertIsNone(launcher.wait_for_startup(process, self.port, 45))
        unrelated = self.spawn("-c", "import time; time.sleep(10)")
        self.assertFalse(launcher.streamlit_ready(unrelated.pid, self.port))
