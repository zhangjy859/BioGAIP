# 独立开发与发布

在仓库根目录执行下列命令。Python 入口使用 bioGen/，版本和依赖在 pyproject.toml。建议使用 Python 3.11 虚拟环境。

## 开发

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest -v
New-Item -ItemType Directory -Force local-config
Copy-Item biolancher/script/windows_gui_v2/assets/system_config.yaml local-config/system_config.yaml
```

首次配置时执行复制。已有配置请保留。编辑 local-config/system_config.yaml 的模型名、URL 和密钥。不要提交实际配置。每次打开新终端后，激活环境并设置配置文件绝对路径。

```powershell
$env:SYSTEM_CONFIG_YAML_PATH = (Resolve-Path local-config/system_config.yaml).Path
biogaip streamlit
```

默认端口为 8501。首次启动可能下载 Chromium。保留 biogen 和 session_explorer 命令。远程工具和模型服务需要另外配置。

## 构建

- Python 包用 `python -m pip wheel --no-deps . -w dist`。发布前从干净检出构建，避免 build/ 中残留旧文件。安装时使用 `python -m pip install 路径.whl`。
- Linux 或 WSL 使用 Docker、curl、sha256sum、Python 3 和 Bash。运行 `bash make.sh` 会下载并校验缺失的 ONNX 模型，构建 bioag:latest 与 bioworker:latest，导出根目录下同名的 _latest.tar.gz 文件。已有同名标签及归档会更新。容器运行配置见 bioGen/document/configure.md。
- 桌面版先执行 `python prepare.py gui2`。进入 biolancher/script/windows_gui_v2，按 .github/workflows/biolauncher_release.yml 准备独立 python/ 和依赖，再执行 `npm ci` 和 `npm run make`。旧版使用 gui 及 windows_gui。安装包在 out/make/。
- 会话浏览器与文档分别沿用 .github/workflows 下的 sesssion_explorer_github_release.yaml 和 deploy.yml。

## 维护约定

只修改 bioGen/ 下的源码。历史 Docker 与旧版 GUI 的三个差异文件在 compat/docker，新版 GUI 的一个差异文件在 compat/gui2。修复涉及同名文件时检查对应版本。新版 GUI 的 Easy Mode 从标准 Python 包安装。

prepare.py 按目标生成运行目录。生成的 bioGen 子目录每次重建，禁止在其中存放手工改动。添加运行资源时同步检查 prepare.py、pyproject.toml 和 test_release.py。构建脚本不会修改 README 或 Git 忽略规则。

## 复用本地镜像的依赖

如果本机有同平台且依赖版本匹配的旧镜像，可在 WSL 中执行以下命令。仅使用可信的本地镜像。先保留原标签对应的镜像，方便回退。

```bash
docker tag bioag:latest bioag:base-local
docker tag bioworker:latest bioworker:base-local
BIOAG_CONDA_SOURCE=bioag:base-local BIOWORKER_CONDA_SOURCE=bioworker:base-local bash make.sh
```

这会复用 /opt/conda 和 BioAG 的 .condarc，其余运行层与应用文件由当前仓库生成。更新依赖时请省略这两个参数，以重新安装依赖。两种构建都需要联网获取基础镜像和系统包。

## Windows x64 安装器

在干净检出中运行。Forge 将独立 Python 运行时及应用资源放在 resources 下。不要在开发机上已经运行过的 envs/ 中打包本地环境。

```powershell
python prepare.py gui2
Set-Location biolancher/script/windows_gui_v2
curl.exe -fL -o python-build.tar.gz https://github.com/astral-sh/python-build-standalone/releases/download/20250828/cpython-3.12.11+20250828-x86_64-pc-windows-msvc-install_only_stripped.tar.gz
tar.exe -xzf python-build.tar.gz
.\python\python.exe -m pip install --no-compile streamlit==1.59.0 pyyaml psutil==7.0.0 requests
.\python\python.exe -m pip check
npm.cmd ci
npm.cmd run make
```

启动时可跳过首次在线安装，进入 Advanced 模式。Easy 模式需要安装额外的依赖。

## 运行离线镜像

在 WSL 的归档目录下执行 `docker load -i bioag_latest.tar.gz` 和 `docker load -i bioworker_latest.tar.gz`。导入会更新同名 latest 标签，已有镜像请先添加备份标签。在仓库根目录准备好 local-config/system_config.yaml 后，可单独启动网页端。

```bash
docker run --rm -p 127.0.0.1:8501:8501 \
  -v "$PWD/local-config/system_config.yaml:/app/bioGen/config/system_config.yaml:ro" \
  bioag:latest streamlit
```

打开 http://127.0.0.1:8501 。省略 streamlit 参数会进入原有 CLI 路径。离线包包含镜像，首次运行浏览器组件以及使用外部模型仍可能需要联网。
