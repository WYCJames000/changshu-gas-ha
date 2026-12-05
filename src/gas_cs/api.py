"""ESLink 易联云取数客户端。

平台只提供一条鉴权路径：微信 OAuth 下发的 32 位 token（约 1 小时失效）。
用 token 调 /cloudselfhelp/login 可以换到一枚存活更久的 SESSION Cookie，
后续取数优先带 SESSION，失败再退回 token 并重新兑换。

所有网络访问都经过可注入的 transport，单测不需要联网：
    transport(path, params, headers) -> (status, body, set_cookie_list)
"""

from __future__ import annotations

import json
from typing import Callable, Dict, List, Optional, Tuple

SUCCESS_CODE = "100000"
LOGIN_PATH = "/cloudselfhelp/login"
BALANCE_PATH = "/utility/personalCenter/getPaymentInfo"
TOTAL_PATH = "/fee/total/commonParams"
CHART_PATH = "/fee/chart/iotBarChart"

TransportResult = Tuple[int, str, List[str]]
Transport = Callable[[str, Dict[str, str], Dict[str, str]], TransportResult]


class ApiError(RuntimeError):
    """接口返回了非成功码或不可解析的内容。"""


class AuthError(ApiError):
    """凭据失效：响应为空、登录失败或会话被拒。"""


class IpBlockedError(AuthError):
    """出口 IP 被平台拦截（403）。重试没有意义，应立即失败并提示换网络。"""


def _parse_json(raw: str) -> Dict:
    text = (raw or "").strip()
    if not text:
        raise AuthError("响应为空，通常是 token 或 SESSION 已过期")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise ApiError("响应不是合法 JSON：%s" % text[:120])
    if not isinstance(data, dict):
        raise ApiError("响应不是 JSON 对象")
    return data


def as_float(value, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def urllib_transport(base_url: str, timeout: float = 25.0) -> Transport:
    """基于 urllib 的默认传输实现（惰性导入，便于无网络环境做单测）。"""
    import urllib.error
    import urllib.parse
    import urllib.request

    def _call(path: str, params: Dict[str, str], headers: Dict[str, str]) -> TransportResult:
        data = urllib.parse.urlencode(params).encode()
        request = urllib.request.Request(base_url + path, data=data, method="POST", headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", "replace")
                cookies = response.headers.get_all("Set-Cookie") or []
                return response.status, raw, list(cookies)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            return exc.code, raw, []

    return _call


def extract_session(cookies: List[str]) -> Optional[str]:
    for cookie in cookies or []:
        name, _, rest = cookie.partition("=")
        if name.strip().lower() == "session":
            return rest.split(";", 1)[0].strip()
    return None


class EslinkClient:
    """与易联云平台交互的薄客户端。"""

    def __init__(
        self,
        config,
        transport: Optional[Transport] = None,
        on_session_change: Optional[Callable] = None,
        timeout: float = 25.0,
    ) -> None:
        self.config = config
        self._transport = transport or urllib_transport(config.base_url, timeout)
        self._on_session_change = on_session_change

    # ---------- 底层请求 ----------
    def _headers(
        self,
        session: Optional[str] = None,
        token: Optional[str] = None,
        extra: Optional[Dict[str, str]] = None,
    ) -> Dict[str, str]:
        headers = {
            "User-Agent": self.config.user_agent,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
            "oAuthType": "AUTH_MOBILE",
            "Origin": self.config.base_url,
            "Referer": self.config.base_url + "/",
        }
        if session:
            headers["Cookie"] = "SESSION=" + session
        if token:
            headers["token"] = token
        if extra:
            headers.update(extra)
        return headers

    def _request(
        self,
        path: str,
        params: Dict[str, str],
        session: Optional[str] = None,
        token: Optional[str] = None,
    ) -> Dict:
        status, raw, cookies = self._transport(path, params, self._headers(session, token))
        if status == 403:
            raise IpBlockedError("平台返回 403（常见原因：出口 IP 被限，需在家庭宽带内运行）")
        data = _parse_json(raw)
        if str(data.get("responseCode")) != SUCCESS_CODE:
            code = data.get("responseCode")
            message = data.get("responseMessage") or data.get("message") or ""
            raise ApiError("接口返回 %s %s" % (code, message))
        result = data.get("result")
        return result if isinstance(result, dict) else {}

    # ---------- 会话 ----------
    def _set_session(self, session: str) -> None:
        self.config.session = session
        if self._on_session_change:
            self._on_session_change(self.config)

    def login_session(self, token: Optional[str] = None) -> str:
        """用 token 换一枚 SESSION Cookie。"""
        token = token or self.config.token
        if not token:
            raise AuthError("没有可用 token，无法兑换会话")
        status, raw, cookies = self._transport(LOGIN_PATH, {}, self._headers(token=token))
        session = extract_session(cookies)
        if status != 200 or str(SUCCESS_CODE) not in (raw or "") or not session:
            raise AuthError("token 兑换 SESSION 失败（token 可能已过期）")
        self._set_session(session)
        return session

    def ensure_session(self) -> Optional[str]:
        if self.config.session:
            return self.config.session
        if self.config.token:
            return self.login_session()
        return None

    # ---------- 取数 ----------
    def call(self, path: str, params: Dict[str, str]) -> Dict:
        """会话优先，失败退回 token，再失败用 token 重新兑换一次。"""
        session = self.ensure_session()
        if session:
            try:
                return self._request(path, params, session=session)
            except IpBlockedError:
                raise
            except AuthError:
                self.config.session = ""
        if not self.config.token:
            raise AuthError("会话已失效，且没有可用 token 重新授权")
        try:
            return self._request(path, params, token=self.config.token)
        except IpBlockedError:
            raise
        except AuthError:
            session = self.login_session()
            return self._request(path, params, session=session)

    def get_balance(self) -> float:
        result = self.call(
            BALANCE_PATH,
            {
                "meterType": str(self.config.meter_type),
                "userNo": self.config.user_no,
                "meterNo": self.config.meter_no,
            },
        )
        return as_float(result.get("money"))

    def get_total(self, start: str, end: str) -> float:
        # 注意：这个接口的 userNo 实际传的是表号，与其它接口相反，沿用平台既有行为。
        result = self.call(
            TOTAL_PATH,
            {
                "typeId": str(self.config.meter_type),
                "userNo": self.config.meter_no,
                "start": start + " 00:00:00",
                "end": end + " 23:59:59",
            },
        )
        return as_float(result.get("totalGas"))

    def get_daily(self, month: str) -> Dict[str, float]:
        """month 形如 2026-12，返回 {日期: 当日用量 m³}。"""
        result = self.call(
            CHART_PATH,
            {
                "userNo": self.config.user_no,
                "meterNo": self.config.meter_no,
                "type": "month",
                "meterType": str(self.config.meter_type),
                "startTime": "",
                "endTime": "",
                "time": month,
            },
        )
        out: Dict[str, float] = {}
        for item in result.get("usageDetail") or []:
            if not isinstance(item, dict):
                continue
            day = str(item.get("readingTime") or "")[:10]
            if len(day) != 10:
                continue
            out[day] = as_float(item.get("cycleTotalVolume"))
        return out

    def get_monthly(self, year: str) -> Dict[str, float]:
        """year 形如 2026，返回 {月份: 当月用量 m³}。"""
        result = self.call(
            CHART_PATH,
            {
                "userNo": self.config.user_no,
                "meterNo": self.config.meter_no,
                "type": "year",
                "meterType": str(self.config.meter_type),
                "startTime": "",
                "endTime": "",
                "time": year,
            },
        )
        out: Dict[str, float] = {}
        for item in result.get("usageDetail") or []:
            if not isinstance(item, dict):
                continue
            month = str(item.get("readingTime") or "")[:7]
            if len(month) != 7:
                continue
            out[month] = as_float(item.get("cycleTotalVolume"))
        return out
