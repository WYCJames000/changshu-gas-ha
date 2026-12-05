# 部署说明

本项目是「一次运行、一次退出」的命令行程序，由 systemd timer 调度，
不需要常驻进程，也不需要安装 Home Assistant 自定义集成。

## 1. 准备

- Linux 主机（NAS、树莓派、小主机均可），Python 3.10+
- 一个 MQTT Broker，并已在 Home Assistant 中配置 MQTT 集成
- 家庭宽带网络（平台按出口 IP 拦截，云服务器通常 403）

## 2. 放置代码

```bash
sudo mkdir -p /opt/gas-cs
sudo chown "$USER" /opt/gas-cs
git clone https://github.com/WYCJames000/changshu-gas-ha.git /opt/gas-cs
cd /opt/gas-cs
cp config.example.json config.json
chmod 600 config.json
```

不需要 `pip install`：运行时只用标准库。若想让命令进入 PATH，可以可选地执行
`python3 -m pip install -e .`，安装后得到 `gas-cs` 与 `gas-auth` 两个入口。

## 3. 填写配置

按 `docs/api-notes.md` 的说明，从抓包结果里取得 `token`、`user_no`、`meter_no`，
填入 `config.json`。不要提交这个文件（已在 .gitignore 中）。

## 4. 自检

```bash
PYTHONPATH=/opt/gas-cs/src python3 -m gas_cs.cli --config /opt/gas-cs/config.json --dry-run
```

输出应为一段 JSON，包含 `balance`、`total`、`yesterday`、`month`。把数字与微信页面上的值对一遍。
自检不会连接 MQTT。

## 5. 首次发布

```bash
PYTHONPATH=/opt/gas-cs/src python3 -m gas_cs.cli --config /opt/gas-cs/config.json
```

日志出现 `ok balance=...` 即成功。打开 Home Assistant 的
**设置 → 设备与服务 → MQTT**，应能看到「常熟天然气」设备与四个实体。

## 6. 定时运行

```bash
mkdir -p ~/.config/systemd/user
sed "s#%h/gas-cs#/opt/gas-cs#g" deploy/gas-cs.service > ~/.config/systemd/user/gas-cs.service
cp deploy/gas-cs.timer ~/.config/systemd/user/gas-cs.timer
systemctl --user daemon-reload
systemctl --user enable --now gas-cs.timer
loginctl enable-linger "$USER"    # 未登录时也按时运行
```

查看状态：

```bash
systemctl --user list-timers gas-cs.timer
journalctl --user -u gas-cs.service -n 50 --no-pager
tail -n 20 /opt/gas-cs/logs/poll.log
```

定时器默认每 3 小时一次，并带 0–300 秒随机延迟。

## 7. 重新授权（token 过期）

token 约 1 小时失效，SESSION 失效后需要人工重新授权一次。三种通道任选：

1. **离线解析页**（推荐，凭据不离开浏览器）：直接双击打开 `web/index.html`，
   粘贴微营业厅地址或 HAR，解析出 token 后手动更新 `config.json`。
2. **局域网回传服务**：运行 `gas-auth`，手机在同一内网打开表单页提交地址，
   校验通过后自动写配置并立即发布一轮数据。
3. **粘贴到聊天工具**：方便，但凭据会进入对话与模型上下文，仅建议临时排查时使用。

局域网服务这样启动：

```bash
PYTHONPATH=/opt/gas-cs/src python3 -m gas_cs.auth --host 0.0.0.0 --port 8710 \
  --config /opt/gas-cs/config.json --web-dir /opt/gas-cs/web
```

默认只监听 `127.0.0.1`；要让手机访问才改成 `0.0.0.0`。**不要**把它直接暴露到公网；
确需公网访问请参考 `deploy/nginx-gas-auth.conf.example` 加 Basic Auth。

## 8. 安全检查清单

- [ ] `config.json` 权限为 `600`，且没有进入版本库
- [ ] MQTT Broker 未暴露公网；如暴露已启用 TLS 与认证
- [ ] 回传服务只监听内网地址，或已加额外认证
- [ ] 日志与截图中不含 token、SESSION、表号
- [ ] 定时任务频率合理（默认 3 小时）

## 9. 升级

```bash
cd /opt/gas-cs && git pull
systemctl --user restart gas-cs.timer   # 单元文件有改动时才需要
```

配置字段向后兼容；新增字段会有默认值。
