# Changelog

本项目的所有重要变更都记录在此文件，格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.1.0] - 2026-12-05

### 说明

- 运行要求 Python 3.10 及以上（3.9 已于 2025-10 结束支持，CI 矩阵为 3.10 / 3.12）。

### 新增

- 首次公开发布：常熟天然气「微营业厅」用气数据 → MQTT → Home Assistant。
- `gas-cs`：纯标准库轮询器。支持 token 兑换 SESSION Cookie、会话优先取数、
  失败时回退 token、全失败时回退最近一次成功快照（标记 `stale`）。
- `gas-auth`：局域网授权回传服务，粘贴微营业厅地址或接收 OAuth 回跳，
  校验通过才写入配置，校验失败不改动任何文件。
- `web/index.html`：离线解析页，在浏览器本地从地址、HAR 或响应片段中提取
  token / opid / 表号，不上传、不联网。
- MQTT 自动发现：余额、昨日用气、本月用气、累计用气四个实体。
- `deploy/`：systemd 单元与 nginx 反代示例（另含 README 图标来源说明）；`docs/`：接口观察、部署与设计说明。
