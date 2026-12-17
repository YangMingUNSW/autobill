# 收信监测、加密备份与汇率修订

## 两轮无成功与恢复

本地 `health.sqlite` 按任务记录连续失败次数、最近检查和成功时间（UTC）。收信以完成获取和导入为准，空邮箱算成功。第二次连续失败写一条 `health mail down`，继续失败不重复，首次成功写 `health mail recovered`。第二轮遇到邮箱异常时也使用已有邮件提醒队列。SMTP 同时故障时可能无法送达。手动运行也计入本地状态，`--no-send` 不发心跳。

整机离线时只有独立监测端能发现漏报。默认不发心跳。管理员确认监测方、收件渠道和数据边界后，在另一台可信机器或获批的监测服务上创建两个独立的 HTTPS 检查，在各自进程的私密环境中注入 URL，禁止写入仓库、日志或命令行。

| 环境变量 | 成功条件 | 示例间隔 | 无信号超时 |
| --- | --- | --- | --- |
| AUTOBILL_MAIL_HEARTBEAT_URL | 收信和导入完成 | 30 分钟 | 65 分钟 |
| AUTOBILL_DEPLOY_HEARTBEAT_URL | 更新器退出码为零，包括无变更 | 15 分钟 | 35 分钟 |

监测端应从预期启动时间开始计时，确保从未收到首个心跳也会报警。按两个周期加运行宽限设置超时，每个检查只在进入超时和恢复时各通知一次。选择独立于收信账户的通知渠道。上线前用独立测试检查和模拟收件端验证停止信号与恢复。两个检查同时超时也可能是出口网络故障。信号仅为成功时的空 POST，不跟随重定向。接收方仍可见源 IP、时间和检查地址。保护 URL 如同密钥。

部署检查需要单独接入。将审核过的 `src/autobill/health.py` 独立复制到受保护的主机路径，预建持久可写状态目录。在原有定时任务的锁内包裹现有更新命令，保留原来的分支、审核、CI 和回滚限制。以下仅为模板，不增加第二个更新任务。

```sh
rc=0
/path/to/existing-gated-updater || rc=$?
result=failed
if [ "$rc" -eq 0 ]; then result=ok; fi
python3 /opt/monitor/health.py /var/lib/monitor "$result" || echo 'health observer unavailable'
exit "$rc"
```

任何非零状态都会计入连续失败，包括更新器用非零状态表示等待 CI 的情况。连续两次失败输出 `health deploy down`，恢复输出 `health deploy recovered`。未接入时不会产生部署检查。

## 加密导出与恢复演练

升级后，`backup.enabled` 默认保留本地最近六份 gzip。仅同时显式设置 `backup.attach_database: true` 才随自动月报发送未加密的完整数据库。保护本地备份、临时目录和旧邮件。加密导出是独立命令，不自动上传或创建定时任务。

确认目标、权限、保留周期和密钥托管人后，在可信离线环境生成密钥。将密钥另存一份离线副本，并通过安全方式只读提供给执行进程。密钥丢失无法恢复。轮换后保留对应旧密钥。数据目录、密钥目录、异地挂载和本地恢复目录分开，禁止将密钥与备份一起同步。

```sh
umask 077
python -c 'from cryptography.fernet import Fernet; open("backup.key", "xb").write(Fernet.generate_key())'
```

以下命令在可访问 AutoBill 数据目录的环境执行。预先核实挂载来源和权限，使用专用空恢复目录。首次演练用合成库和模拟目标。只有确认异地副本可重新读取、还原并核对后才按保留策略清理旧副本。

```sh
set -eu
umask 077
mountpoint -q /mnt/offsite
archive=/mnt/offsite/$(date -u +%Y%m%dT%H%M%SZ).enc
autobill backup-encrypted "$archive" --key-file /run/secrets/backup.key
autobill backup-encrypted "$archive" --key-file /run/secrets/backup.key --restore-to /restore/verified.db
```

SQLite 在线备份压缩后用 Fernet 认证加密，文件可见创建时间和近似大小。导出检查解密内容及文件写回结果。恢复先验证认证、SQLite 完整性、外键和主表，再写新文件。不会覆盖已有目标。命令非零退出或中途终止时不要使用该次文件。需要足够的内存和私有临时磁盘存放完整副本。还原文件是明文，完成核验后妥善保护。实际切换前应停写并另存旧库及其 sidecar。配置和服务密钥需要独立恢复。

## 汇率快照与修订

按账单邮件日期和外币代码共享快照。首次生成报表（包括预览）可固定汇率，优先沿用已缓存的报价，记录实际报价日、来源和写入时间。配置估算没有市场报价日。后续联网成功或配置变化不会改写快照。旧库升级到 v9 后无法推断从未保存的历史估算。人民币无需快照。

缺率时保留原币明细，终端部分合计会标注缺失，依赖完整折算的汇总邮件等待重试。确认价格后先预览，再明确追加人工版本。

```sh
autobill fx-correct --day 2026-01-20 --currency USD --rate 7.00
autobill fx-correct --day 2026-01-20 --currency USD --rate 7.00 --apply
```

每单位外币折合人民币。修订影响该日该币种的全部账单及后续月报、年度回顾。再次修订可追加旧值，历史记录仍保留。不会自动重发已送达的报告。仅调整汇率不会改变交易摘要，如需更正已发送版本，核对后显式使用 `resend --cycle YYYY-MM` 或 `year-review --year YYYY --send`。
