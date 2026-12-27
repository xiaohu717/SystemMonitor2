$ErrorActionPreference = 'Continue'
$logPath = 'E:\project\python\SystemMonitor\enable-rdp-result.txt'
$lines = New-Object System.Collections.Generic.List[string]
function Run-Step($label, $arguments) {
    $output = & sc.exe @arguments 2>&1
    $code = $LASTEXITCODE
    $script:lines.Add("${label}_EXIT=$code")
    if ($output) { $script:lines.Add("${label}_OUTPUT=$((($output | Out-String).Trim()))") }
}
try {
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name 'fDenyTSConnections' -Value 0 -Type DWord
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -Name 'UserAuthentication' -Value 1 -Type DWord
    Run-Step 'STOP_UMRDP' @('stop','UmRdpService')
    Run-Step 'STOP_SESSIONENV' @('stop','SessionEnv')
    Start-Sleep -Seconds 2
    Run-Step 'STOP_TERM' @('stop','TermService')
    Start-Sleep -Seconds 4
    Run-Step 'START_TERM' @('start','TermService')
    Start-Sleep -Seconds 3
    Run-Step 'START_UMRDP' @('start','UmRdpService')
    Run-Step 'START_SESSIONENV' @('start','SessionEnv')
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-UDP' -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 4
    $service = Get-Service -Name 'TermService'
    $um = Get-Service -Name 'UmRdpService' -ErrorAction SilentlyContinue
    $se = Get-Service -Name 'SessionEnv' -ErrorAction SilentlyContinue
    $port = Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $lines.Add('STATUS=SUCCESS')
    $lines.Add("TERM_SERVICE=$($service.Status)")
    $lines.Add("UMRDP_SERVICE=$($um.Status)")
    $lines.Add("SESSIONENV_SERVICE=$($se.Status)")
    $lines.Add("PORT_3389_LISTENING=$([bool]$port)")
} catch {
    $lines.Add('STATUS=FAILED')
    $lines.Add("ERROR=$($_.Exception.Message)")
}
[System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
