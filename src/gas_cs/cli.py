"""命令行入口：取一次数，发布到 MQTT，然后退出。

设计成"一次运行、一次退出"，交给 systemd timer 调度，
不需要常驻进程，也不需要在 HA 侧安装自定义集成。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from typing import Optional

from . import __version__
from .api import ApiError, EslinkClient
from .config import Config, ConfigError, resolve_path
from .logging_setup import configure
from .publish import (
    Snapshot,
    all_messages,
    build_snapshot,
    load_cache,
    month_bounds,
    offline_messages,
    save_cache,
)
from .mqtt import publish_many

CACHE_NAME = "last_good.json"


def collect(client: EslinkClient, today: Optional[date] = None) -> Snapshot:
    today = today or date.today()
    this_month, previous_month = month_bounds(today)
    balance = client.get_balance()
    total = client.get_total("2000-01-01", today.isoformat())
    year_total = client.get_total(today.strftime("%Y-01-01"), today.isoformat())
    daily = {}
    daily.update(client.get_daily(previous_month))
    daily.update(client.get_daily(this_month))
    return build_snapshot(balance, total, year_total, daily)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gas-cs", description="常熟天然气用量 → MQTT → Home Assistant")
    parser.add_argument("--config", help="配置文件路径（默认 ./config.json 或 $GAS_CS_CONFIG）")
    parser.add_argument("--dry-run", action="store_true", help="只取数并打印快照，不连接 MQTT")
    parser.add_argument("--quiet", action="store_true", help="只输出错误")
    parser.add_argument("--version", action="version", version="gas-cs %s" % __version__)
    return parser


def summary(snapshot: Snapshot) -> dict:
    day, value = snapshot.yesterday()
    return {
        "balance": snapshot.balance,
        "total": snapshot.total,
        "year_total": snapshot.year_total,
        "last_date": day,
        "yesterday": round(value, 3),
        "month": snapshot.month_used(),
        "days": len(snapshot.daily),
        "generated_at": snapshot.generated_at,
    }


def run(args) -> int:
    config_path = resolve_path(args.config)
    config = Config.load(config_path)
    log = configure("" if args.dry_run else "logs/poll.log")
    if args.quiet:
        log.setLevel("ERROR")

    def persist(updated: Config) -> None:
        try:
            updated.save(config_path)
        except OSError as exc:
            log.warning("会话写回配置失败：%s", exc)

    client = EslinkClient(config, on_session_change=persist)

    try:
        snapshot = collect(client)
    except (ApiError, OSError, ValueError) as exc:
        log.error("取数失败：%s", exc)
        cached = load_cache(CACHE_NAME)
        if cached is None:
            if not args.dry_run:
                try:
                    publish_many(config.mqtt, offline_messages())
                except OSError as mqtt_exc:
                    log.error("发布离线状态失败：%s", mqtt_exc)
            return 1
        log.warning("改用最近一次成功快照（%s），标记 stale", cached.generated_at)
        if args.dry_run:
            print(json.dumps({"ok": False, "stale": True, "cached": summary(cached)}, ensure_ascii=False, indent=2))
            return 1
        messages = all_messages(cached, stale=True, last_ok=cached.generated_at)
        publish_many(config.mqtt, messages)
        return 0

    save_cache(CACHE_NAME, snapshot)
    log.info(
        "ok balance=%.2f total=%.2f year=%.2f days=%d generated_at=%s",
        snapshot.balance,
        snapshot.total,
        snapshot.year_total,
        len(snapshot.daily),
        snapshot.generated_at,
    )

    if args.dry_run:
        print(json.dumps({"ok": True, **summary(snapshot)}, ensure_ascii=False, indent=2))
        return 0

    publish_many(config.mqtt, all_messages(snapshot, last_ok=snapshot.generated_at))
    log.info("published %d messages", len(all_messages(snapshot)))
    return 0


def main(argv: Optional[list] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except ConfigError as exc:
        print("配置错误：%s" % exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
