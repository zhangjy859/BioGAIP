"""Launch BioGAIP locally and save runtime logs in the launcher log directory."""

import os
import sys
import time
import socket
import threading
import subprocess
import shutil
import string
import random
import copy
from http.client import HTTPConnection, HTTPException
from datetime import datetime
import psutil
import yaml
import atexit
import logging
import signal
import re
import tempfile
import traceback
import webbrowser
import streamlit as st

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("BioGAIP-Launcher")

_ACTIVE_PROCESSES = set()
_TEMP_PATHS = set()
_STARTUP_TIMEOUT = 600  # Allow the first Chromium download to finish.


def streamlit_ready(pid, port):
    """Only accept a healthy local listener owned by this launch."""
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        root = psutil.Process(pid)
        for child in [root, *root.children(recursive=True)]:
            try:
                sockets = child.net_connections(kind="tcp4")
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            if any(s.status == psutil.CONN_LISTEN and s.laddr.port == port
                   and s.laddr.ip in ("127.0.0.1", "0.0.0.0") for s in sockets):
                connection.request("GET", "/_stcore/health")
                response = connection.getresponse()
                return response.status == 200 and response.read(16).strip() == b"ok"
    except (OSError, HTTPException, psutil.Error):
        pass
    finally:
        connection.close()
    return False


def runtime_log_path():
    root = os.environ.get("BIOGAIP_LOG_DIR", os.getcwd())
    try:
        os.makedirs(root, exist_ok=True)
        fd, path = tempfile.mkstemp(prefix="bioag-", suffix=".log", dir=root)
    except OSError:
        fd, path = tempfile.mkstemp(prefix="bioag-", suffix=".log")
    os.close(fd)
    return path


def lifecycle(path, event):
    try:
        with open(path, "a", encoding="utf-8") as log:
            log.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {event}\n")
    except OSError:
        pass


def monitor_process(process, port, path):
    """Observe health without restarting the server or touching Streamlit state."""
    started = time.monotonic()
    previous = None
    last_report = 0
    while process.poll() is None:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            healthy = streamlit_ready(process.pid, port)
            now = time.monotonic()
            if healthy != previous or now - last_report >= 60:
                lifecycle(path, f"health={healthy} pid={process.pid} port={port} elapsed={now-started:.0f}s")
                previous, last_report = healthy, now
    code = process.returncode
    lifecycle(path, f"CLI exit pid={process.pid} code={code} hex=0x{code & 0xffffffff:08X} elapsed={time.monotonic()-started:.1f}s")


def kill_process_tree(p):
    if p.poll() is not None:
        return
    if hasattr(p, "launch_log"):
        lifecycle(p.launch_log, f"Stop requested for pid={p.pid}")
    try:
        if sys.platform == "win32":
            subprocess.run(['taskkill', '/F', '/T', '/PID', str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            os.killpg(p.pid, signal.SIGKILL)
        p.kill()
        p.wait(timeout=2)
    except Exception as e:
        logger.error(f"Failed to kill process tree: {e}")

def cleanup_all_resources():
    for p in list(_ACTIVE_PROCESSES):
        kill_process_tree(p)
    for path in list(_TEMP_PATHS):
        try:
            if os.path.exists(path):
                if os.path.isdir(path):
                    shutil.rmtree(path)
                else:
                    os.remove(path)
                logger.info(f"Cleaned up temporary path: {path}")
        except Exception as e:
            logger.error(f"Failed to clean up path {path}: {e}")

atexit.register(cleanup_all_resources)

def stop_current_session():
    if 'bypass_process' in st.session_state and st.session_state.bypass_process:
        p = st.session_state.bypass_process
        logger.info("Terminating running BioGAIP process tree...")
        kill_process_tree(p)
        if p in _ACTIVE_PROCESSES:
            _ACTIVE_PROCESSES.remove(p)
        st.session_state.bypass_process = None
        st.session_state.biogaip_url = None
        st.session_state.biogaip_startup_error = None
        logger.info("Process terminated successfully.")

def request_launch():
    """Disable Run before the launch begins."""
    st.session_state.launch_pending = True

def is_port_occupied(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(('127.0.0.1', port)) == 0


def find_processes_on_port(port):
    """Return details for every process currently listening on the given port."""
    found = []
    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
        try:
            conns = proc.net_connections(kind='inet')
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
        listening = False
        for conn in conns:
            if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr[1] == port:
                listening = True
                break
        if not listening:
            continue
        info = proc.info
        username = None
        try:
            username = proc.username()
        except Exception:
            username = None
        create_time = info.get('create_time')
        found.append({
            'pid': info.get('pid'),
            'name': info.get('name') or 'unknown',
            'cmdline': ' '.join(info.get('cmdline') or []),
            'username': username,
            'create_time': datetime.fromtimestamp(create_time).strftime('%Y-%m-%d %H:%M:%S') if create_time else '',
        })
    return found


def terminate_process_by_pid(pid):
    """Terminate a process (and its tree) by PID. Return (success, message)."""
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True, "process no longer exists"
    except Exception as exc:
        return False, str(exc)
    try:
        if sys.platform == "win32":
            res = subprocess.run(
                ['taskkill', '/F', '/T', '/PID', str(pid)],
                capture_output=True, text=True,
            )
            detail = (res.stdout or '').strip() or (res.stderr or '').strip()
            if res.returncode == 0:
                return True, detail or "terminated"
            return False, detail or f"taskkill exited with code {res.returncode}"
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        except psutil.NoSuchProcess:
            pass
        return True, "terminated"
    except Exception as exc:
        return False, str(exc)

def stream_process_logs(pipe, log_file_path):
    """Keep installer messages and URLs for diagnostics only."""
    with pipe:
        try:
            with open(log_file_path, "a", encoding="utf-8") as log:
                for line in pipe:
                    line = re.sub(r"(https?://)[^/\s]+@", r"\1[redacted]@", line)
                    line = re.sub(r"(?i)([?&](?:token|key|signature)=)[^&\s]+", r"\1[redacted]", line)
                    line = re.sub(r"(?i)(\b(?:api[_ -]?key|password|authorization|x-api-key)\b['\"]?\s*[:=]\s*).*", r"\1[redacted]", line)
                    log.write(line)
                    log.flush()
        except OSError:
            # Even a full disk must not block or close the child's output pipe.
            for _ in pipe:
                pass


def wait_for_startup(process, port, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return f"BioGAIP exited with code {process.returncode}. Check the launch log."
        if streamlit_ready(process.pid, port) and process.poll() is None:
            return None
        time.sleep(0.5)
    return f"Streamlit did not become ready on port {port} within {timeout} seconds."


def _auto_open_browser(url):
    """Open the freshly launched BioAG app in the user's default browser."""
    try:
        if not webbrowser.open(url, new=2):
            logger.warning(f"webbrowser.open returned False for {url}")
    except Exception as exc:
        logger.warning(f"Failed to auto-open browser for {url}: {exc}")


def main():
    st.set_page_config(page_title="BioGAIP Easy Launcher", page_icon="🚀", layout="wide")
    
    st.markdown("""
        <style>
        [data-testid="stHeader"] {display: none;}
        .stDeployButton {display: none;}
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        </style>
    """, unsafe_allow_html=True)

    st.title("🚀 BioGAIP Easy Launcher")
    st.markdown("A lightweight tool to launch pre-configured BioGAIP instances locally.")

    if 'license_accepted' not in st.session_state:
        st.session_state.license_accepted = False

    if not st.session_state.license_accepted:
        st.warning("📜 AGPL-3 License Agreement")
        st.markdown("""
        **GNU Affero General Public License, version 3**

        Copyright (C) 2025 BioGAIP Team.

        BioGAIP, bioAG, and bioWorker are free software: you can redistribute
        them and/or modify them under the terms of the GNU Affero General Public
        License as published by the Free Software Foundation, either version 3
        of the License, or (at your option) any later version.

        BioGAIP, bioAG, and bioWorker are distributed in the hope that they will
        be useful, but WITHOUT ANY WARRANTY; without even the implied warranty
        of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
        Affero General Public License for more details.

        You should have received a copy of the GNU Affero General Public License
        along with these programs. If not, see
        [the full AGPL-3.0 license](https://www.gnu.org/licenses/agpl-3.0.html) (https://www.gnu.org/licenses/agpl-3.0.html).

        **THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
        IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
        FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.**
        """)
        agree = st.checkbox("I accept the terms of the AGPL-3.0 License and understand there is no warranty or liability.")
        if st.button("Continue") and agree:
            st.session_state.license_accepted = True
            st.rerun()
        st.stop()
        
    if 'step' not in st.session_state:
        st.session_state.step = 1
        st.session_state.params = {}
        st.session_state.config_method = None
        st.session_state.random_key = '_' + ''.join(random.choices(string.ascii_letters + string.digits, k=6))
        
    command = [sys.executable, "-m", "bioGen.cli"]

    if st.session_state.step == 1:
        st.header("Step 1: Environment Check")
        with st.expander("Details", expanded=True):
            st.write("Checking for BioGAIP environment executable...")
            try:
                from streamlit_cookies_manager import EncryptedCookieManager
                subprocess.run(command + ["-h"], capture_output=True, check=True)
            except (ImportError, subprocess.SubprocessError, OSError) as exc:
                st.error(f"Easy mode dependencies are unavailable: {exc}")
                st.stop()
            st.success(f"BioGAIP is available in `{sys.executable}`.")

        with st.expander("Advanced Options", expanded=True):
            force_mode = st.checkbox("Force Mode (allow multiple instances)", value=st.session_state.get('force_mode', False))
            allow_network = st.checkbox("Allow Connections from the Local Network", value=st.session_state.get('allow_network_visit', False))
            auto_open = st.checkbox("Auto-open browser after launch", value=st.session_state.get('auto_open_browser', True))
            st.session_state.force_mode = force_mode
            st.session_state.allow_network_visit = allow_network
            st.session_state.auto_open_browser = auto_open

        if st.button("Next ➡️"):
            st.session_state.step = 2
            st.rerun()

    elif st.session_state.step == 2:
        st.header("Step 2: Parameter Configuration")
        if st.session_state.config_method is None:
            st.subheader("Choose Your LLM API Configuration Method")
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("### 📤 Upload File\n**Pros:**\n- Quick and straightforward\n- Allow custom configurations")
                if st.button("Upload File", key="select_upload"):
                    st.session_state.config_method = "Upload File"
                    st.rerun()
            with col2:
                st.markdown("### ✏️ Online Edit\n**Pros:**\n- Edit directly in browser\n- Easy quick adjustments")
                if st.button("Select Online Edit", key="select_online"):
                    st.session_state.config_method = "Online Edit"
                    st.rerun()
        else:
            st.subheader(f"Configuration: {st.session_state.config_method}")
            
            home_dir = os.path.expanduser("~")
            default_cache_path = os.path.join(home_dir, "bioGen", "cache")

            conf_file_buffer = None
            m1_name = m1_base = m1_key = m4_name = m4_base = m4_key = ""
            use_sep_api = False

            if st.session_state.config_method == "Upload File":
                conf_file_buffer = st.file_uploader("Configure File (required)", type=["yaml", "yml"])
            else:
                st.markdown("#### Primary LLM Configuration (Model 1)")
                m1_name = st.text_input("Model Name", value="gpt-4o")
                m1_base = st.text_input("Base URL", value="https://api.openai.com/v1")
                m1_key = st.text_input("API Key", type="password")

                with st.expander("Advanced Model Settings"):
                    max_tokens = st.number_input("Max Tokens", value=131072, step=1024)
                    family = st.text_input("Model Family", value="gpt-4o")
                    
                    c1, c2, c3 = st.columns(3)
                    vision = c1.checkbox("Vision Support", value=False)
                    func_call = c2.checkbox("Function Calling", value=True)
                    json_out = c3.checkbox("JSON Output", value=False)
                    
                    c4, c5, _ = st.columns(3)
                    struct_out = c4.checkbox("Structured Output", value=True)
                    multi_sys = c5.checkbox("Multiple System Messages", value=True)

                st.markdown("#### Advanced Summary Configuration")
                use_sep_api = st.checkbox("Use separate summary API (assign to Model 4)")
                if use_sep_api:
                    st.markdown("##### Summary LLM Configuration (Model 4)")
                    m4_name = st.text_input("Summary Model Name", value="gpt-4o-mini")
                    m4_base = st.text_input("Summary Base URL", value="https://api.openai.com/v1")
                    m4_key = st.text_input("Summary API Key", type="password")
                    
                    with st.expander("Advanced Summary Model Settings"):
                        m4_max_tokens = st.number_input("Summary Max Tokens", value=131072, step=1024)
                        m4_family = st.text_input("Summary Model Family", value="gpt-4o-mini")
                        
                        sc1, sc2, sc3 = st.columns(3)
                        m4_vision = sc1.checkbox("Summary Vision Support", value=False)
                        m4_func_call = sc2.checkbox("Summary Function Calling", value=True)
                        m4_json_out = sc3.checkbox("Summary JSON Output", value=False)
                        
                        sc4, sc5, _ = st.columns(3)
                        m4_struct_out = sc4.checkbox("Summary Structured Output", value=True)
                        m4_multi_sys = sc5.checkbox("Summary Multiple System Messages", value=True)

            with st.expander("Advanced Database & Cache Options", expanded=False):
                session_id = st.text_input("Session ID (optional)", help="Leave blank to generate a random ID automatically")
                conda_meta = st.text_input("Conda Meta DB (optional)")
                workflow = st.text_input("Workflow DB (optional)")
                user_ext = st.text_input("User Ext Resources (Directory with pdf, docx, txt, etc. Optional)")
                cache = st.text_input("Cache Dir", value=default_cache_path)
                res_cache = st.text_input("Resource Cache Dir", value=default_cache_path)
                proxy = st.text_input("HTTP Proxy (optional)", help="e.g. http://127.0.0.1:7890")

            st.markdown("#### App Settings")
            col_u1, col_u2, col_u3 = st.columns(3)
            user_name = col_u1.text_input("User Name", value="admin")
            user_password = col_u2.text_input("Password", value="admin", type="password")
            bioag_port = col_u3.number_input("Frontend Port", min_value=1024, max_value=65535, value=8501)
            
            cols = st.columns(3)
            back_to_selection = cols[0].button("⬅️ Back to Selection")
            back_to_step1 = cols[1].button("⬅️ Back to Step 1")
            next_button = cols[2].button("Next ➡️")

            if back_to_selection:
                st.session_state.config_method = None
                st.rerun()
            if back_to_step1:
                st.session_state.step = 1
                st.session_state.config_method = None
                st.rerun()

            if next_button:
                logger.info("Generating configuration file...")
                tmp_dir = os.path.join(cache, "config_tmp", st.session_state.random_key)
                os.makedirs(tmp_dir, exist_ok=True)
                
                _TEMP_PATHS.add(tmp_dir)

                config_output_path = os.path.join(tmp_dir, "system_config.yaml")

                if st.session_state.config_method == "Upload File":
                    if conf_file_buffer is None:
                        st.error("Please upload a configuration file.")
                        st.stop()
                    with open(config_output_path, "wb") as f:
                        f.write(conf_file_buffer.getbuffer())
                else:
                    template_path = 'assets/system_config.yaml'
                    if not os.path.exists(template_path):
                        template_path = 'resources/assets/system_config.yaml'

                    try:
                        with open(template_path, 'r', encoding='utf-8') as f:
                            config_yaml = yaml.safe_load(f)
                    except Exception as e:
                        logger.warning(f"Could not load template yaml: {e}. Generating from scratch.")
                        config_yaml = {"model_client": {"model_client1": {"class": "OpenAIChatCompletionClient", "kwargs": {}}}}

                    if 'model_client' not in config_yaml:
                        config_yaml['model_client'] = {}
                    
                    base_client = config_yaml['model_client'].get('model_client1', {}).copy()
                    if 'kwargs' not in base_client: base_client['kwargs'] = {}
                    if 'class' not in base_client: base_client['class'] = "OpenAIChatCompletionClient"
                    
                    base_client['kwargs']['model'] = m1_name
                    base_client['kwargs']['base_url'] = m1_base
                    base_client['kwargs']['api_key'] = m1_key
                    base_client['kwargs']['max_tokens'] = max_tokens
                    base_client['kwargs']['model_info'] = {
                        "vision": vision,
                        "function_calling": func_call,
                        "json_output": json_out,
                        "family": family,
                        "structured_output": struct_out,
                        "multiple_system_messages": multi_sys
                    }

                    config_yaml['model_client']['model_client1'] = copy.deepcopy(base_client)
                    config_yaml['model_client']['model_client2'] = copy.deepcopy(base_client)
                    config_yaml['model_client']['model_client3'] = copy.deepcopy(base_client)

                    if use_sep_api:
                        summary_client = copy.deepcopy(base_client)
                        summary_client['kwargs']['model'] = m4_name
                        summary_client['kwargs']['base_url'] = m4_base
                        summary_client['kwargs']['api_key'] = m4_key
                        summary_client['kwargs']['max_tokens'] = m4_max_tokens
                        summary_client['kwargs']['model_info'] = {
                            "vision": m4_vision,
                            "function_calling": m4_func_call,
                            "json_output": m4_json_out,
                            "family": m4_family,
                            "structured_output": m4_struct_out,
                            "multiple_system_messages": m4_multi_sys
                        }
                        config_yaml['model_client']['model_client4'] = summary_client
                    else:
                        config_yaml['model_client']['model_client4'] = copy.deepcopy(base_client)

                    with open(config_output_path, 'w', encoding='utf-8') as f:
                        yaml.safe_dump(config_yaml, f, allow_unicode=True)

                st.session_state.params = {
                    "session_id": session_id,
                    "conf_file": config_output_path,
                    "conda_meta": conda_meta, "workflow": workflow, "user_ext": user_ext,
                    "cache": cache, "res_cache": res_cache, "proxy": proxy,
                    "user_name": user_name, "user_password": user_password,
                    "bioag_port": bioag_port
                }
                st.session_state.step = 3
                st.rerun()

    elif st.session_state.step == 3:
        st.header("Step 3: Execute")
        params = st.session_state.params
        port = params['bioag_port']
        need_refresh = False
        
        with st.expander("Parameters Summary", expanded=False):
            st.json(params)

        process = st.session_state.get('bypass_process')
        is_running = (
            process is not None
            and process.poll() is None
            and bool(st.session_state.get('biogaip_url'))
        )
        has_failed = (
            st.session_state.get('biogaip_startup_error') is not None
            or (process is not None and process.poll() is not None)
        )
        launch_pending = st.session_state.get('launch_pending', False)

        if is_running:
            bioag_url = st.session_state.biogaip_url or f"http://127.0.0.1:{port}"

            lan_url = ""
            if st.session_state.get('allow_network_visit', False):
                try:
                    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as _s:
                        _s.connect(("8.8.8.8", 80))
                        lan_ip = _s.getsockname()[0]
                    if lan_ip:
                        lan_url = f"http://{lan_ip}:{port}"
                except Exception:
                    lan_url = ""

            st.success(f"BioAG is running at {bioag_url}")
            if lan_url:
                st.caption(f"Also reachable on your local network: {lan_url}")
            st.link_button("Open BioAG", bioag_url, type="primary")
            st.warning(
                "**First launch takes about 2 minutes.** BioAG is still loading in the "
                "background, so the page may stay blank or keep spinning for a while. "
                "**Please wait about 2 minutes, then refresh the page with F5.**"
            )
        elif has_failed and not launch_pending:
            reason = st.session_state.get('biogaip_startup_error')
            if not reason and process is not None:
                reason = f"Process terminated unexpectedly (Exit code: {process.returncode})."
            log_path = st.session_state.get('biogaip_log_file')
            st.error(f"❌ BioGAIP startup failed: {reason} Log file: `{log_path}`")

        # Port conflict: show the offending process and offer to terminate it.
        port_conflict = st.session_state.get('port_conflict')
        if port_conflict and not launch_pending and not is_running:
            st.warning(f"Port {port} is already in use by another process.")
            for p in port_conflict:
                cmd = p.get('cmdline') or ''
                if len(cmd) > 160:
                    cmd = cmd[:160] + '…'
                detail = f"**PID {p['pid']}** · `{p['name']}`"
                if p.get('username'):
                    detail += f" · user `{p['username']}`"
                if p.get('create_time'):
                    detail += f" · started {p['create_time']}"
                st.markdown(detail)
                if cmd:
                    st.caption(f"Command: {cmd}")
            col_term, col_cancel = st.columns(2)
            if col_term.button("🛑 Terminate process", type="primary", use_container_width=True):
                outcome = []
                for p in port_conflict:
                    ok, msg = terminate_process_by_pid(p['pid'])
                    outcome.append({'pid': p['pid'], 'name': p['name'], 'success': ok, 'message': msg})
                st.session_state.terminate_outcome = outcome
                st.session_state.port_conflict = None
                st.rerun()
            if col_cancel.button("Cancel", use_container_width=True):
                st.session_state.port_conflict = None
                st.rerun()

        # Show the result of a previous terminate action.
        terminate_outcome = st.session_state.get('terminate_outcome')
        if terminate_outcome:
            for o in terminate_outcome:
                if o['success']:
                    st.success(f"✅ Terminated PID {o['pid']} ({o['name']}).")
                else:
                    st.error(f"❌ Failed to terminate PID {o['pid']} ({o['name']}): {o['message']}")

        log_file = st.session_state.get('biogaip_log_file')
        if log_file and os.path.exists(log_file):
            st.caption(f"Runtime log: {log_file}")
            with st.expander("📝 Runtime Logs", expanded=True):
                col_l1, col_l2 = st.columns([1, 4])
                if col_l1.button("🔄 Refresh Logs", use_container_width=True):
                    st.rerun()
                
                auto_refresh = col_l2.checkbox("Auto-Refresh (Auto-updates every 1.5 seconds)")
                if auto_refresh and is_running:
                    need_refresh = True

                try:
                    with open(log_file, "r", encoding="utf-8") as lf:
                        lines = lf.readlines()
                        log_content = "".join(lines[-1000:])
                    st.code(log_content, language="bash")
                except Exception as e:
                    st.error(f"Error reading log file: {e}")

        st.markdown("---")
        cols = st.columns(3)
        if cols[0].button("⬅️ Back", disabled=launch_pending):
            st.session_state.step = 2
            st.rerun()
            
        if cols[1].button(
            "🛑 Stop / Clear Status",
            disabled=(process is None or launch_pending)
        ):
            stop_current_session()
            st.success("Environment stopped and status cleared.")
            st.rerun()

        cols[2].button(
            "▶️ Run",
            disabled=(is_running or launch_pending),
            on_click=request_launch
        )

        if launch_pending:
            st.session_state.pop('terminate_outcome', None)
            try:
                with st.spinner("Starting BioGAIP. Waiting for its startup result..."):
                    logger.info(f"Preparing to run BioGAIP on port {port}...")
                    if is_port_occupied(port):
                        if st.session_state.get('force_mode', False):
                            st.warning(f"Port {port} is occupied, but Force Mode is enabled. Execution will proceed.")
                            logger.warning(f"Port {port} occupied, proceeding due to Force Mode.")
                        else:
                            st.session_state.port_conflict = find_processes_on_port(port)
                            logger.warning(f"Port {port} occupied; prompting user to terminate the conflicting process.")
                            st.session_state.launch_pending = False
                            st.rerun()

                    env = copy.deepcopy(os.environ)
                    
                    sid = params.get("session_id", "").strip()
                    if not sid:
                        sid = random.randbytes(3).hex()
                    persist_dir = os.path.join(params["cache"], f"user_sessions_{sid}")

                    env["PERSIST_DIR"] = persist_dir
                    env["SYSTEM_CONFIG_YAML_PATH"] = params["conf_file"]
                    env["BIOAG_PORT"] = str(port)
                    env["BIOGEN_BYPASSMODE"] = "true"
                    env["TQDM_DISABLE"] = "1"
                    env["COOKIE_PASSWORD"] = ''.join(random.choices(string.ascii_letters + string.digits, k=16))

                    if params["proxy"]:
                        env["http_proxy"] = params["proxy"]
                        env["https_proxy"] = params["proxy"]
                    if params["user_name"] and params["user_password"]:
                        env["APP_USER"] = f"{params['user_name']}:{params['user_password']}"
                        
                    if params["conda_meta"]: env["CONDA_META_DATABASE"] = params["conda_meta"]
                    if params["workflow"]: env["WORKFLOW_DATABASE"] = params["workflow"]
                    if params["user_ext"]: env["USER_EXT_DATABASE"] = params["user_ext"]
                    if params["cache"]: env["WORK_DIR"] = params["cache"]
                    
                    if st.session_state.allow_network_visit:
                        env["STREAMLIT_SERVER_ADDRESS"] = "0.0.0.0"
                    else:
                        env["STREAMLIT_SERVER_ADDRESS"] = "127.0.0.1"

                    log_file_path = runtime_log_path()
                    env["PYTHONFAULTHANDLER"] = "1"
                    env["PYTHONUNBUFFERED"] = "1"
                    env["PYTHONIOENCODING"] = "utf-8"
                    if sys.platform == "win32":
                        env["STREAMLIT_SERVER_FILE_WATCHER_TYPE"] = "none"
                    st.session_state.biogaip_log_file = log_file_path
                    st.session_state.biogaip_url = None
                    st.session_state.biogaip_startup_error = None

                    try:
                        with open(log_file_path, "w", encoding="utf-8") as lf:
                            lf.write("="*60 + "\n")
                            lf.write("🚀 BioGAIP Process Starting...\n")
                            lf.write("="*60 + "\n")
                            lf.write(f"Launcher pid={os.getpid()} python={sys.version.split()[0]} port={port}\n")
                            lf.write(f"Proxy configured={bool(params['proxy'])} network={st.session_state.allow_network_visit}\n")

                        popen_kwargs = {
                            "env": env,
                            "stdout": subprocess.PIPE,
                            "stderr": subprocess.STDOUT,
                            "text": True,
                            "encoding": "utf-8",
                            "errors": "replace",
                            "bufsize": 1
                        }
                        
                        if sys.platform == "win32":
                            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
                        else:
                            popen_kwargs["start_new_session"] = True

                        process = subprocess.Popen(
                            command + ["--port", str(port)],
                            **popen_kwargs
                        )
                        
                        st.session_state.bypass_process = process
                        process.launch_log = log_file_path
                        lifecycle(log_file_path, f"CLI start pid={process.pid}")
                        _ACTIVE_PROCESSES.add(process)

                        log_thread = threading.Thread(
                            target=stream_process_logs,
                            args=(process.stdout, log_file_path),
                            daemon=True
                        )
                        log_thread.start()
                        threading.Thread(target=monitor_process, args=(process, port, log_file_path), daemon=True).start()

                        startup_error = wait_for_startup(process, port, _STARTUP_TIMEOUT)
                        if startup_error:
                            st.session_state.biogaip_startup_error = startup_error
                            if process.poll() is None:
                                kill_process_tree(process)
                            log_thread.join(timeout=2)
                            logger.error(f"BioGAIP startup failed: {startup_error}; log file: {log_file_path}")
                        else:
                            lifecycle(log_file_path, f"Ready on port={port}")
                            st.session_state.biogaip_url = f"http://127.0.0.1:{port}"
                            logger.info(f"BioGAIP launched with PID {process.pid} at {st.session_state.biogaip_url}")
                            if st.session_state.get('auto_open_browser', True):
                                _auto_open_browser(st.session_state.biogaip_url)

                    except Exception as e:
                        logger.exception("Exception occurred during process launch")
                        st.session_state.biogaip_startup_error = str(e)
                        try:
                            with open(log_file_path, "a", encoding="utf-8") as lf:
                                lf.write("\nBioGAIP launch failed:\n")
                                lf.write(traceback.format_exc())
                        except OSError as log_error:
                            logger.error(f"Failed to write launch error log: {log_error}")
                        st.error(f"Error launching BioGAIP executable: {e}. Log file: `{log_file_path}`")
            finally:
                st.session_state.launch_pending = False

            st.rerun()

        if need_refresh:
            time.sleep(1.5)
            st.rerun()

if __name__ == "__main__":
    main()
