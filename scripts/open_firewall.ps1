# Opens TCP port 8080 for computers on your private / company network so they can reach Career Navigator AI.
# Run it by right-click > "Run with PowerShell". Windows asks for administrator approval; it does not change anything else.
#   -Remove  deletes the rule again.
param([switch]$Remove, [int]$Port = 8080)

$name = "Career Navigator AI ($Port)"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    $args_ = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Port", $Port) + $(if ($Remove) { "-Remove" })
    Start-Process powershell -Verb RunAs -ArgumentList $args_
    exit
}

Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remove) { Write-Host "Rule removed." }
else {
    New-NetFirewallRule -DisplayName $name -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow -Profile Domain, Private | Out-Null
    Write-Host "Rule added: other computers on this network can now open http://<this PC's address>:$Port"
    Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127|169)' -and $_.InterfaceAlias -notmatch 'vEthernet|WSL|Loopback' } |
        ForEach-Object { Write-Host ("  http://{0}:{1}" -f $_.IPAddress, $Port) }
}
Read-Host "Press Enter to close"
