"""测试用的假传输层：记录请求、按脚本返回响应。"""

from __future__ import annotations

import json


class FakeTransport:
    """transport(path, params, headers) -> (status, body, set_cookie_list)。"""

    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    def __call__(self, path, params, headers):
        self.calls.append({"path": path, "params": dict(params), "headers": dict(headers)})
        if not self.responses:
            raise AssertionError("没有为 %s 准备响应" % path)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        status, body, cookies = response
        if not isinstance(body, str):
            body = json.dumps(body, ensure_ascii=False)
        return status, body, list(cookies or [])


def ok(result):
    return (200, {"responseCode": "100000", "result": result}, [])


def raw(text, status=200, cookies=None):
    return (status, text, cookies or [])


def login_ok(session="sess-abc"):
    return (200, {"responseCode": "100000", "result": {}}, ["SESSION=%s; Path=/; HttpOnly" % session])
