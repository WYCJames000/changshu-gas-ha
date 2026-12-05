"""快照、实体状态报文与本地缓存。

快照是"本次取数算出来的事实"，与 MQTT 连接解耦：
Dry-run 只打印快照，正式运行才把它变成报文发出去。
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional, Tuple

from .discovery import DEFAULT_PREFIX, discovery_messages

Message = Tuple[str, str, bool]

CACHE_VERSION = 1


@dataclass
class Snapshot:
    balance: float
    total: float
    year_total: float
    daily: Dict[str, float] = field(default_factory=dict)
    generated_at: str = ""

    # ---------- 派生口径 ----------
    def last_settled_day(self, today: Optional[date] = None) -> Optional[str]:
        today = today or date.today()
        days = sorted(day for day in self.daily if day < today.isoformat())
        return days[-1] if days else None

    def yesterday(self, today: Optional[date] = None) -> Tuple[Optional[str], float]:
        day = self.last_settled_day(today)
        return (day, self.daily.get(day, 0.0)) if day else (None, 0.0)

    def month_used(self, month: Optional[str] = None) -> float:
        month = month or date.today().strftime("%Y-%m")
        return round(sum(v for d, v in self.daily.items() if d.startswith(month)), 3)

    def history(self, limit: int = 70) -> List[Dict]:
        days = sorted(self.daily.items())[-limit:]
        return [{"d": d, "v": round(v, 3)} for d, v in days]


def build_snapshot(
    balance: float,
    total: float,
    year_total: float,
    daily: Dict[str, float],
    now: Optional[datetime] = None,
) -> Snapshot:
    now = now or datetime.now()
    return Snapshot(
        balance=round(float(balance), 2),
        total=round(float(total), 2),
        year_total=round(float(year_total), 2),
        daily={k: round(float(v), 3) for k, v in (daily or {}).items()},
        generated_at=now.strftime("%Y-%m-%d %H:%M:%S"),
    )


def state_messages(
    snapshot: Snapshot,
    prefix: str = DEFAULT_PREFIX,
    stale: bool = False,
    last_ok: str = "",
    today: Optional[date] = None,
) -> List[Message]:
    today = today or date.today()
    day, value = snapshot.yesterday(today)
    month = today.strftime("%Y-%m")
    attributes = {
        "last_date": day,
        "year_total": snapshot.year_total,
        "daily_history": snapshot.history(),
        "generated_at": snapshot.generated_at,
        "last_ok": last_ok or snapshot.generated_at,
        "stale": bool(stale),
    }
    return [
        ("%s/status" % prefix, "online", True),
        ("%s/balance/state" % prefix, "%.2f" % snapshot.balance, True),
        ("%s/yesterday/state" % prefix, "%.2f" % value, True),
        ("%s/month/state" % prefix, "%.2f" % snapshot.month_used(month), True),
        ("%s/total/state" % prefix, "%.2f" % snapshot.total, True),
        ("%s/yesterday/attrs" % prefix, json.dumps(attributes, ensure_ascii=False), True),
    ]


def all_messages(
    snapshot: Snapshot,
    prefix: str = DEFAULT_PREFIX,
    stale: bool = False,
    last_ok: str = "",
    today: Optional[date] = None,
) -> List[Message]:
    return discovery_messages(prefix) + state_messages(snapshot, prefix, stale, last_ok, today)


def offline_messages(prefix: str = DEFAULT_PREFIX) -> List[Message]:
    return [("%s/status" % prefix, "offline", True)]


# ---------- 缓存 ----------
def save_cache(path: str, snapshot: Snapshot) -> None:
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    payload = {"version": CACHE_VERSION, "snapshot": asdict(snapshot)}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    os.replace(tmp, path)


def load_cache(path: str) -> Optional[Snapshot]:
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or payload.get("version") != CACHE_VERSION:
        return None
    data = payload.get("snapshot") or {}
    try:
        return Snapshot(
            balance=float(data.get("balance") or 0),
            total=float(data.get("total") or 0),
            year_total=float(data.get("year_total") or 0),
            daily={str(k): float(v) for k, v in (data.get("daily") or {}).items()},
            generated_at=str(data.get("generated_at") or ""),
        )
    except (TypeError, ValueError):
        return None


def month_bounds(today: Optional[date] = None) -> Tuple[str, str]:
    """返回 (本月, 上月)，格式 YYYY-MM。"""
    today = today or date.today()
    first = today.replace(day=1)
    previous = (first - timedelta(days=1))
    return today.strftime("%Y-%m"), previous.strftime("%Y-%m")
