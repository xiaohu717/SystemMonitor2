$ErrorActionPreference = 'Stop'
$logPath = 'E:\project\python\SystemMonitor\enable-rdp-result.txt'
try {
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name 'fDenyTSConnections' -Value 0 -Type DWord
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -Name 'UserAuthentication' -Value 1 -Type DWord
    Set-Service -Name 'UmRdpService' -StartupType Automatic -ErrorAction SilentlyContinue
    Set-Service -Name 'SessionEnv' -StartupType Automatic -ErrorAction SilentlyContinue
    Start-Service -Name 'UmRdpService' -ErrorAction SilentlyContinue
    Start-Service -Name 'SessionEnv' -ErrorAction SilentlyContinue
    Restart-Service -Name 'TermService' -Force
    Start-Sleep -Seconds 5
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-UDP' -ErrorAction SilentlyContinue
    $service = Get-Service -Name 'TermService'
    $um = Get-Service -Name 'UmRdpService' -ErrorAction SilentlyContinue
    $se = Get-Service -Name 'SessionEnv' -ErrorAction SilentlyContinue
    $port = Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $lines = @(
        'STATUS=SUCCESS',
        "TERM_SERVICE=$($service.Status)",
        "UMRDP_SERVICE=$($um.Status)",
        "SESSIONENV_SERVICE=$($se.Status)",
        "PORT_3389_LISTENING=$([bool]$port)"
    )
    [System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
} catch {
    $lines = @('STATUS=FAILED', "ERROR=$($_.Exception.Message)")
    [System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
    exit 1
}
