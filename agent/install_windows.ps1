param(
    [string]$ServerUrl = "",
    [string]$Token = "",
    [string]$ConfigFile = "",
    [string]$InstallDir = "",
    [switch]$LocalMode,
    [switch]$SystemMode
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

# 统一安装脚本及子进程的输出编码，避免 Windows PowerShell 默认代码页导致中文乱码。
$utf8Output = New-Object System.Text.UTF8Encoding($false)
try { [Console]::OutputEncoding = $utf8Output } catch { }
try { $OutputEncoding = $utf8Output } catch { }
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"

if (-not $ConfigFile) {
    $bundledConfig = Join-Path $PSScriptRoot "config.json"
    if (Test-Path -LiteralPath $bundledConfig) {
        $ConfigFile = $bundledConfig
    }
}
if ($ConfigFile) {
    if (-not (Test-Path -LiteralPath $ConfigFile)) {
        throw "配置文件不存在：$ConfigFile"
    }
    try {
        $fileConfig = Get-Content -LiteralPath $ConfigFile -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        throw "配置文件格式不正确：$ConfigFile"
    }
    if (-not $ServerUrl) { $ServerUrl = [string]$fileConfig.server_url }
    if (-not $Token) { $Token = [string]$fileConfig.token }
}
if (-not $ServerUrl -or -not $Token) {
    throw "缺少服务端地址或检测令牌，请使用安装包内的 config.json 或传入参数。"
}

$ServerUrl = $ServerUrl.Trim().TrimEnd("/")
$Token = $Token.Trim()
try {
    $serverUri = [Uri]$ServerUrl
} catch {
    throw "ServerUrl 格式不正确：$ServerUrl"
}
if (-not $serverUri.IsAbsoluteUri -or @("http", "https") -notcontains $serverUri.Scheme.ToLowerInvariant()) {
    throw "ServerUrl 必须是以 http:// 或 https:// 开头的完整地址：$ServerUrl"
}

function Test-LoopbackUrl {
    param([Parameter(Mandatory = $true)][string]$Url)
    try {
        return ([Uri]$Url).IsLoopback
    } catch {
        return $false
    }
}

function Save-AgentFile {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    if (-not (Test-LoopbackUrl -Url $Url)) {
        Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
        return
    }

    # 公司电脑通常配置了系统代理或安全代理。127.0.0.1/localhost 必须绕过代理，
    # 否则会出现“安装脚本能下载，但 Agent 后台进程无法连接服务端”的问题。
    $request = [System.Net.WebRequest]::Create($Url)
    $request.Proxy = $null
    $request.Timeout = 30000
    $response = $request.GetResponse()
    try {
        $inputStream = $response.GetResponseStream()
        $outputStream = [System.IO.File]::Open($Destination, [System.IO.FileMode]::Create, [System.IO.FileAccess]::Write)
        try {
            $inputStream.CopyTo($outputStream)
        } finally {
            $outputStream.Dispose()
            if ($inputStream) { $inputStream.Dispose() }
        }
    } finally {
        $response.Close()
    }
}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

# 默认使用当前用户模式，不需要管理员权限。
# 只有显式传入 -SystemMode 且具备管理员权限时，才注册系统级计划任务。
$useSystemMode = $SystemMode -and (-not $LocalMode)
if ($useSystemMode -and -not $isAdmin) {
    Write-Warning "当前没有管理员权限，已自动切换为当前用户模式。"
    $useSystemMode = $false
}

if (-not $InstallDir) {
    if ($useSystemMode) {
        $InstallDir = Join-Path $env:ProgramData "SystemMonitor"
    } else {
        $InstallDir = Join-Path $env:LOCALAPPDATA "SystemMonitor"
    }
}

$agentPath = Join-Path $InstallDir "systemmonitor_agent.py"
$configPath = Join-Path $InstallDir "config.json"
$logPath = Join-Path $InstallDir "agent.log"
$launcherPath = Join-Path $InstallDir "run-agent.cmd"
$startupDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$startupFile = Join-Path $startupDir "SystemMonitorAgent.cmd"

$pythonCommand = (Get-Command python -ErrorAction SilentlyContinue)
if (-not $pythonCommand) {
    throw "未找到 Python 3，请先安装 Python 并加入 PATH。"
}
$pythonPath = (& $pythonCommand.Source -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
if (-not $pythonPath) {
    throw "无法解析 Python 可执行文件路径。"
}
$pythonPath = $pythonPath.Trim().Trim('"')
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw "Python 可执行文件不存在：$pythonPath"
}

New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null

Write-Host "[1/5] 停止已有检测代理进程与计划任务..."
if ($isAdmin) {
    try { Stop-ScheduledTask -TaskName "SystemMonitorAgent" -ErrorAction SilentlyContinue } catch {}
    try { Stop-ScheduledTask -TaskName "SystemMonitorAgent-Local" -ErrorAction SilentlyContinue } catch {}
}
$knownConfigs = @(
    $configPath,
    (Join-Path $env:ProgramData "SystemMonitor\config.json"),
    (Join-Path $env:LOCALAPPDATA "SystemMonitor\config.json")
)
Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object {
        $proc = $_
        if (-not $proc.CommandLine -or $proc.ProcessId -eq $PID -or $proc.CommandLine -notlike "*systemmonitor_agent.py*") { return $false }
        $matched = $false
        foreach ($cfg in $knownConfigs) {
            if ($cfg -and $proc.CommandLine -like "*$cfg*") { $matched = $true; break }
        }
        return $matched
    } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 800

Write-Host "[2/5] 准备检测代理程序..."
$bundledAgent = Join-Path $PSScriptRoot "systemmonitor_agent.py"
if (Test-Path -LiteralPath $bundledAgent) {
    $sourceAgent = (Resolve-Path -LiteralPath $bundledAgent).Path
    $targetAgent = [System.IO.Path]::GetFullPath($agentPath)
    if ($sourceAgent -ne $targetAgent) {
        Copy-Item -LiteralPath $sourceAgent -Destination $targetAgent -Force
    }
    Write-Host "已使用安装包内置的检测代理程序。"
} else {
    Save-AgentFile -Url "$ServerUrl/api/agent/source" -Destination $agentPath
}

Write-Host "[3/5] 写入检测代理配置：$ServerUrl"
$config = @{ server_url = $ServerUrl; token = $Token } | ConvertTo-Json
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($configPath, $config, $utf8NoBom)

Write-Host "[4/5] 首次心跳与基线检测..."
& $pythonPath $agentPath --config $configPath --once
if ($LASTEXITCODE -ne 0) {
    throw "首次心跳与基线检测失败，退出码 $LASTEXITCODE。服务端地址：$ServerUrl"
}

$launcherContent = "@echo off`r`nchcp 65001 >nul`r`nset PYTHONIOENCODING=utf-8`r`nset PYTHONUTF8=1`r`n`"$pythonPath`" `"$agentPath`" --config `"$configPath`" --daemon --initial-delay 30 >> `"$logPath`" 2>&1"
$batchEncoding = [System.Text.Encoding]::Default
[System.IO.File]::WriteAllText($launcherPath, $launcherContent, $batchEncoding)

if (-not $useSystemMode) {
    Write-Host "[5/5] 注册当前用户登录自启动并启动代理（无需管理员权限）..."
    New-Item -ItemType Directory -Force -Path $startupDir | Out-Null
    $startupCommand = "@echo off`r`nstart `"`" /min `"$launcherPath`""
    [System.IO.File]::WriteAllText($startupFile, $startupCommand, $batchEncoding)
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"$launcherPath`"" -WorkingDirectory $InstallDir -WindowStyle Hidden
    Start-Sleep -Seconds 2
    Write-Host "检测代理已按当前用户模式启动，用户登录 Windows 时会自动启动。"
} else {
    Write-Host "[5/5] 注册并启动 Windows 系统计划任务..."
    if (Test-Path -LiteralPath $startupFile) { Remove-Item -LiteralPath $startupFile -Force -ErrorAction SilentlyContinue }
    $action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$launcherPath`"" -WorkingDirectory $InstallDir
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
    $settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName "SystemMonitorAgent" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Start-ScheduledTask -TaskName "SystemMonitorAgent"
    Start-Sleep -Seconds 2
    Write-Host "检测代理已安装并启动，计划任务名称：SystemMonitorAgent。"
}

$running = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and $_.CommandLine -like "*$agentPath*" -and $_.CommandLine -like "*--daemon*" } |
    Select-Object -First 1
if ($running) {
    Write-Host "检测代理常驻进程已启动，PID=$($running.ProcessId)。"
} else {
    Write-Warning "未检测到检测代理常驻进程，请查看日志：$logPath"
}
Write-Host "安装模式：$(if ($useSystemMode) { '系统模式（管理员）' } else { '当前用户模式（无需管理员权限）' })"

Write-Host "服务端地址：$ServerUrl"
Write-Host "运行日志：$logPath"
