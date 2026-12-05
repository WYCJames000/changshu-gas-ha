"""最小 MQTT 3.1.1 发布端（仅 CONNECT + PUBLISH + DISCONNECT）。

刻意不引入 paho-mqtt：本项目全部网络行为都用标准库表达，
部署节点不需要 pip install 任何第三方包。这里只实现发布所需的报文编码。
"""

from __future__ import annotations

import os
import socket
import struct
import time
from typing import Iterable, List, Sequence, Tuple

Message = Tuple[str, str, bool]  # (topic, payload, retain)


def encode_remaining_length(length: int) -> bytes:
    """MQTT 变长长度字段。"""
    if length < 0:
        raise ValueError("length 不能为负")
    out = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length:
            digit |= 0x80
        out.append(digit)
        if not length:
            return bytes(out)


def encode_string(value) -> bytes:
    raw = value.encode("utf-8") if isinstance(value, str) else bytes(value)
    return struct.pack("!H", len(raw)) + raw


def build_connect(client_id: str, username: str = "", password: str = "", keepalive: int = 60) -> bytes:
    flags = 0x02  # clean session
    if username:
        flags |= 0x80
    if password:
        flags |= 0x40
    payload = encode_string("MQTT") + bytes([4, flags]) + struct.pack("!H", keepalive)
    payload += encode_string(client_id)
    if username:
        payload += encode_string(username)
    if password:
        payload += encode_string(password)
    return bytes([0x10]) + encode_remaining_length(len(payload)) + payload


def build_publish(topic, payload: str, retain: bool = True) -> bytes:
    body = encode_string(topic) + (payload.encode("utf-8") if isinstance(payload, str) else bytes(payload))
    header = 0x30 | (0x01 if retain else 0x00)
    return bytes([header]) + encode_remaining_length(len(body)) + body


def build_disconnect() -> bytes:
    return b"\xe0\x00"


def make_client_id(prefix: str = "gas-cs") -> str:
    return "%s-%s" % (prefix, os.urandom(4).hex())


def publish(
    host: str,
    port: int,
    messages: Sequence[Message],
    username: str = "",
    password: str = "",
    connect=socket.create_connection,
    timeout: float = 15.0,
) -> None:
    """打开一个连接、发布若干保留消息、断开。失败抛 OSError 或 RuntimeError。"""
    sock = connect((host, int(port)), timeout=timeout)
    try:
        sock.sendall(build_connect(make_client_id(), username, password))
        ack = sock.recv(4)
        if len(ack) < 4 or ack[0] != 0x20:
            raise RuntimeError("MQTT CONNACK 异常：%r" % (ack,))
        if ack[3] != 0:
            raise RuntimeError("MQTT 连接被拒绝，返回码 %d" % ack[3])
        for topic, payload, retain in messages:
            sock.sendall(build_publish(topic, payload, retain))
        sock.sendall(build_disconnect())
        time.sleep(0.05)
    finally:
        sock.close()


def publish_many(config, messages: Iterable[Message], connect=socket.create_connection) -> None:
    """按 MqttConfig 发布一组消息。"""
    items: List[Message] = list(messages)
    if not items:
        return
    publish(
        config.host,
        config.port,
        items,
        username=config.username,
        password=config.password,
        connect=connect,
    )
