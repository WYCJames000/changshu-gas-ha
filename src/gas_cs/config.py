"""配置读取、校验与原子写入。

配置是一个 JSON 文件，默认路径为当前目录下的 config.json，
可用环境变量 GAS_CS_CONFIG 或命令行 --config 覆盖。

本模块不做任何网络访问，便于单元测试。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional

DEFAULT_BASE_URL = "https://cloudselfhelp-mobile.eslink.cc"
DEFAULT_METER_TYPE = 17
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
    "MicroMessenger/8.0.80 NetType/WIFI Language/zh_CN"
)
ENV_CONFIG = "GAS_CS_CONFIG"
CONFIG_PERMISSION = 0o600


class ConfigError(ValueError):
    """配置文件缺失、不可读或字段非法。"""


def _text(data: Dict[str, Any], key: str, *, required: bool = False, default: str = "") -> str:
    value = data.get(key, default)
    if value is None:
        value = default
    if not isinstance(value, str):
        raise ConfigError("字段 %s 必须是字符串" % key)
    value = value.strip()
    if required and not value:
        raise ConfigError("字段 %s 不能为空" % key)
    return value


@dataclass
class MqttConfig:
    """MQTT Broker 连接信息。"""

    host: str = "127.0.0.1"
    port: int = 1883
    username: str = ""
    password: str = ""
    client_id_prefix: str = "gas-cs"

    def __post_init__(self) -> None:
        if not isinstance(self.host, str) or not self.host.strip():
            raise ConfigError("mqtt.host 不能为空")
        try:
            port = int(self.port)
        except (TypeError, ValueError):
            raise ConfigError("mqtt.port 必须是整数")
        if not 0 < port < 65536:
            raise ConfigError("mqtt.port 必须在 1-65535 之间")
        self.port = port
        for name in ("username", "password", "client_id_prefix"):
            value = getattr(self, name)
            if value is None:
                setattr(self, name, "")
            elif not isinstance(value, str):
                raise ConfigError("mqtt.%s 必须是字符串" % name)
        self.client_id_prefix = self.client_id_prefix.strip() or "gas-cs"


@dataclass
class Config:
    """一份完整的运行配置。

    凭据有两种：token（微营业厅地址里的 32 位凭据，约 1 小时失效）和
    session（用 token 换到的 SESSION Cookie，存活更久）。轮询优先用
    session，session 失效时再用 token 重新兑换。
    """

    token: str = ""
    user_no: str = ""
    meter_no: str = ""
    base_url: str = DEFAULT_BASE_URL
    meter_type: int = DEFAULT_METER_TYPE
    user_agent: str = DEFAULT_USER_AGENT
    session: str = ""
    token_set_at: str = ""
    session_set_at: str = ""
    mqtt: MqttConfig = field(default_factory=MqttConfig)

    def __post_init__(self) -> None:
        self.base_url = (self.base_url or DEFAULT_BASE_URL).rstrip("/")
        if not self.base_url.startswith("https://"):
            raise ConfigError("base_url 必须是 https:// 开头的地址")
        try:
            self.meter_type = int(self.meter_type)
        except (TypeError, ValueError):
            raise ConfigError("meter_type 必须是整数")
        for name in ("token", "session", "user_no", "meter_no", "user_agent"):
            value = getattr(self, name)
            if value is None:
                setattr(self, name, "")
            elif not isinstance(value, str):
                raise ConfigError("字段 %s 必须是字符串" % name)
        if not self.user_no:
            raise ConfigError("user_no 不能为空")
        if not self.meter_no:
            raise ConfigError("meter_no 不能为空")
        if not self.token and not self.session:
            raise ConfigError("token 与 session 至少需要一个")

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Config":
        if not isinstance(data, dict):
            raise ConfigError("配置必须是 JSON 对象")
        mqtt_raw = data.get("mqtt") or {}
        if isinstance(mqtt_raw, MqttConfig):
            mqtt = mqtt_raw
        elif isinstance(mqtt_raw, dict):
            mqtt = MqttConfig(
                host=_text(mqtt_raw, "host", default="127.0.0.1"),
                port=mqtt_raw.get("port", 1883),
                username=_text(mqtt_raw, "username"),
                password=_text(mqtt_raw, "password"),
                client_id_prefix=_text(mqtt_raw, "client_id_prefix", default="gas-cs"),
            )
        else:
            raise ConfigError("mqtt 必须是对象")
        return cls(
            token=_text(data, "token"),
            user_no=_text(data, "user_no"),
            meter_no=_text(data, "meter_no"),
            base_url=_text(data, "base_url", default=DEFAULT_BASE_URL),
            meter_type=data.get("meter_type", DEFAULT_METER_TYPE),
            user_agent=_text(data, "user_agent", default=DEFAULT_USER_AGENT),
            session=_text(data, "session"),
            token_set_at=_text(data, "token_set_at"),
            session_set_at=_text(data, "session_set_at"),
            mqtt=mqtt,
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def redacted(self) -> Dict[str, Any]:
        """返回可安全写进日志或终端输出的副本。"""
        data = self.to_dict()
        for name in ("token", "session"):
            value = data.get(name) or ""
            data[name] = ("%s…(%d)" % (value[:6], len(value))) if value else ""
        data["mqtt"]["password"] = "***" if data["mqtt"]["password"] else ""
        return data

    @classmethod
    def load(cls, path: Optional[str] = None) -> "Config":
        resolved = resolve_path(path)
        try:
            with open(resolved, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            raise ConfigError("找不到配置文件 %s（可从 config.example.json 复制）" % resolved)
        except json.JSONDecodeError as exc:
            raise ConfigError("配置文件不是合法 JSON：%s" % exc)
        except OSError as exc:
            raise ConfigError("读取配置文件失败：%s" % exc)
        return cls.from_dict(data)

    def save(self, path: Optional[str] = None) -> str:
        """原子写入并收紧权限，返回最终路径。"""
        resolved = resolve_path(path)
        directory = os.path.dirname(os.path.abspath(resolved))
        os.makedirs(directory, exist_ok=True)
        tmp = resolved + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(self.to_dict(), handle, ensure_ascii=False, indent=1)
            handle.write("\n")
        try:
            os.chmod(tmp, CONFIG_PERMISSION)
        except OSError:
            pass
        os.replace(tmp, resolved)
        return resolved


def resolve_path(path: Optional[str] = None) -> str:
    """按 显式参数、环境变量、当前目录 的顺序解析配置路径。"""
    if path:
        return os.path.expanduser(path)
    env = os.environ.get(ENV_CONFIG)
    if env:
        return os.path.expanduser(env)
    return os.path.abspath("config.json")
