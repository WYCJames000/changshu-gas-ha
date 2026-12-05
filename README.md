> **AI 生成声明**：本仓库的代码、文档、测试与提交信息由 AI 辅助生成，可能存在错误、遗漏或过时内容。
> 项目仅供个人学习与家庭自动化参考，与常熟市天然气有限公司、ESLink 易联云均不存在隶属、合作或授权关系。
> 使用前请自行审查代码，并遵守相关服务条款与当地法律法规。
>
> **AI-Generated Content Notice**: The code, documentation, tests and commit messages in this repository were
> produced with AI assistance and may contain errors or outdated information. This is an unofficial personal
> project, not affiliated with or endorsed by Changshu Gas or ESLink. Review the code yourself and comply with
> the applicable terms of service.

# 常熟天然气用气量 → Home Assistant

<p align="center">
  <img src="docs/images/changshu-gas-mark.png" alt="常熟市天然气有限公司标志" height="56">
</p>

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Home Assistant](https://img.shields.io/badge/Home%20Assistant-MQTT%20Discovery-41BDF5?logo=homeassistant&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)
[![CI](https://github.com/WYCJames000/changshu-gas-ha/actions/workflows/ci.yml/badge.svg)](https://github.com/WYCJames000/changshu-gas-ha/actions/workflows/ci.yml)

把微信公众号「常熟市天然气有限公司」→「微营业厅」背后的用气数据，变成 Home Assistant 里可长期留存的传感器：
余额、昨日用气、本月用气、累计用气，并附带最近 70 天的逐日用量历史。

项目刻意保持**系统最小**：一个纯标准库 Python 程序 + 一个 MQTT Broker + Home Assistant 自带的 MQTT 集成，
不需要 HACS、不需要自定义集成、不需要浏览器自动化。

## 目录

- [为什么需要它](#为什么需要它)
- [特性](#特性)
- [工作原理](#工作原理)
- [使用前必读](#使用前必读)
- [凭据与隐私：为什么不把 token 粘给模型](#凭据与隐私为什么不把-token-粘给模型)
- [快速开始](#快速开始)
- [Home Assistant 实体](#home-assistant-实体)
- [重新授权（token 过期怎么办）](#重新授权token-过期怎么办)
- [部署为定时任务](#部署为定时任务)
- [配置项](#配置项)
- [故障排查](#故障排查)
- [安全与隐私](#安全与隐私)
- [已知限制](#已知限制)
- [与同类项目的关系](#与同类项目的关系)
- [目录结构](#目录结构)
- [开发与测试](#开发与测试)
- [免责声明](#免责声明)
- [License](#license)

## 为什么需要它

燃气公司的用量只在「微营业厅」H5 里展示，没有公开 API，也不提供导出。
想看趋势、想在能源面板里统计、想在没有打开微信时也知道昨天用了多少，就得自己把数据接出来。

同类需求已有开源方案，但多做成 Home Assistant 自定义集成（HACS），依赖 HA 内部 API，升级要跟着改；
本项目选择另一种形态：**独立进程取数 + MQTT 发布**，HA 侧零代码。

## 特性

- **零第三方依赖**：只用 Python 标准库。取数、MQTT 发布、日志轮转都在一个包里，部署节点不需要 `pip install`。
- **MQTT 自动发现**：自动创建「常熟天然气」设备与 4 个实体，不改 HA 的 YAML。
- **会话优先**：token（约 1 小时）先兑换成存活更久的 SESSION Cookie，平时用 SESSION 取数，失效再退回 token。
- **失败不撒谎**：取数失败时继续发布上一次成功快照并标记 `stale`；没有快照才把状态置为 `offline`。
- **可自检**：`--dry-run` 只取数并打印 JSON 摘要，不连接 MQTT，方便和微信页面上的数字对账。
- **凭据不出内网**：附带一个纯静态、**不联网**的离线解析页，token 只在你自己的浏览器内存里。
- **可测试**：网络与 MQTT 都通过可注入的传输层隔离，70 项单元测试全部离线运行。

## 工作原理

```mermaid
flowchart LR
    A["微信「微营业厅」"] -->|"人工抓一次 token"| B["gas-cs 轮询器"]
    B -->|"token 兑换 SESSION"| C["ESLink 平台接口"]
    C -->|"余额 / 累计 / 逐日用量"| B
    B -->|"MQTT Discovery + 状态（保留消息）"| D["MQTT Broker"]
    D --> E["Home Assistant"]
    B -->|"logs/poll.log"| F["本地日志"]
    G["web/index.html<br/>离线解析页"] -.->|"只在本机，不联网"| A
```

1. 你从微信「微营业厅」拿到一次授权凭据（token），填进配置。
2. 程序用 token 兑换 SESSION Cookie，再调用三个端点：余额、区间累计、按日用量。
3. 汇总成快照：余额、累计用量、昨日用量、本月用量、近 70 天历史。
4. 通过 MQTT 发布 Discovery 配置与状态；HA 自动出现设备与实体。
5. 由 systemd timer 每隔几小时跑一次；失败时按上一节的策略降级。

## 使用前必读

这三条不是本项目的偏好，而是平台约束，同类项目（如
[nksmiles/Qingdao_Taineng_Gas](https://github.com/nksmiles/Qingdao_Taineng_Gas)）的 README 也写明了同样的结论：

1. **不做自动登录。**
   微信 OAuth 的 `code` 只能由微信客户端产生，服务端无法凭用户名密码登录。
   因此本项目**不做自动登录**，需要你人工提供一次 token（约 1 小时有效）。
2. **只能在家庭宽带 / 家庭局域网内运行。**
   平台按**出口 IP** 拦截。实测云服务器、公司网络、代理环境一律返回 `403 policy_default_denied`，
   与代码无关。
3. **凭据会过期。**
   token 约 1 小时失效；SESSION 存活更久但也有期限。过期后需要重新授权一次，
   本项目提供了三条回传通道（见下文），不需要删配置重建。

> 如果这三点不满足你的场景，本项目无法绕过——任何声称能「全自动登录」的方案，都需要重新审视它到底在做什么。

## 凭据与隐私：为什么不把 token 粘给模型

token 等同于你燃气账户的登录凭据。把它复制进聊天窗口让 AI 帮忙解析，确实最省事，
但这枚凭据会离开你的设备，进入对话历史与模型上下文。

本项目因此提供三条通道，按「凭据经过哪里」排序：

| 通道 | 凭据经过哪里 | 适用场景 |
| --- | --- | --- |
| **离线解析页** `web/index.html` | 只在这台设备的浏览器内存中，**不发起任何网络请求** | 你希望凭据完全不离开自己的设备 |
| **局域网回传服务** `gas-auth` | 同一内网的 HTTP 请求，落到你自己的机器 | 手机在微信里重新授权后，需要把地址送回内网主机 |
| 粘贴到聊天工具 | 会进入聊天记录与模型上下文 | 仅临时排查接口问题，且你接受这枚凭据暴露在对话中 |

离线解析页是纯静态 HTML：没有 `fetch`、没有 `XHR`、没有外部字体或埋点，双击打开即可用。
它解析出 token、表号与用户号后生成一段 `config.json`，你复制回本机即可；关闭页面，凭据就没了。

这不是"多此一举"，而是把「想自动化」与「不想泄露凭据」这两件事同时成立：
自动化的部分交给程序，凭据的部分留在本地。

## 快速开始

### 1. 环境要求

- Python 3.10 及以上（只用标准库）
- 一个 MQTT Broker（例如 Mosquitto），并已在 Home Assistant 中配置 MQTT 集成
- 家庭宽带网络

### 2. 取得配置

在微信中打开「常熟市天然气有限公司」→「微营业厅」，用抓包工具（Reqable、Stream 等）导出 HAR，
或直接把页面地址复制出来。需要三项：

| 配置 | 来源 |
| --- | --- |
| `token` | 微营业厅地址中的 `token=` 参数（32 位十六进制） |
| `user_no` | 请求参数 `userNo`（用户号） |
| `meter_no` | 请求参数 `meterNo`（表号） |

> 你也可以完全跳过抓包：用仓库自带的 `web/index.html` 解析地址或 HAR，它会把这三项拆出来。
> HAR 文件包含可访问你账户的凭据，**不要上传、不要提交到 Git**。

### 3. 安装

```bash
git clone https://github.com/WYCJames000/changshu-gas-ha.git
cd changshu-gas-ha
cp config.example.json config.json
chmod 600 config.json
```

运行时不需要 `pip install`；若想让命令进入 PATH：

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

### 4. 自检

```bash
gas-cs --config config.json --dry-run
# 或者不安装：PYTHONPATH=src python3 -m gas_cs.cli --config config.json --dry-run
```

应输出类似：

```json
{
  "ok": true,
  "balance": 42.50,
  "total": 438.0,
  "year_total": 210.25,
  "last_date": "2026-12-04",
  "yesterday": 0.5,
  "month": 11.6,
  "days": 31,
  "generated_at": "2026-12-05 21:30:00"
}
```

把 `total`、`yesterday` 与微信页面上的数字对一遍，确认口径一致。

### 5. 首次发布

```bash
gas-cs --config config.json
```

成功后日志出现 `ok balance=...`，打开 Home Assistant 的 **设置 → 设备与服务 → MQTT**，
应能看到「常熟天然气」设备。

## Home Assistant 实体

| 实体 | 单位 | device_class | 说明 |
| --- | --- | --- | --- |
| 燃气余额 | CNY | monetary | 平台账户余额 |
| 昨日用气 | m³ | gas | 最后一个**已结算日**的用量；属性含 `daily_history`、`stale`、`last_ok` |
| 本月用气 | m³ | gas / total | 本月已结算日之和（自然月口径） |
| 累计用气 | m³ | gas / total_increasing | 从 2000-01-01 起的累计值，可接能源面板 |

昨日用气实体的属性示例：

```json
{
  "last_date": "2026-12-04",
  "year_total": 210.25,
  "daily_history": [{ "d": "2026-12-04", "v": 0.5 }],
  "generated_at": "2026-12-05 21:30:00",
  "last_ok": "2026-12-05 21:30:00",
  "stale": false
}
```

> 燃气数据按天结算，当日数据通常要在次日或更晚才出现，因此「昨日用气」取的是最后一个
> **早于今天**的日期，而不是机械地减一天。
>
> 若你的账户按抄表日结算（账期非自然月），请以平台账单为准；本项目只提供自然月视图，不臆造账期起止日。

## 重新授权（token 过期怎么办）

先判断是不是凭据问题：

```bash
tail -n 5 logs/poll.log     # 看到 empty body / 900000 / 403 分别对应不同原因
```

| 日志表现 | 含义 | 处理 |
| --- | --- | --- |
| `empty body` 或 `900000` | token / SESSION 过期 | 重新授权（下面三条通道任选） |
| `403` | 出口 IP 被拦 | 换到家庭宽带；不要反复重试 |
| `MQTT 连接被拒绝` | Broker 账号密码或端口不对 | 检查 `mqtt` 配置 |

**通道一：离线解析页（默认推荐）**

用浏览器打开 `web/index.html`，粘贴微营业厅地址或 HAR，点「解析」，
把生成的 `config.json` 片段里的 `token` 更新到本机配置文件。
全程不联网，凭据不离开浏览器。

**通道二：局域网回传服务**

```bash
gas-auth --host 0.0.0.0 --port 8710 --config config.json --web-dir web
```

手机与主机在同一内网时，打开 `http://<主机IP>:8710/`，粘贴地址提交。
校验通过才写配置并立即发布一轮数据；校验失败不改动任何文件。

**通道三：粘贴到聊天工具**

最省事，但凭据会进入对话与模型上下文。仅在你接受这一点、且只是临时排查时使用。

## 部署为定时任务

仓库提供 systemd **用户级**单元示例，见 `deploy/`：

```bash
mkdir -p ~/.config/systemd/user
cp deploy/gas-cs.service deploy/gas-cs.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now gas-cs.timer
loginctl enable-linger "$USER"   # 未登录时也按时运行
```

单元文件默认把代码放在 `%h/gas-cs`；路径不同请先修改 `WorkingDirectory` 与 `ExecStart`。
完整步骤与安全检查清单见 [docs/deployment.md](docs/deployment.md)。

查看状态：

```bash
systemctl --user list-timers gas-cs.timer
journalctl --user -u gas-cs.service -n 50 --no-pager
tail -f logs/poll.log
```

定时器默认每 **3 小时**一次，并带 0–300 秒随机延迟。燃气数据每天才变一次，没必要更频繁。

## 配置项

| 字段 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- |
| `token` | 是* | — | 微营业厅地址里的 32 位凭据，约 1 小时失效 |
| `session` | 否 | 空 | 由程序自动兑换并写回，也可手工填入 |
| `user_no` | 是 | — | 用户号 |
| `meter_no` | 是 | — | 表号 |
| `meter_type` | 否 | `17` | 平台表类型 |
| `base_url` | 否 | `https://cloudselfhelp-mobile.eslink.cc` | 平台地址 |
| `user_agent` | 否 | 微信内置浏览器 UA | 建议保持默认 |
| `mqtt.host` | 发布时是 | — | Broker 地址 |
| `mqtt.port` | 否 | `1883` | Broker 端口 |
| `mqtt.username` / `mqtt.password` | 否 | 空 | Broker 账号 |
| `mqtt.client_id_prefix` | 否 | `gas-cs` | 客户端 ID 前缀 |

\* `token` 与 `session` 至少提供一个。

也可以用环境变量 `GAS_CS_CONFIG` 指定配置文件路径，或用 `--config` 覆盖。

## 故障排查

| 现象 | 可能原因 | 处理 |
| --- | --- | --- |
| 空响应体 / `900000` | token 或 SESSION 过期 | 重新授权；频道见上一节 |
| `403 policy_default_denied` | 出口 IP 被拦（云服务器、公司网、代理） | 换家庭宽带，别重试 |
| 响应不是 JSON | 接口变更或返回了登录/维护页 | 开 issue 并附脱敏片段 |
| MQTT 返回码 4 / 5 | 用户名或密码错误 | 核对 `mqtt` 配置 |
| HA 中没有实体 | Discovery 未送达 | `mosquitto_sub -t 'homeassistant/sensor/gas_cs_+/config' -v` 检查 |
| 实体显示不可用 | 取数连续失败且无缓存 | 看 `logs/poll.log` 与 `journalctl` |
| 数字与微信不一致 | 账期/口径不同 | 用 `--dry-run` 对照 `last_date` 与页面账期 |
| 昨日用气不动 | 当天数据尚未结算 | 正常现象，等平台结算 |

更细的接口观察见 [docs/api-notes.md](docs/api-notes.md)。

## 安全与隐私

- `config.json` 含可访问账户的凭据，已加入 `.gitignore`，请保持 `600` 权限。
- 仓库、issue、截图、日志中都不要出现 token、SESSION、表号或完整 HAR。
- 日志只记录用量、时间与错误类型；token 只记前 6 位。
- 授权回传服务默认只监听 `127.0.0.1`。若暴露到公网，**必须**加认证，否则任何人都能覆盖你的凭据；
  示例见 `deploy/nginx-gas-auth.conf.example`。
- 本项目不会自动登录微信、不会绕过平台风控，也不建议提高请求频率。
- 安全问题请走私密报告（见 [SECURITY.md](SECURITY.md)），不要开公开 issue。

## 已知限制

- 接口是微信页面使用的**非公开接口**，没有官方文档与稳定性承诺，可能随时变更或失效。
- 不能自动登录：每次凭据过期都需要人工重新授权一次。
- 只能在家庭宽带内运行：平台按出口 IP 拦截。
- 「昨日用气」「本月用气」依赖平台按日结算，结算延迟由平台决定。
- 仅支持单个表号；多表需要多份配置或多套实例。
- 不含通知功能；如需失败告警，可在定时任务外接你自己的通知渠道。
- 只提供自然月视图；按抄表日结算的账期口径请以平台账单为准。

## 与同类项目的关系

参考项目：

- [nksmiles/Qingdao_Taineng_Gas](https://github.com/nksmiles/Qingdao_Taineng_Gas)（青岛泰能燃气，HACS 集成，同样对接 ESLink 易联云）
- [sunfang1cn/hass-hangzhou-ranqi](https://github.com/sunfang1cn/hass-hangzhou-ranqi)（杭州燃气，Apache-2.0）

**本项目不是 fork。** GitHub 的 fork 是平台层面的复制：与上游共享提交历史、页面显示
`forked from`。本项目从零实现，没有复制上述任何项目的代码，也没有它们的提交历史；
形态也不同（独立 Python 程序 + MQTT，而非 HA 自定义集成）。因此这里不显示 fork 关系，也不走 fork 流程。

许可证边界：

| 项目 | 许可证 | 对本项目的含义 |
| --- | --- | --- |
| Qingdao_Taineng_Gas | 仓库内**无 LICENSE 文件** | 默认「保留所有权利」，不能复制其代码；只能参考公开事实 |
| hass-hangzhou-ranqi | Apache-2.0 | 若复制其代码，需保留版权与许可声明，并以相同许可证分发衍生部分 |
| 本项目 | MIT | 独立实现，可自主选择许可证 |

本项目借鉴的只是「事实与约束」：同一平台需要人工抓一次凭据、只能在内网运行、按出口 IP 拦截、
接口都是微信 H5 背后的非公开端点。这些属于使用约束与接口行为，不是受版权保护的表达。
详细对照见 [docs/relationship.md](docs/relationship.md)。

## 目录结构

```text
changshu-gas-ha/
├── src/gas_cs/           # 采集器：配置、接口、MQTT、发现、快照、CLI、授权服务
├── web/                  # 静态页面：离线解析页、局域网回传页、OAuth 回跳页
├── tests/                # 离线单元测试与测试替身
├── deploy/               # systemd 单元与 nginx 反代示例
├── docs/                 # 接口观察、部署、设计、与同类项目的关系
├── dashboard/            # Lovelace 卡片示例
├── config.example.json   # 配置模板（不含真实凭据）
├── pyproject.toml
└── .github/              # CI 与 issue / PR 模板
```

## 开发与测试

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
python -m compileall -q src
```

测试全部离线：网络与 MQTT 都通过注入的假传输层模拟，不访问真实接口、不连接 Broker。

## 商标与图片来源

README 顶部的图形标记来自常熟市天然气有限公司官网 <https://www.cstrq.cn/>（`Resource/cn/images/top_logo.png`，
2026-12-05 获取），仅用于标识数据来源；裁切只去掉右侧文字，未改变图形与配色。

该标志与公司名称是权利人的商标/资产，**不随本仓库的 MIT 许可证授权**。本项目为个人非官方项目，
与常熟市天然气有限公司无隶属、合作或授权关系，请勿据此认为存在官方背书。来源与使用边界详见
[docs/images/README.md](docs/images/README.md)。

## 免责声明

本项目为个人自用的非官方工具，与常熟市天然气有限公司及 ESLink 易联云无任何关联。
作者不对数据准确性、服务可用性或因使用本项目造成的任何损失负责。
请遵守服务提供方的条款，合理控制请求频率；如果你不是该燃气账户持有人，请勿使用本项目查询他人数据。

## License

[MIT](LICENSE)
