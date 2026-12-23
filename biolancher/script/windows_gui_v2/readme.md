### how to bulid
1. Download a Windows standalone Python build from https://github.com/indygreg/python-build-standalone/releases. 

    We use cpython-3.12.11+20250828-x86_64-pc-windows-msvc-install_only.tar.gz (https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.12.11+20250828-x86_64-pc-windows-msvc-install_only.tar.gz) here

    or https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.12.11+20250828-x86_64-pc-windows-msvc-install_only_stripped.tar.gz

    if you use linux, try: https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.11.13+20250828-x86_64-unknown-linux-gnu-install_only.tar.gz 

    or https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.11.13+20250828-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz

    if you use mac os, try: https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.11.13+20250828-x86_64-apple-darwin-install_only.tar.gz

    or https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.11.13+20250828-x86_64-apple-darwin-install_only_stripped.tar.gz

2. Extract it to a folder named python in your project directory.

3. Open your terminal (powershell/shell) and install dependencies into the
    bundled Python:

    python install_runtime.py                  # full: requirements.txt + BioGAIP
    python install_runtime.py --flavor mini    # slim: only the 5 launcher deps

    The `full` flavour installs `requirements.txt` and the BioGAIP package
    (`src/pip_package`) so the app ships self-contained. The `mini` flavour
    installs only what Streamlit needs to boot and leaves BioGAIP + its heavier
    deps for the optional first-run online setup. The script locates
    `python/python.exe` (Windows), `python/python` (Linux) or
    `python/bin/python3` (macOS) automatically. Pass `--fallback-mini` to fall
    back to the slim set when a full install fails.

4. Install Node.js and npm if not already installed.  https://nodejs.org/zh-cn/download/ and https://github.com/coreybutler/nvm-windows/releases

5. In the project directory (with package.json, main.js, and app.py), run npm install.

6. To test: npm start.

7. To build the installer exe: npm run make. This will create a setup.exe in the out/make folder using Electron Forge with Squirrel maker, which produces a single exe installer for Windows. Run `python install_runtime.py` (or the `--flavor mini` variant) beforehand so the chosen dependencies are bundled.