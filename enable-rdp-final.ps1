$ErrorActionPreference = 'Continue'
$logPath = 'E:\project\python\SystemMonitor\enable-rdp-result.txt'
$lines = New-Object System.Collections.Generic.List[string]
function Wait-Service($name, $wanted, $seconds) {
    for ($i = 0; $i -lt ($seconds * 2); $i++) {
        $s = Get-Service -Name $name -ErrorAction SilentlyContinue
        if ($s -and $s.Status -eq $wanted) { return $true }
        Start-Sleep -Milliseconds 500
    }
    return $false
}
try {
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name 'fDenyTSConnections' -Value 0 -Type DWord
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -Name 'UserAuthentication' -Value 1 -Type DWord
    Stop-Service -Name 'UmRdpService' -Force -ErrorAction SilentlyContinue
    Stop-Service -Name 'SessionEnv' -Force -ErrorAction SilentlyContinue
    $lines.Add("UMRDP_STOPPED=$(Wait-Service 'UmRdpService' 'Stopped' 10)")
    $lines.Add("SESSIONENV_STOPPED=$(Wait-Service 'SessionEnv' 'Stopped' 10)")

    Stop-Service -Name 'TermService' -Force -ErrorAction SilentlyContinue
    $termStopped = Wait-Service 'TermService' 'Stopped' 30
    $lines.Add("TERM_STOPPED=$termStopped")
    if (-not $termStopped) { throw 'TermService 未能在 30 秒内停止' }

    Start-Service -Name 'TermService'
    $lines.Add("TERM_STARTED=$(Wait-Service 'TermService' 'Running' 15)")
    Start-Service -Name 'UmRdpService' -ErrorAction SilentlyContinue
    Start-Service -Name 'SessionEnv' -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 5
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-UDP' -ErrorAction SilentlyContinue

    $port = Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $lines.Add('STATUS=SUCCESS')
    $lines.Add("TERM_SERVICE=$((Get-Service TermService).Status)")
    $lines.Add("UMRDP_SERVICE=$((Get-Service UmRdpService -ErrorAction SilentlyContinue).Status)")
    $lines.Add("SESSIONENV_SERVICE=$((Get-Service SessionEnv -ErrorAction SilentlyContinue).Status)")
    $lines.Add("PORT_3389_LISTENING=$([bool]$port)")
    if ($port) { $lines.Add("PORT_OWNER_PID=$($port.OwningProcess)") }
} catch {
    $lines.Add('STATUS=FAILED')
    $lines.Add("ERROR=$($_.Exception.Message)")
}
[System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
