# 接口观察记录

> 本文记录的是**非公开接口**的实测行为，没有官方文档与稳定性承诺，随时可能变更。
> 平台属于 ESLink 易联云，常熟天然气「微营业厅」是其定制前端。

## 1. 鉴权模型

| 环节 | 事实 |
| --- | --- |
| 入口 | 微信公众号菜单进入「微营业厅」，H5 地址形如 `http://cloudselfhelp-mobile.eslink.cc/#/index?token=...&opid=...` |
| 凭据 | URL 中的 `token`，32 位十六进制 |
| 有效期 | 约 1 小时；过期后平台返回 **HTTP 200 但响应体为空** |
| 续期 | 没有 refresh 接口。token 失效只能重新走一次微信 OAuth，即由人再次打开授权链接 |
| 会话 | 用 token 调 `/cloudselfhelp/login`，通过 `Set-Cookie: SESSION=...` 换一枚会话 Cookie，存活时间明显长于 token |
| 自动登录 | **不可能**。OAuth code 只能由微信客户端产生，服务端无法凭空取得 |
| 其他登录方式 | 前端与脚本中未见短信验证码或手机号登录接口；账户绑定关系在公众号侧 |

因此轮询器采用「会话优先、token 兜底」：平时带 SESSION 取数；SESSION 失效时用 token 重新兑换；
token 也失效时任务失败，等待人工重新授权（见 README 的三条回传通道）。

## 2. 公共约定

请求均为 `POST` + `application/x-www-form-urlencoded`，并带一组浏览器头：

```text
User-Agent: <微信内置浏览器 UA>
Content-Type: application/x-www-form-urlencoded; charset=UTF-8
X-Requested-With: XMLHttpRequest
oAuthType: AUTH_MOBILE
Origin: https://cloudselfhelp-mobile.eslink.cc
Referer: https://cloudselfhelp-mobile.eslink.cc/
```

响应统一包一层：

```json
{ "responseCode": "100000", "result": { } }
```

- `responseCode` 为 `100000` 表示成功，其余为失败（例如 `900000` 表示 token 无效）。
- `result` 的结构随端点而异；空响应体按凭据过期处理。

## 3. 用到的端点

### 3.1 兑换会话

```http
POST /cloudselfhelp/login
header: token: <32 位 token>
body: token=
```

成功时返回 `responseCode=100000` 与 `SESSION` Cookie。

### 3.2 余额

```http
POST /utility/personalCenter/getPaymentInfo
body: meterType=<表类型>&userNo=<用户号>&meterNo=<表号>
```

`result.money` 为账户余额（元）。这也是校验新 token 是否有效的最轻量请求，授权服务用它做前置校验。

### 3.3 区间累计用量

```http
POST /fee/total/commonParams
body: typeId=<表类型>&userNo=<表号>&start=YYYY-MM-DD 00:00:00&end=YYYY-MM-DD 23:59:59
```

`result.totalGas` 为区间累计用量（m³）。

> 注意：这个端点的 `userNo` 实际接收的是**表号**，与其它端点相反。这属于平台侧的既有行为，
> 本项目的 `get_total()` 沿用它，并在代码里注释说明。

### 3.4 按日 / 按月用量

```http
POST /fee/chart/iotBarChart
body: userNo=<用户号>&meterNo=<表号>&type=month|year&meterType=<表类型>
      &startTime=&endTime=&time=YYYY-MM 或 YYYY
```

`result.usageDetail[]` 每项包含：

| 字段 | 含义 |
| --- | --- |
| `readingTime` | 日期或月份，例如 `2026-12-04` 或 `2026-12-04 00:00:00` |
| `cycleTotalVolume` | 该日/该月**用量**（m³）——本项目只信这个字段 |
| `cycleTotalValues` | 该日/该月**金额**（元），不要当用量使用 |

12 个月的 `cycleTotalVolume` 之和与该年 `totalGas` 一致（已在真实账户上核对）。

## 4. 网络与风控

- 平台按**出口 IP** 拦截：云服务器、公司网络、代理环境常见 `403`，响应体为 `policy_default_denied`。
  这与代码无关，换到家庭宽带即可。
- 燃气数据每天才变化一次，分钟级轮询既无收益又容易触发风控；本项目默认 3 小时一次。
- 失败时不要暴力重试：本项目对 403 直接放弃本轮，不再连续打接口。

## 5. 已知不稳定点

- 空响应体与「当天无数据」都可能是正常现象，需要结合 `responseCode` 与历史判断。
- 账期不一定是自然月：有的公司按抄表日结算，跨月账单与自然月统计会不一致。
  本项目按「已结算日」聚合，并在文档中写明口径。
- 接口字段命名混用 `userNo` / `meterNo`，适配时以实测为准。
