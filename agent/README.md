# SystemMonitor 检测代理

检测代理只依赖 Python 3.8+ 标准库，不需要安装第三方包。

## 工作方式

1. 通过 `X-Agent-Token` 调用 `/api/agent/heartbeat` 上报版本与主机信息。
2. 调用 `/api/agent/config` 读取服务端为该业务系统配置的部署路径、包含/排除规则、检测间隔和启用状态。
3. 扫描目录、计算 SHA256，并将完整文件清单或失败信息提交至 `/api/agent/scan`。
4. 服务端保存每次检测快照并完成基线比对；代理本身不保存历史数据。
5. 访问 `127.0.0.1`、`localhost`、`::1` 时自动绕过公司系统代理，避免本机 Agent 显示离线。

## 快速运行

```bash
python systemmonitor_agent.py \
  --server-url http://127.0.0.1:5000 \
  --token smk_xxx \
  --once
```

常驻运行：

```bash
python systemmonitor_agent.py --server-url http://127.0.0.1:5000 --token smk_xxx --daemon
```

推荐直接使用前端“部署检测程序”弹窗中的 Linux / Windows 安装命令。Windows 安装默认使用当前用户模式和用户登录自启动，不需要管理员权限；只有显式指定 `-SystemMode` 且具有管理员权限时才使用系统级计划任务。