# 安全说明

## 本项目的威胁模型

本项目在本机保存一份可访问燃气账户的凭据（token / SESSION），并把用量数据发布到
你自建的 MQTT Broker。它**不是**面向公网的多用户服务。

## 部署时请务必

- `config.json` 使用 `chmod 600`，且已被 `.gitignore` 排除；不要提交、不要贴进聊天。
- MQTT Broker 不要暴露到公网；如必须，请启用 TLS 与账号密码。
- 授权回传服务默认只监听局域网。若通过反向代理暴露到公网，**必须**加一层认证
  （示例见 `deploy/nginx-gas-auth.conf.example`），否则任何人都能覆盖你的凭据。
- 日志只记录用量、时间与错误类型，不记录 token 与 SESSION 明文。

## 报告问题

如果你发现凭据泄露、越权写入或注入类问题，请**不要**开公开 issue，
直接通过仓库主页的邮箱联系维护者，或在 GitHub 上使用私密漏洞报告（Security → Report a vulnerability）。
请在报告中说明影响范围与复现步骤，勿附带真实账号数据。
