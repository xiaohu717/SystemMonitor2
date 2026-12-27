$ErrorActionPreference = 'Stop'
$logPath = 'E:\project\python\SystemMonitor\enable-rdp-result.txt'
try {
    $adminGroup = Get-LocalGroup -SID 'S-1-5-32-544'
    $memberName = "$env:COMPUTERNAME\xiaohu"
    $members = @(Get-LocalGroupMember -Group $adminGroup -ErrorAction SilentlyContinue)
    $alreadyMember = $false
    foreach ($member in $members) {
        if ($member.Name -ieq $memberName -or $member.Name -ieq 'xiaohu' -or $member.SID.Value -eq 'S-1-5-21-203470708-2848647507-2171569805-1001') {
            $alreadyMember = $true
            break
        }
    }
    if (-not $alreadyMember) {
        Add-LocalGroupMember -Group $adminGroup -Member $memberName
    }

    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name 'fDenyTSConnections' -Value 0 -Type DWord
    Set-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -Name 'UserAuthentication' -Value 1 -Type DWord
    Set-Service -Name 'TermService' -StartupType Automatic
    Start-Service -Name 'TermService'
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
    Enable-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-UDP' -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2

    $service = Get-Service -Name 'TermService'
    $deny = (Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -Name 'fDenyTSConnections').fDenyTSConnections
    $tcpRule = Get-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-TCP' -ErrorAction SilentlyContinue
    $udpRule = Get-NetFirewallRule -Name 'RemoteDesktop-UserMode-In-UDP' -ErrorAction SilentlyContinue
    $port = Get-NetTCPConnection -LocalPort 3389 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $lines = @(
        'STATUS=SUCCESS',
        "ADMIN_MEMBER=$alreadyMember",
        "TERM_SERVICE=$($service.Status)",
        "TERM_START_TYPE=$($service.StartType)",
        "RDP_DENY=$deny",
        "FIREWALL_TCP=$($tcpRule.Enabled)",
        "FIREWALL_UDP=$($udpRule.Enabled)",
        "PORT_3389_LISTENING=$([bool]$port)"
    )
    [System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
} catch {
    $lines = @('STATUS=FAILED', "ERROR=$($_.Exception.Message)")
    [System.IO.File]::WriteAllLines($logPath, $lines, [System.Text.UTF8Encoding]::new($false))
    exit 1
}
