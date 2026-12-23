# Development and release guide

Run commands from the repository root in a clean checkout. Use Python 3.11 for development. The Python package and current desktop launcher declare their versions in `pyproject.toml` and `biolancher/script/windows_gui_v2/package.json`. Keep the launcher lockfile in sync.

## Local development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest -v
New-Item -ItemType Directory -Force local-config
if (!(Test-Path local-config/system_config.yaml)) {
    Copy-Item biolancher/script/windows_gui_v2/assets/system_config.yaml local-config/system_config.yaml
}
```

Set the model, endpoint and key in `local-config/system_config.yaml`. Keep real credentials out of Git. Activate the virtual environment and set the absolute configuration path in each new shell.

```powershell
$env:SYSTEM_CONFIG_YAML_PATH = (Resolve-Path local-config/system_config.yaml).Path
biogaip streamlit
```

The web interface defaults to port 8501. The first launch may download Chromium. The `biogen` and `session_explorer` commands remain available. Model services and remote tools require separate configuration.

## Build and maintain the packages

- Build the wheel with `python -m pip wheel --no-deps . -w dist`. Install it with `python -m pip install path/to/package.whl`. Build from a clean checkout to avoid stale files in `build/`.
- Edit the application in `bioGen/`. Docker and the older desktop launcher share three overrides in `compat/docker/`. The current launcher uses one override in `compat/gui2/`. Review these files when changing the corresponding modules. Easy mode installs the standard Python package.
- Run `python prepare.py gui2` for the current launcher or `python prepare.py gui` for the older launcher. The script replaces generated application directories. Keep manual edits outside them. Review `prepare.py`, `pyproject.toml` and `test_release.py` when adding runtime assets.
- The session browser and documentation builds use `.github/workflows/sesssion_explorer_github_release.yaml` and `.github/workflows/deploy.yml`.

## Container images

On Linux or WSL, install Docker, curl, sha256sum, Python 3 and Bash. Run `bash make.sh` to download and verify the ONNX model if needed, build the two images and export `bioag_latest.tar.gz` and `bioworker_latest.tar.gz`. The build replaces the corresponding local latest tags and archives. See [configuration](bioGen/document/configure.md).

To reuse trusted local images with compatible dependencies and architecture, preserve the original tags first.

```bash
docker tag bioag:latest bioag:base-local
docker tag bioworker:latest bioworker:base-local
BIOAG_CONDA_SOURCE=bioag:base-local BIOWORKER_CONDA_SOURCE=bioworker:base-local bash make.sh
```

This copies only the Conda trees and the BioAG Conda configuration from the supplied images. Omit both variables when updating dependencies. Both paths need network access for base images and system packages.

BioWorker removes the Conda package cache and Python bytecode with matching source files before copying the environment into the runtime image. The build stops if an installed symbolic link points into the cache. Python may regenerate bytecode on first use. Reinstalling packages offline requires a separate package cache.

### Transfer an existing Docker image

Run the following commands in Linux or WSL with Docker and Zstandard installed. The first argument is an image tag or an existing Docker save archive ending in `.tar`. The second is the output path without the extension. The archive retains the source image tag. Loading it can replace that tag on the destination machine.

```bash
IMAGE_COMPRESSION=zstd bash export-image.sh bioworker:latest bioworker_latest
sha256sum -c bioworker_latest.tar.zst.sha256
zstd -dc bioworker_latest.tar.zst | docker load
```

Transfer both the archive and its checksum. Run the verification and import commands in the destination directory. For gzip, omit `IMAGE_COMPRESSION`, verify the `.tar.gz.sha256` file and run `docker load -i bioworker_latest.tar.gz`. The exporter uses pigz when available and falls back to gzip. Set `IMAGE_COMPRESSION=zstd` when running `bash make.sh` to use Zstandard for both images.

Tag releases use gzip for offline archives. Manual Docker releases also offer Zstandard. The workflow uploads the compressed files without further compression and requests level 9 gzip for registry layers. The offline archive setting does not affect registry pulls.

## Windows x64 installer

Use a clean checkout with Node.js and npm. Keep local environments out of the bundled resources.

```powershell
python prepare.py gui2
Set-Location biolancher/script/windows_gui_v2
curl.exe -fL -o python-build.tar.gz https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.12.11+20250828-x86_64-pc-windows-msvc-install_only_stripped.tar.gz
tar.exe -xzf python-build.tar.gz
python install_runtime.py
npm.cmd ci
npm.cmd run make
```

`install_runtime.py` installs into the bundled portable Python. It has two
flavours:

- `python install_runtime.py` (full, default): installs the complete
  `requirements.txt` and BioGAIP (from `src/pip_package`), so the packaged app
  ships fully self-contained.
- `python install_runtime.py --flavor mini`: installs only the five launcher
  dependencies needed to boot Streamlit; BioGAIP and its heavier deps stay for
  the optional first-run online setup (smaller package).

Pass `--fallback-mini` to fall back to the mini set when a full install fails
(e.g. on macOS). Set `PIP_INDEX_URL` to override the mirror pinned in
`requirements.txt`.

Find the installer under `out/make/`.

## Run the exported images

Run `docker load -i bioag_latest.tar.gz` and `docker load -i bioworker_latest.tar.gz` in the archive directory. These commands replace existing latest tags. Back up those tags first. After preparing the configuration, run the web interface from the repository root.

```bash
docker run --rm -p 127.0.0.1:8501:8501 \
  -v "$PWD/local-config/system_config.yaml:/app/bioGen/config/system_config.yaml:ro" \
  bioag:latest streamlit
```

Open http://127.0.0.1:8501. Omitting the streamlit argument selects the legacy command-line path. Browser components and external models may still need network access.
## Portable archives and continuous integration

The Windows job creates ZIP and 7z archives from the same packaged directory. Both include the Python runtime and the launcher dependencies. ZIP uses standard Deflate. The smaller 7z archive requires a compatible extractor. Extract the entire folder before launching.

To reproduce the archives locally after `npm run make`, run these commands from `biolancher/script/windows_gui_v2/out` with 7-Zip on PATH and fresh output names.

```powershell
7z a -t7z -mx=9 -mmt=4 make/portable.7z bioag-launcher-win32-x64
7z a -tzip -mx=9 -mmt=4 make/portable.zip bioag-launcher-win32-x64
7z t make/portable.7z
7z t make/portable.zip
```

The documentation workflow builds and uploads the site on pushes to main. To publish it, run the workflow manually on main with the publish option enabled. The Docker workflow uses native Conda packages on ARM64 and excludes Intel-specific wheels from the exported x86 environment. A manual Docker workflow run publishes images to GHCR.
