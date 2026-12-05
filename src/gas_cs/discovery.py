"""Home Assistant MQTT Discovery 报文。

只负责生成报文，不负责发送：便于把报文与线上 Broker 分开测试。
"""

from __future__ import annotations

import json
from typing import Dict, List, Tuple

Message = Tuple[str, str, bool]

DEFAULT_PREFIX = "gas_cs"

DEVICE = {
    "identifiers": ["gas_cs"],
    "name": "常熟天然气",
    "manufacturer": "ESLink 易联云",
    "model": "微营业厅",
    "entry_type": "service",
}


def discovery_topic(unique_id: str) -> str:
    return "homeassistant/sensor/%s/config" % unique_id


def sensor_definitions() -> List[Dict]:
    """四个传感器的元数据。state_topic 由前缀自动拼接。"""
    return [
        {
            "key": "balance",
            "name": "燃气余额",
            "unit": "CNY",
            "device_class": "monetary",
            "state_class": None,
            "icon": "mdi:cash",
        },
        {
            "key": "yesterday",
            "name": "昨日用气",
            "unit": "m³",
            "device_class": "gas",
            "state_class": "measurement",
            "icon": "mdi:fire",
            "attributes": True,
        },
        {
            "key": "month",
            "name": "本月用气",
            "unit": "m³",
            "device_class": "gas",
            "state_class": "total",
            "icon": "mdi:calendar-month",
        },
        {
            "key": "total",
            "name": "累计用气",
            "unit": "m³",
            "device_class": "gas",
            "state_class": "total_increasing",
            "icon": "mdi:meter-gas",
        },
    ]


def discovery_messages(prefix: str = DEFAULT_PREFIX) -> List[Message]:
    messages: List[Message] = []
    for spec in sensor_definitions():
        unique_id = "%s_%s" % (prefix, spec["key"])
        payload: Dict = {
            "name": spec["name"],
            "unique_id": unique_id,
            "state_topic": "%s/%s/state" % (prefix, spec["key"]),
            "device": DEVICE,
            "availability_topic": "%s/status" % prefix,
            "payload_available": "online",
            "payload_not_available": "offline",
            "icon": spec["icon"],
            "unit_of_measurement": spec["unit"],
        }
        if spec.get("device_class"):
            payload["device_class"] = spec["device_class"]
        if spec.get("state_class"):
            payload["state_class"] = spec["state_class"]
        if spec.get("attributes"):
            payload["json_attributes_topic"] = "%s/%s/attrs" % (prefix, spec["key"])
        messages.append((discovery_topic(unique_id), json.dumps(payload, ensure_ascii=False), True))
    return messages
