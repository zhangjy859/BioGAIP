"""Install BioGAIP and its runtime dependencies into the bundled portable Python.

This script runs on the *host* Python and drives the portable Python runtime
that ships inside the Electron launcher (``windows_gui_v2/python``). Installing
at build time means the first launch no longer has to run a one-time
``pip install`` for Easy Mode.

Two flavours are supported:

* ``full`` (default): install the complete ``requirements.txt`` and the BioGAIP
  package (``src/pip_package``). The packaged app is fully self-contained.
* ``mini``: install only the five launcher dependencies needed to boot Streamlit
  and show the mode selector. BioGAIP and its heavier dependencies are left for
  the optional first-run install (smaller download, online setup on first use).

Usage::

    python install_runtime.py                     # full
    python install_runtime.py --flavor mini       # minimal launcher deps
    python install_runtime.py --fallback-mini     # full, fall back to mini on failure

The pip index is taken from ``requirements.txt`` unless ``PIP_INDEX_URL`` or
``--index-url`` is provided (the command line wins over the file). CI sets
``PIP_INDEX_URL=https://pypi.org/simple`` so GitHub-hosted runners use PyPI
directly instead of the mirror pinned in ``requirements.txt``.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent

# Python runtimes bundled by python-build-standalone across the three OSes.
_PYTHON_CANDIDATES = (
    SCRIPT_DIR / "python" / "python.exe",       # Windows (msvc install_only)
    SCRIPT_DIR / "python" / "python",           # Linux (install_only)
    SCRIPT_DIR / "python" / "bin" / "python3",  # macOS
    SCRIPT_DIR / "python" / "bin" / "python",   # macOS fallback
)

# Minimal set that lets the launcher boot Streamlit and show the mode selector.
MINI_REQUIREMENTS = [
    "streamlit==1.59.0",
    "pyyaml",
    "psutil==7.0.0",
    "requests",
    "streamlit-cookies-manager==0.2.0",
]

# Modules that must import for each flavour.
_FULL_IMPORTS = "bioGen.cli, streamlit, psutil, playwright, autogen_core"
_MINI_IMPORTS = "streamlit, psutil, streamlit_cookies_manager"


def find_portable_python() -> Path:
    for candidate in _PYTHON_CANDIDATES:
        if candidate.is_file():
            return candidate
    raise RuntimeError(
        "Portable Python not found under %s. Download python-build-standalone "
        "and extract it into windows_gui_v2/ first." % (SCRIPT_DIR / "python")
    )


def run(cmd):
    print("+ ", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd]).returncode


def check_imports(python, modules):
    """Import modules with ``-I`` so an unrelated ``bioGen`` directory in the
    current working directory cannot shadow the one in site-packages."""
    return run([python, "-I", "-c", "import %s" % modules]) == 0


def is_ready(python, flavor):
    modules = _FULL_IMPORTS if flavor == "full" else _MINI_IMPORTS
    return check_imports(python, modules)


def install_mini(python, pip, index):
    code = run(pip + index + MINI_REQUIREMENTS)
    if code != 0:
        return code
    run([python, "-m", "pip", "check"])
    return 0 if check_imports(python, _MINI_IMPORTS) else 1


def install_full(python, pip, index, requirements, package, fallback_mini):
    if Path(requirements).is_file():
        code = run(pip + index + ["-r", requirements])
        if code != 0:
            print("Runtime dependency install failed (%d)." % code, file=sys.stderr)
            if fallback_mini:
                print("Falling back to the minimal launcher dependencies.")
                return install_mini(python, pip, index)
            return code

    if Path(package).is_dir():
        code = run(pip + index + [package])
        if code != 0:
            print("BioGAIP package install failed (%d)." % code, file=sys.stderr)
            if fallback_mini:
                print("Falling back to the minimal launcher dependencies.")
                return install_mini(python, pip, index)
            return code

    run([python, "-m", "pip", "check"])
    return 0 if check_imports(python, _FULL_IMPORTS) else 1


def _remove_path(path: Path) -> int:
    """Remove a file or directory and return approximate bytes freed."""
    freed = 0
    if not path.exists() and not path.is_symlink():
        return 0
    if path.is_dir() and not path.is_symlink():
        for entry in path.rglob("*"):
            try:
                if entry.is_file() or entry.is_symlink():
                    freed += entry.stat().st_size
            except OSError:
                pass
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            freed = path.stat().st_size
        except OSError:
            pass
        try:
            path.unlink()
        except OSError:
            pass
    return freed


def trim_runtime(python_exe: Path) -> int:
    """Remove non-runtime files from the bundled portable Python to shrink releases.

    Safe to run for both ``full`` and ``mini`` flavours: keeps ``pip``,
    ``testing/`` subpackages, and all runtime code/data intact while stripping
    source maps, bytecode caches, typing stubs, bundled test suites, C headers,
    and Jupyter assets. Keeps ``tcl/`` so the ``session_explorer`` CLI entrypoint
    (tkinter) continues to work from the bundled Python.
    """
    py_root = python_exe.parent.parent if python_exe.parent.name == "bin" else python_exe.parent
    freed = 0

    for rel in ("share/jupyter", "include", "libs"):
        freed += _remove_path(py_root / rel)

    site_packages_dirs = list(py_root.glob("Lib/site-packages")) + list(
        py_root.glob("lib/python*/site-packages")
    )
    for sp in site_packages_dirs:
        if not sp.is_dir():
            continue
        for root, dirs, files in os.walk(sp, topdown=True):
            root_path = Path(root)
            keep_dirs = []
            for d in dirs:
                if d in ("__pycache__", "test", "tests"):
                    freed += _remove_path(root_path / d)
                else:
                    keep_dirs.append(d)
            dirs[:] = keep_dirs
            for f in files:
                if f.endswith((".pyc", ".pyo", ".pyi", ".map")):
                    freed += _remove_path(root_path / f)

    print("Trimmed portable runtime: freed %.2f MB." % (freed / (1024 * 1024)), flush=True)
    return freed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--flavor",
        choices=("full", "mini"),
        default=os.environ.get("BIOGAIP_FLAVOR", "full"),
        help="full: requirements + BioGAIP; mini: minimal launcher deps only",
    )
    parser.add_argument(
        "--index-url",
        default=os.environ.get("PIP_INDEX_URL"),
        help="pip index URL; overrides the mirror in requirements.txt",
    )
    parser.add_argument(
        "--requirements",
        default=str(SCRIPT_DIR / "requirements.txt"),
        help="path to the runtime requirements file (full flavour)",
    )
    parser.add_argument(
        "--package",
        default=str(SCRIPT_DIR / "src" / "pip_package"),
        help="path to the BioGAIP pip package directory (full flavour)",
    )
    parser.add_argument(
        "--fallback-mini",
        action="store_true",
        help="on full install failure, fall back to the minimal launcher deps",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="reinstall even when everything is already importable",
    )
    parser.add_argument(
        "--no-trim",
        action="store_true",
        help="skip stripping non-runtime files from the bundled Python",
    )
    args = parser.parse_args()

    python = find_portable_python()
    index = ["-i", args.index_url] if args.index_url else []
    pip = [python, "-m", "pip", "install", "--no-compile",
           "--disable-pip-version-check", "--progress-bar", "off"]

    if not args.force and is_ready(python, args.flavor):
        print("BioGAIP and runtime dependencies are already installed; skipping.")
        if not args.no_trim:
            trim_runtime(python)
        return 0

    if args.flavor == "mini":
        code = install_mini(python, pip, index)
    else:
        code = install_full(python, pip, index, args.requirements, args.package,
                            args.fallback_mini)

    if code != 0:
        print("Install (%s flavour) failed." % args.flavor, file=sys.stderr)
        return code

    if not args.no_trim:
        trim_runtime(python)

    print("Runtime dependencies (%s flavour) are installed." % args.flavor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
