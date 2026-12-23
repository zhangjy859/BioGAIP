"""Run from a checkout with python -m unittest."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import prepare


class PackagingTests(unittest.TestCase):
    def test_targets(self):
        for target, (_, variant) in prepare.TARGETS.items():
            with self.subTest(target=target), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp) / "bioag"
                with patch.dict(prepare.TARGETS, {target: (base, variant)}):
                    prepare.prepare(target)
                    dest = base / "bioGen"
                    (dest / "stale.py").touch()
                    prepare.prepare(target)
                self.assertFalse((dest / "stale.py").exists())
                self.assertEqual((dest / "biogen.py").read_bytes(),
                                 (prepare.ROOT / "bioGen/biogen.py").read_bytes())
                for path in (prepare.ROOT / "compat" / variant).rglob("*.py"):
                    rel = path.relative_to(prepare.ROOT / "compat" / variant)
                    self.assertEqual((dest / rel).read_bytes(), path.read_bytes())
                self.assertFalse(any(dest.rglob(".env")))
                if target == "gui":
                    self.assertTrue((dest / "web/bioag/bioGen/ulits/api_set.sh").exists())
                if target == "gui2":
                    package = base.parent / "src/pip_package"
                    for name in ("pyproject.toml", "README.md", "LICENSE"):
                        self.assertTrue((package / name).exists())
                    self.assertEqual((package / "bioGen/web_v2/app3.py").read_bytes(),
                                     (prepare.ROOT / "bioGen/web_v2/app3.py").read_bytes())

    def test_unmanaged_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bioGen").mkdir()
            with self.assertRaises(RuntimeError):
                prepare.stage(Path(tmp))


class ImageConfigTests(unittest.TestCase):
    def test_worker_tag_from_config(self):
        from bioGen.ulits import image_config
        from unittest.mock import Mock, call

        tag = "ghcr.io/example/bioworker:v1.9.3-amd64"
        run = Mock()
        with patch.object(image_config, "image_config", return_value={"BioWorker": {"tag": tag}}):
            image_config.pull_worker(run, "host", image_config.worker_config())
        self.assertEqual(run.call_args_list, [
            call("host", f"docker pull {tag}"),
            call("host", f"docker tag {tag} bioworker:latest"),
        ])

    def test_invalid_image_never_runs(self):
        from bioGen.ulits import image_config
        from unittest.mock import Mock

        run = Mock()
        for tag in ("", None, "--help", "bad name", "bad;echo", "bad\nname"):
            with self.assertRaises(ValueError):
                image_config.pull_worker(run, None, {"tag": tag})
        run.assert_not_called()
