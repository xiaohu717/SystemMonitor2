#!/usr/bin/env python3
"""SystemMonitor 检测代理（仅依赖 Python 标准库）。

功能：
- 通过检测令牌从服务端读取系统部署路径、监控规则和检测频率；
- 周期扫描受监控文件，计算大小、修改时间与 SHA256；
- 将完整结果或失败信息上报服务端。扫描不完整时不会提交“删除”结果。
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import ipaddress
import json
import os
import platform
import socket
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener

AGENT_VERSION = "1.1.3"
USER_AGENT = f"SystemMonitorAgent/{AGENT_VERSION}"
DEFAULT_CONFIG_PATHS = [
    os.environ.get("SYSTEMMONITOR_CONFIG", ""),
    "/etc/systemmonitor/config.json",
    os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), "SystemMonitor", "config.json"),
    str(Path.cwd() / "agent-config.json"),
]


class AgentError(RuntimeError):
    pass


def is_loopback_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").strip().lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def build_request_opener(url: str, ssl_context=None):
    handlers = []
    if is_loopback_url(url):
        # Corporate Windows proxy policies may otherwise intercept requests to
        # 127.0.0.1 and cause an installed local agent to appear offline.
        handlers.append(ProxyHandler({}))
    if ssl_context is not None:
        handlers.append(HTTPSHandler(context=ssl_context))
    return build_opener(*handlers)


class AgentClient:
    def __init__(self, server_url: str, token: str, insecure: bool = False, timeout: int = 30):
        self.server_url = server_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.ssl_context = None
        if insecure:
            self.ssl_context = ssl._create_unverified_context()

    def request_json(self, path: str, method: str = "GET", payload=None):
        url = f"{self.server_url}{path}"
        data = None
        headers = {"X-Agent-Token": self.token, "User-Agent": USER_AGENT, "Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)
        opener = build_request_opener(url, self.ssl_context)
        try:
            with opener.open(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            message = f"HTTP {exc.code}"
            try:
                body = json.loads(exc.read().decode("utf-8"))
                message = body.get("message") or message
            except Exception:
                pass
            raise AgentError(f"请求服务端失败：{message}") from exc
        except URLError as exc:
            raise AgentError(f"无法连接服务端 {self.server_url}：{exc.reason}") from exc
        except TimeoutError as exc:
            raise AgentError("请求服务端超时") from exc


def utc_iso(timestamp=None):
    value = datetime.fromtimestamp(timestamp, tz=timezone.utc) if timestamp else datetime.now(timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def normalize_pattern(pattern: str) -> str:
    text = str(pattern or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.lstrip("/")


def path_matches(relative_path: str, patterns) -> bool:
    rel = relative_path.replace("\\", "/").strip("/")
    rel_folded = rel.casefold()
    name_folded = rel.rsplit("/", 1)[-1].casefold()
    for raw in patterns or []:
        pattern = normalize_pattern(raw).casefold()
        if not pattern:
            continue
        prefix = pattern[:-3].rstrip("/") if pattern.endswith("/**") else None
        if fnmatch.fnmatch(rel_folded, pattern):
            return True
        if "/" not in pattern and fnmatch.fnmatch(name_folded, pattern):
            return True
        if pattern.endswith("/"):
            folder = pattern.rstrip("/")
            if rel_folded == folder or rel_folded.startswith(folder + "/"):
                return True
        if prefix is not None:
            if rel_folded == prefix or rel_folded.startswith(prefix + "/"):
                return True
            if "/" not in prefix and prefix in rel_folded.split("/"):
                return True
            if prefix.startswith("**/") and ("/" + prefix[3:]) in ("/" + rel_folded):
                return True
    return False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_directory(deployment_path: str, include_patterns, exclude_patterns):
    root = Path(deployment_path)
    if not root.exists() or not root.is_dir():
        raise AgentError(f"部署路径不存在或无法访问：{deployment_path}")
    files = []
    walk_errors = []

    def on_error(error):
        walk_errors.append(error)

    for current, dirnames, filenames in os.walk(root, topdown=True, onerror=on_error, followlinks=False):
        current_path = Path(current)
        kept_dirs = []
        for dirname in dirnames:
            candidate = current_path / dirname
            if candidate.is_symlink():
                continue
            rel_dir = candidate.relative_to(root).as_posix()
            if path_matches(rel_dir, exclude_patterns):
                continue
            kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        for filename in filenames:
            full_path = current_path / filename
            if full_path.is_symlink() or not full_path.is_file():
                continue
            rel_path = full_path.relative_to(root).as_posix()
            if path_matches(rel_path, exclude_patterns):
                continue
            if not path_matches(rel_path, include_patterns):
                continue
            stat_result = full_path.stat()
            files.append({
                "name": filename,
                "relative_path": rel_path,
                "size": stat_result.st_size,
                "modified_at": utc_iso(stat_result.st_mtime),
                "sha256": sha256_file(full_path),
            })
    if walk_errors:
        raise AgentError(f"目录扫描不完整：{walk_errors[0]}")
    files.sort(key=lambda item: item["relative_path"])
    return files


def build_scan_report(deployment_path, include_patterns, exclude_patterns):
    started_at = utc_iso()
    started_monotonic = time.monotonic()
    try:
        files = scan_directory(deployment_path, include_patterns, exclude_patterns)
    except Exception as exc:
        return {
            "status": "failed",
            "started_at": started_at,
            "completed_at": utc_iso(),
            "duration_ms": int((time.monotonic() - started_monotonic) * 1000),
            "agent_version": AGENT_VERSION,
            "hostname": socket.gethostname(),
            "files": [],
            "error": str(exc),
        }
    return {
        "status": "success",
        "started_at": started_at,
        "completed_at": utc_iso(),
        "duration_ms": int((time.monotonic() - started_monotonic) * 1000),
        "agent_version": AGENT_VERSION,
        "hostname": socket.gethostname(),
        "files": files,
    }


def load_config_file(path_value):
    candidates = [path_value] if path_value else DEFAULT_CONFIG_PATHS
    for candidate in candidates:
        if candidate and Path(candidate).expanduser().exists():
            with Path(candidate).expanduser().open("r", encoding="utf-8-sig") as handle:
                return json.load(handle), str(Path(candidate).expanduser())
    return {}, None


def resolve_settings(args):
    file_config, config_path = load_config_file(args.config)
    server_url = args.server_url or os.environ.get("SYSTEMMONITOR_SERVER_URL") or file_config.get("server_url")
    token = args.token or os.environ.get("SYSTEMMONITOR_TOKEN") or file_config.get("token")
    insecure = bool(args.insecure or file_config.get("insecure"))
    if not server_url or not token:
        raise AgentError("缺少服务端地址或检测令牌，请使用 --server-url 与 --token，或通过安装脚本写入配置文件")
    return str(server_url).rstrip("/"), str(token), insecure, config_path


def heartbeat(client, config_path=None):
    agent_path = Path(__file__).resolve()
    payload = {
        "version": AGENT_VERSION,
        "hostname": socket.gethostname(),
        "os_type": platform.system().lower(),
        "python_version": platform.python_version(),
        "install_dir": str(agent_path.parent),
        "agent_path": str(agent_path),
    }
    if config_path:
        payload["config_path"] = str(Path(config_path).resolve())
    response = client.request_json("/api/agent/heartbeat", "POST", payload)
    if response.get("update_available"):
        print(
            f"[Agent] 服务端要求版本 {response.get('latest_version')}，当前版本 {AGENT_VERSION}，请重新运行安装脚本完成升级。",
            flush=True,
        )
    return response


def normalize_system_configs(server_config):
    systems = server_config.get("systems")
    if isinstance(systems, list) and systems:
        return systems
    # Backward compatibility with an older service that returns the single
    # system fields at the top level.
    if server_config.get("deployment_path"):
        return [{
            "system_id": server_config.get("system_id"),
            "system_name": server_config.get("system_name") or "System",
            "deployment_path": server_config.get("deployment_path"),
            "enabled": bool(server_config.get("enabled")),
            "config_version": server_config.get("config_version"),
            "rule": server_config.get("rule") or {},
        }]
    return []


def run_scan_target(client, system_config):
    system_name = system_config.get("system_name") or f"System-{system_config.get('system_id')}"
    if not system_config.get("enabled"):
        print(f"[Agent][{system_name}] 监控规则尚未启用，等待服务端开启检测。", flush=True)
        return None
    rule = system_config.get("rule") or {}
    report = build_scan_report(
        system_config["deployment_path"],
        rule.get("include") or [],
        rule.get("exclude") or [],
    )
    if system_config.get("system_id") is not None:
        report["system_id"] = system_config["system_id"]
    if system_config.get("scope_version"):
        report["scope_version"] = system_config["scope_version"]
    response = client.request_json("/api/agent/scan", "POST", report)
    scan = response.get("scan") or {}
    if response.get("status") == "failed":
        print(f"[Agent][{system_name}] 检测失败已上报：{scan.get('error_message')}", flush=True)
    elif scan.get("is_baseline"):
        print(f"[Agent][{system_name}] 首次基线采集完成，共 {scan.get('file_count', 0)} 个受监控文件。", flush=True)
    elif scan.get("change_count"):
        print(
            f"[Agent][{system_name}] 检测到 {scan.get('change_count')} 项变化：新增 {scan.get('added_count', 0)}、"
            f"修改 {scan.get('modified_count', 0)}、删除 {scan.get('deleted_count', 0)}。",
            flush=True,
        )
    else:
        print(f"[Agent][{system_name}] 检测完成，无文件变化（{scan.get('file_count', 0)} 个文件）。", flush=True)
    return response


def run_all_scans_once(client, server_config):
    targets = normalize_system_configs(server_config)
    if not targets:
        print("[Agent] 服务端没有配置需要检测的业务系统。", flush=True)
        return []
    results = []
    for target in targets:
        if target.get("enabled"):
            results.append(run_scan_target(client, target))
        else:
            print(
                f"[Agent][{target.get('system_name') or target.get('system_id')}] 监控规则尚未启用，跳过检测。",
                flush=True,
            )
    return results


def should_scan(now, last_scan_monotonic, interval, enabled, config_changed=False):
    if not enabled:
        return False
    if config_changed:
        return True
    if last_scan_monotonic is None:
        return True
    return now - last_scan_monotonic >= interval


def run_daemon(client, initial_delay=0, config_path=None):
    # --once already scans all targets during installation. During the startup
    # grace window, treat each target as freshly scanned so it waits for its
    # configured interval instead of scanning twice immediately.
    startup_skip_until = time.monotonic() + max(0, initial_delay) if initial_delay > 0 else 0
    last_scan_by_system = {}
    last_config_by_system = {}
    print(f"[Agent] 检测代理 {AGENT_VERSION} 已启动，服务端：{client.server_url}", flush=True)
    while True:
        try:
            heartbeat(client, config_path=config_path)
            server_config = client.request_json("/api/agent/config")
            targets = normalize_system_configs(server_config)
            heartbeat_interval = max(10, int(server_config.get("heartbeat_interval_seconds") or 30))
            sleep_seconds = heartbeat_interval
            active_keys = set()
            for target in targets:
                system_id = target.get("system_id")
                key = str(system_id) if system_id is not None else str(target.get("deployment_path"))
                active_keys.add(key)
                system_name = target.get("system_name") or key
                rule = target.get("rule") or {}
                interval = max(10, int(rule.get("interval_seconds") or 300))
                enabled = bool(target.get("enabled"))
                config_version = target.get("config_version")
                previous_version = last_config_by_system.get(key)
                config_changed = bool(
                    previous_version is not None
                    and config_version
                    and config_version != previous_version
                )
                if config_changed:
                    print(
                        f"[Agent][{system_name}] 监控规则已更新，下一次检测将使用最新配置并立即执行。",
                        flush=True,
                    )
                    last_scan_by_system[key] = None
                if config_version:
                    last_config_by_system[key] = config_version

                if key not in last_scan_by_system and time.monotonic() < startup_skip_until:
                    last_scan_by_system[key] = time.monotonic()

                if should_scan(
                    time.monotonic(),
                    last_scan_by_system.get(key),
                    interval,
                    enabled,
                    config_changed,
                ):
                    run_scan_target(client, target)
                    last_scan_by_system[key] = time.monotonic()
                elif not enabled:
                    last_scan_by_system[key] = None

                if enabled and last_scan_by_system.get(key) is not None:
                    remaining = interval - (time.monotonic() - last_scan_by_system[key])
                    sleep_seconds = min(sleep_seconds, max(5, remaining))

            for key in list(last_scan_by_system):
                if key not in active_keys:
                    last_scan_by_system.pop(key, None)
                    last_config_by_system.pop(key, None)
            time.sleep(sleep_seconds)
        except KeyboardInterrupt:
            print("[Agent] 收到停止信号，检测代理退出。", flush=True)
            return 0
        except Exception as exc:
            print(f"[Agent] 本轮运行异常：{exc}，10 秒后重试。", flush=True)
            time.sleep(10)

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="SystemMonitor 文件变化检测代理")
    parser.add_argument("--server-url", help="服务端地址，例如 http://127.0.0.1:5000")
    parser.add_argument("--token", help="服务器检测代理令牌")
    parser.add_argument("--config", help="配置文件路径")
    parser.add_argument("--daemon", action="store_true", help="常驻轮询运行")
    parser.add_argument("--once", action="store_true", help="执行一次心跳和检测后退出（默认）")
    parser.add_argument("--insecure", action="store_true", help="跳过 HTTPS 证书验证（仅限内网测试）")
    parser.add_argument("--initial-delay", type=int, default=0, help="常驻模式下大于 0 时先等待一个检测周期，避免安装后立即重复扫描")
    parser.add_argument("--version", action="version", version=f"SystemMonitorAgent {AGENT_VERSION}")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        server_url, token, insecure, config_path = resolve_settings(args)
        client = AgentClient(server_url, token, insecure=insecure)
        if args.daemon:
            return run_daemon(client, initial_delay=max(0, args.initial_delay), config_path=config_path)
        heartbeat(client, config_path=config_path)
        server_config = client.request_json("/api/agent/config")
        if config_path:
            print(f"[Agent] 已加载配置：{config_path}", flush=True)
        results = run_all_scans_once(client, server_config)
        return 0 if all(item.get("accepted", True) for item in results) else 1
    except AgentError as exc:
        print(f"[Agent] 错误：{exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"[Agent] 未预期错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())