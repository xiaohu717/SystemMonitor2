# 系统更新监控平台（SystemMonitor）

SystemMonitor 是一套用于监控服务器部署目录文件变化的 Web 平台，支持：

- 服务器、业务系统和部署路径管理
- 每台服务器一个共享检测代理，多个业务系统分别检测
- 文件新增、修改、删除识别
- 文件 SHA256 和部署整体指纹
- 基线、变更会话、稳定判定
- 批准的变更和未授权变更告警
- Email / Microsoft Teams 通知记录
- 中文、English、हिन्दी 三种界面语言
- 本机简单模式，无需 SSH/WinRM
- Windows 当前用户模式安装，无需管理员权限

## 技术栈

| 层次 | 实现 |
| --- | --- |
| 前端 | React 18 + Vite 6 + TypeScript + Recharts |
| 后端 | Flask 3 + Flask-SQLAlchemy + python-dotenv |
| 数据库 | Greenplum Database（兼容 6.x / 7.x），Master 默认端口 5432 |
| 检测代理 | Python 3.8+ 标准库 |
| Windows API 服务 | Waitress |
| Linux API 服务 | Gunicorn |
| Web 服务 | IIS / Nginx |
| 安全 | 凭证与 Agent 令牌 Fernet 加密，令牌 SHA-256 哈希 |

## 目录结构

```text
SystemMonitor/
├─ backend/                 Flask API、SQLAlchemy 模型、分析服务
│  ├─ app/
│  ├─ app.py                本机启动入口
│  ├─ wsgi.py               Gunicorn / Waitress 入口
│  ├─ config.py             读取 .env 和环境变量
│  ├─ .env                  当前环境数据库和运行配置
│  ├─ requirements.txt
│  └─ tests/
├─ frontend/                React + Vite 前端
├─ agent/                   检测代理和 Windows/Linux 安装脚本
├─ deploy/native/           Windows/Linux 原生部署配置
├─ .env.example             环境变量模板
├─ README.md
└─ 部署与功能逻辑说明.md
```

# 一、环境要求

| 组件 | 要求 |
| --- | --- |
| 操作系统 | Windows 10/11、Windows Server、Linux |
| Python | 3.10+，检测代理最低 Python 3.8 |
| Node.js | 18+ 或 20 LTS+，仅构建和开发前端时需要 |
| Greenplum | 已安装并运行的 Greenplum 集群，应用连接 Greenplum Master |

项目运行不依赖任何虚拟化或容器平台。Greenplum 集群可以部署在独立 Linux 服务器上，Windows/Linux 应用服务器只需能够访问 Greenplum Master 的 5432 端口。

# 二、Greenplum 数据库准备

Greenplum 通常部署在独立 Linux 集群中，应用服务器只连接 Greenplum Master，不需要连接 Segment 节点。

假设 Greenplum Master：

```text
Host     : 10.20.1.50
Port     : 5432
Admin    : gpadmin
Database : systemmonitor
```

## 1. 登录 Greenplum Master

在已安装 psql 客户端的电脑或应用服务器执行：

```bash
psql -h 10.20.1.50 -p 5432 -U gpadmin -d postgres
```

## 2. 创建应用用户和数据库

在 Greenplum Master 的 psql 中执行：

```sql
CREATE ROLE systemmonitor LOGIN PASSWORD 'ChangeThisStrongPassword';
CREATE DATABASE systemmonitor OWNER systemmonitor;
```

验证应用用户连接：

```bash
psql -h 10.20.1.50 -p 5432 -U systemmonitor -d systemmonitor
```

## 3. 网络访问

需要确认：

- 应用服务器可以访问 Greenplum Master 的 `5432` 端口；
- Greenplum Master 的 `pg_hba.conf` 允许应用服务器网段访问；
- 如果修改了 `pg_hba.conf`，在 Master 上执行 `gpstop -u` 重新加载配置；
- 应用只需访问 Master，不需要访问各个 Segment。

## 4. Greenplum 启停命令

在 Greenplum Master 上以 `gpadmin` 用户执行：

```bash
gpstart
gpstop
```

查看集群状态：

```bash
gpstate
```

## 5. 本项目 Greenplum 表结构说明

- 所有表使用主键 `id` 作为默认哈希分布键；
- Greenplum 不强制执行业务外键约束，关联完整性由应用层维护；
- Greenplum 的 UNIQUE 约束必须包含分布键，因此本项目通过 API 层保证业务唯一性，并在数据库中使用普通索引；
- 外键语法保留用于结构说明，但不能依赖数据库层进行跨 Segment 级联删除；
- 项目初始化使用 SQLAlchemy `db.create_all()` 创建表。

# 三、后端安装与启动

## 1. 进入后端目录

```powershell
cd D:\APMonitor\backend
```

本机开发路径示例：

```powershell
cd E:\project\python\SystemMonitor\backend
```

## 2. 创建虚拟环境

```powershell
python -m venv .venv
```

## 3. 激活虚拟环境

```powershell
.\.venv\Scripts\Activate.ps1
```

如果 PowerShell 不允许执行激活脚本，可以直接使用虚拟环境中的 Python：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## 4. 安装依赖

如果已经激活虚拟环境：

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` 包含 Flask、Flask-SQLAlchemy、psycopg2-binary、python-dotenv、cryptography、requests、paramiko、pywinrm、Gunicorn、Waitress 等运行依赖。

## 5. 配置数据库连接

配置文件位置：

```text
backend\.env
```

数据库连接由 `DATABASE_URL` 控制。Greenplum 使用 PostgreSQL 协议，因此 SQLAlchemy 驱动前缀保持 `postgresql+psycopg2`：

```dotenv
DATABASE_URL=postgresql+psycopg2://systemmonitor:ChangeThisStrongPassword@10.20.1.50:5432/systemmonitor
```

修改后停止并重新启动后端即可生效，不需要修改代码。

程序配置加载优先级：

```text
系统环境变量 > backend/.env > 项目根目录/.env > config.py 默认值
```

## 6. 初始化数据库

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py init-db
```

该命令会：

- 创建数据库表；
- 写入 Java、Python、Node.js、C、C++、C# 默认开发语言规则。

可选写入演示数据，仅用于测试环境：

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py seed-demo
```

重置演示数据：

```powershell
.\.venv\Scripts\python.exe -m flask --app run.py seed-demo --reset
```

> `seed-demo --reset` 会清空现有业务数据，生产环境禁止使用。

## 7. 启动 Flask 开发服务

```powershell
python app.py
```

正常输出：

```text
Running on http://127.0.0.1:5000
```

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:5000/api/health
```

# 四、前端安装与运行

新开一个 PowerShell 终端：

```powershell
cd E:\project\python\SystemMonitor\frontend
npm install
npm run dev
```

访问：

```text
http://127.0.0.1:5173
```

Vite 会把 `/api` 请求代理到：

```text
http://127.0.0.1:5000
```

生产构建：

```powershell
npm ci
npm run build
```

构建产物位于：

```text
frontend\dist
```

# 五、Windows 生产部署

## 1. 构建前端

```powershell
cd D:\APMonitor\frontend
npm ci
npm run build
```

## 2. 使用 Waitress 启动后端

```powershell
cd D:\APMonitor
powershell -ExecutionPolicy Bypass -File deploy\native\run-waitress.ps1
```

也可以直接运行：

```powershell
cd D:\APMonitor\backend
.\.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:5000 --threads=8 wsgi:app
```

## 3. 托管前端

推荐使用 IIS 或本机 Nginx：

- 前端静态目录指向 `D:\APMonitor\frontend\dist`
- `/api/` 反向代理到 `http://127.0.0.1:5000`
- 配置 HTTPS 和访问控制

测试环境也可以设置：

```dotenv
SERVE_FRONTEND=true
```

然后由 Flask / Waitress 直接托管 `frontend/dist`。

# 六、Linux 生产部署

## 1. 部署目录

```text
/opt/systemmonitor
```

## 2. 后端环境

```bash
cd /opt/systemmonitor/backend
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
```

## 3. 配置 `.env`

```bash
cd /opt/systemmonitor/backend
cp .env.example .env
nano .env
```

至少修改：

- `DATABASE_URL`
- `SECRET_KEY`
- `CREDENTIAL_ENCRYPTION_KEY`
- `PUBLIC_BASE_URL`
- `CORS_ORIGINS`

生成 Fernet 密钥：

```bash
.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## 4. 初始化数据库

```bash
.venv/bin/python -m flask --app run.py init-db
```

## 5. 构建前端

```bash
cd /opt/systemmonitor/frontend
npm ci
npm run build
```

## 6. 配置 Gunicorn

```bash
sudo cp /opt/systemmonitor/deploy/native/systemmonitor.service /etc/systemd/system/systemmonitor.service
sudo systemctl daemon-reload
sudo systemctl enable --now systemmonitor
sudo systemctl status systemmonitor
```

## 7. 配置 Nginx

```bash
sudo cp /opt/systemmonitor/deploy/native/nginx-systemmonitor.conf /etc/nginx/sites-available/systemmonitor.conf
sudo ln -s /etc/nginx/sites-available/systemmonitor.conf /etc/nginx/sites-enabled/systemmonitor.conf
sudo nginx -t
sudo systemctl reload nginx
```

# 七、常用环境变量

完整模板位于：

```text
backend\.env
deploy\native\backend.env.example
.env.example
```

| 变量 | 说明 |
| --- | --- |
| `DATABASE_URL` | Greenplum 连接串，使用 `postgresql+psycopg2://` 驱动前缀 |
| `SECRET_KEY` | Flask 密钥，应使用长随机字符串 |
| `CREDENTIAL_ENCRYPTION_KEY` | 服务器凭证和 Agent 令牌加密密钥 |
| `PUBLIC_BASE_URL` | 远程 Agent 访问平台的公网地址 |
| `LOCAL_AGENT_BASE_URL` | 本机 Agent 使用的回环地址，例如 `http://127.0.0.1:5000` |
| `CORS_ORIGINS` | 允许访问 API 的前端地址 |
| `HOST` | 后端监听地址 |
| `PORT` | 后端监听端口，默认 5000 |
| `SERVE_FRONTEND` | `true` 时由 Flask 托管 `frontend/dist` |
| `FLASK_DEBUG` | 生产环境必须为 `false` |
| `AGENT_LATEST_VERSION` | 当前 Agent 版本，默认 `1.1.3` |
| `AGENT_HEARTBEAT_INTERVAL_SECONDS` | Agent 心跳与配置轮询周期，默认 30 秒 |
| `SMTP_*` | Email 通知配置 |
| `ALERT_EMAIL_RECIPIENTS` | 告警收件人 |
| `TEAMS_WEBHOOK_URL` | Microsoft Teams Webhook |

Email 示例：

```dotenv
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=alert@example.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=alert@example.com
SMTP_USE_TLS=true
SMTP_USE_SSL=false
ALERT_EMAIL_RECIPIENTS=ops@example.com,security@example.com
```

Microsoft Teams 示例：

```dotenv
TEAMS_WEBHOOK_URL=https://your-tenant.webhook.office.com/webhookb2/...
```

# 八、检测代理部署

## 共享 Agent 模式

同一台服务器上只需要安装一个检测代理，该 Agent 会读取服务器下全部业务系统的配置并分别检测。

## 免配置安装包

在“部署检测程序”弹窗的“在目标服务器执行安装命令”区域，可以点击 **下载安装包**。

压缩包已经包含：

- 当前服务器对应的 `config.json`（已写入服务端地址和 Agent 令牌）
- `systemmonitor_agent.py`
- Windows 安装脚本和 `install.cmd`
- Linux 安装脚本
- 使用说明

Windows 解压后双击 `install.cmd`，Linux 解压后执行 `bash install_linux.sh`，不需要手动填写地址或令牌。

## 本机简单模式

本机测试时，在“服务器管理”选择：

```text
连接方式：本机简单模式（Local）
IP 地址：127.0.0.1
```

特点：

- 不需要 SSH、WinRM、端口、用户名或密码
- 安装地址固定使用 `http://127.0.0.1:<后端端口>`
- Agent 访问回环地址时强制绕过公司系统代理
- 安装到 `%LOCALAPPDATA%\SystemMonitor`
- 不需要管理员权限
- 通过当前用户启动目录实现登录自启动

运行日志：

```text
%LOCALAPPDATA%\SystemMonitor\agent.log
```

## Windows 安装模式

Windows 安装脚本默认使用当前用户模式，不需要管理员权限：

```text
安装目录：%LOCALAPPDATA%\SystemMonitor
配置目录：%LOCALAPPDATA%\SystemMonitor\config.json
启动目录：%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
```

只有显式使用 `-SystemMode` 并且当前用户具备管理员权限时，才会安装到 `C:\ProgramData\SystemMonitor` 并注册系统级计划任务。没有管理员权限时会自动切换到当前用户模式。

## 手工运行 Agent

```powershell
# 单次检测
python agent\systemmonitor_agent.py `
  --server-url http://127.0.0.1:5000 `
  --token smk_xxxxxxxxx `
  --once

# 常驻运行
python agent\systemmonitor_agent.py `
  --server-url http://127.0.0.1:5000 `
  --token smk_xxxxxxxxx `
  --daemon
```

# 九、核心检测流程

```text
Agent 读取本地 server_url 和 token
        ↓
调用 /api/agent/config 获取服务器下所有系统规则
        ↓
按每个系统自己的部署路径、包含规则和排除规则分别扫描
        ↓
计算文件大小、修改时间和 SHA256
        ↓
调用 /api/agent/scan 上报文件清单
        ↓
Flask 对比上一次成功快照
        ↓
写入 Greenplum 并生成变更会话、告警和通知
```

## Greenplum 主要表

| 表 | 作用 |
| --- | --- |
| `servers` | 服务器信息、连接方式和加密凭证 |
| `server_agents` | 服务器级共享 Agent 令牌、版本和心跳 |
| `monitored_systems` | 业务系统、部署路径和最新指纹 |
| `language_rules` | 默认及自定义开发语言规则模板 |
| `monitor_rules` | 每个系统独立的监控规则 |
| `scans` | 每次检测的汇总记录 |
| `scan_files` | 每次成功检测的完整文件元数据快照 |
| `change_sessions` | 文件变化会话 |
| `change_events` | 每个文件的新增、修改、删除证据 |
| `approved_changes` | 已批准变更 |
| `alerts` | 未授权、待确认和检测失败告警 |
| `notifications` | Email / Teams 通知记录 |

## 规则热更新

服务端把 `monitor_rules.updated_at` 作为 `config_version` 返回给 Agent。规则修改后：

1. Agent 在下一个配置轮询周期发现版本变化；
2. 立即使用最新包含规则、排除规则和检测间隔；
3. 不需要重启 Agent 或系统服务。

## 失败保护

部署路径不存在、没有读取权限或目录扫描不完整时：

- 记录一条 `scans.status = failed`；
- 不覆盖历史成功基线；
- 不把临时不可访问误判成全部文件删除；
- 创建检测失败告警。

# 十、自动化测试

后端测试：

```powershell
cd E:\project\python\SystemMonitor\backend
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

前端类型检查和构建：

```powershell
cd E:\project\python\SystemMonitor\frontend
npm run build
```

# 十一、Greenplum 备份与恢复

生产环境建议在 Greenplum Master 上使用 `gpbackup` / `gprestore`。

备份示例：

```bash
gpbackup --dbname systemmonitor --backup-dir /backup/gpbackup
```

查看备份：

```bash
gpbackup --list-backup --backup-dir /backup/gpbackup
```

恢复示例：

```bash
gprestore --timestamp <备份时间戳> --backup-dir /backup/gpbackup --create-db
```

具体备份目录和保留策略按公司 Greenplum 运维规范执行。

# 十二、安全说明

- 数据库不保存文件正文，只保存元数据、SHA256 和差异证据。
- SSH/WinRM 密码和私钥使用 Fernet 加密后入库。
- Agent 使用 `X-Agent-Token` 认证，服务端只保存令牌哈希和加密副本。
- `CREDENTIAL_ENCRYPTION_KEY` 必须长期保存；更换后既有加密凭证无法解密。
- 线上建议通过 IIS、Nginx、企业 SSO、VPN 或网关限制页面访问。
- 线上必须使用可信 HTTPS 证书。
- 每次成功检测都会新增 `scan_files` 快照，长期运行需规划历史数据清理或归档。
