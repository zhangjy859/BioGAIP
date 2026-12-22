"""Stage runtime files for a container or Electron launcher."""
import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GUI = ROOT / "biolancher/script"
TARGETS = {
    "docker": (ROOT / "bioGen/docker/bio_ag", "docker"),
    "gui": (GUI / "windows_gui/bioag", "docker"),
    "gui2": (GUI / "windows_gui_v2/bioag", "gui2"),
}


def stage(base, variant=None):
    dest = base / "bioGen"
    if dest.exists():
        if dest.is_symlink() or not (dest / ".generated").is_file():
            raise RuntimeError(f"Refusing to overwrite unmanaged directory {dest}")
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    (dest / ".generated").touch()
    for folder in ("", "config", "pubmed", "ulits", "web", "web_v2"):
        for path in (ROOT / "bioGen" / folder).iterdir():
            if folder == "config" and path.name in {"config.yaml", "system_config.yaml"}:
                continue
            if path.suffix in {".py", ".sh", ".yaml", ".ico"} and path.is_file():
                (dest / folder).mkdir(exist_ok=True)
                shutil.copy2(path, dest / folder / path.name)
    if variant is None:
        return
    overrides = ROOT / "compat" / variant
    for path in overrides.rglob("*.py"):
        shutil.copy2(path, dest / path.relative_to(overrides))


def prepare(target):
    base, variant = TARGETS[target]
    stage(base, variant)
    dest = base / "bioGen"
    if target == "gui":
        shutil.copytree(dest / "ulits", dest / "web/bioag/bioGen/ulits")
    if target == "gui2":
        package = base.parent / "src/pip_package"
        stage(package)
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            for directory in (base, package):
                shutil.copy2(ROOT / name, directory / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=TARGETS)
    prepare(parser.parse_args().target)
