"""局域网授权回传服务。

用途：token 约 1 小时失效，重新授权后需要把新凭据送进本机配置。
本服务只监听局域网回环地址，提供：

- GET  /              回传表单页（web/intake.html）
- GET  /healthz       健康检查
- POST /api/import    {"text": "<微营业厅地址或 HAR 片段>"} 或 {"token": "...", "opid": "..."}

安全约束：请求体上限 8 KB；校验失败不写任何文件；日志只记录 token 前 6 位。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, Optional, Tuple
from urllib.parse import urlparse

from .api import ApiError, AuthError, EslinkClient
from .config import Config, ConfigError, resolve_path
from .logging_setup import configure

TOKEN_RE = re.compile(r"token=([0-9a-fA-F]{32})")
TOKEN_ONLY_RE = re.compile(r"^[0-9a-fA-F]{32}$")
OPID_RE = re.compile(r"opid=([A-Za-z0-9_-]{10,})")
MAX_BODY = 8192
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


def extract_credentials(text: str) -> Tuple[str, str]:
    """从地址、HAR 片段或裸 token 中取出 (token, opid)。"""
    raw = text or ""
    token = ""
    match = TOKEN_RE.search(raw)
    if match:
        token = match.group(1)
    elif TOKEN_ONLY_RE.match(raw.strip()):
        token = raw.strip()
    opid_match = OPID_RE.search(raw)
    return token, (opid_match.group(1) if opid_match else "")


def default_web_dir() -> str:
    candidate = os.path.join(os.getcwd(), "web")
    if os.path.isdir(candidate):
        return candidate
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web")


class AuthService:
    """把凭据校验、写配置与后续动作串起来；不依赖 HTTP，便于单测。"""

    def __init__(
        self,
        config_path: Optional[str] = None,
        transport=None,
        logger=None,
        after_import: Optional[Callable[[], None]] = None,
    ) -> None:
        self.config_path = resolve_path(config_path)
        self.transport = transport
        self.logger = logger
        self.after_import = after_import

    def import_credentials(self, text: str) -> Dict:
        token, opid = extract_credentials(text)
        if not token:
            return {"ok": False, "error": "没有找到 32 位 token"}
        try:
            config = Config.load(self.config_path)
        except ConfigError as exc:
            return {"ok": False, "error": str(exc)}
        config.token = token
        if opid:
            config.session = ""
        client = EslinkClient(config, transport=self.transport)
        try:
            money = client.get_balance()
        except AuthError as exc:
            self._log("FAIL", token, str(exc))
            return {"ok": False, "error": "token 无效或已过期（配置未改动）", "diag": str(exc)[:180]}
        except (ApiError, OSError, ValueError) as exc:
            self._log("ERROR", token, str(exc))
            return {"ok": False, "error": "校验失败（配置未改动）", "diag": str(exc)[:180]}
        config.save(self.config_path)
        self._log("OK", token, "balance=%.2f" % money)
        if self.after_import:
            try:
                self.after_import()
            except Exception as exc:  # 后续动作失败不影响"凭据已导入"的结论
                self._log("AFTER", token, str(exc))
        return {"ok": True, "money": money, "session": bool(config.session)}

    def _log(self, tag: str, token: str, detail: str) -> None:
        if self.logger:
            self.logger.info("%s token_prefix=%s %s", tag, token[:6], detail[:180])


class GasAuthServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, service: AuthService, web_dir: str, logger=None):
        super().__init__(address, _Handler)
        self.service = service
        self.web_dir = os.path.abspath(web_dir)
        self.logger = logger


class _Handler(BaseHTTPRequestHandler):
    server_version = "gas-auth/0.1"

    # ---------- 工具 ----------
    def _json(self, code: int, payload: Dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, rel_path: str) -> None:
        target = os.path.abspath(os.path.join(self.server.web_dir, rel_path.lstrip("/")))
        if not target.startswith(self.server.web_dir + os.sep) or not os.path.isfile(target):
            return self._json(404, {"error": "not found"})
        extension = os.path.splitext(target)[1].lower()
        with open(target, "rb") as handle:
            body = handle.read()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(extension, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ---------- 路由 ----------
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/healthz":
            return self._json(200, {"ok": True, "service": "gas-auth"})
        if path in ("/", "/index.html", "/intake"):
            return self._file("intake.html")
        return self._file(path)

    def do_POST(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/import":
            return self._json(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._json(400, {"ok": False, "error": "Content-Length 非法"})
        if length <= 0 or length > MAX_BODY:
            return self._json(413, {"ok": False, "error": "请求体为空或超过 8 KB"})
        raw = self.rfile.read(length).decode("utf-8", "replace")
        try:
            payload = json.loads(raw or "{}")
        except json.JSONDecodeError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        text = str(payload.get("text") or "")
        token = str(payload.get("token") or "")
        if token and not text:
            text = "token=" + token
        result = self.server.service.import_credentials(text)
        return self._json(200 if result.get("ok") else 400, result)

    def log_message(self, fmt: str, *args) -> None:
        if self.server.logger:
            self.server.logger.debug("%s %s", self.address_string(), fmt % args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gas-auth", description="燃气授权回传服务（仅建议局域网使用）")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认仅本机；局域网用 0.0.0.0")
    parser.add_argument("--port", type=int, default=8710)
    parser.add_argument("--config", help="要写入的配置文件路径")
    parser.add_argument("--web-dir", help="静态页面目录，默认 ./web")
    return parser


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)
    log = configure("logs/auth.log")
    service = AuthService(args.config, logger=log)
    web_dir = args.web_dir or default_web_dir()
    server = GasAuthServer((args.host, args.port), service, web_dir, log)
    log.info("gas-auth 监听 %s:%d，页面目录 %s", args.host, args.port, web_dir)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
