# The OpenSSH server on the Windows PC (run as an administrator, once): the tests stop and start the LEAKCAM server
# from the bench without a hand (test117's "server down", user 2026-11-14: "go with ssh server on pc").
#   install_ssh.ps1 -Key "<one public key line>"
# Keys only (no passwords), from the local network only. An administrator's keys are in
# C:\ProgramData\ssh\administrators_authorized_keys (readable by Administrators and SYSTEM only, or sshd ignores it).
# Everything goes to install_ssh.log next to the server (an elevated window's output is not seen by its caller).
param([Parameter(Mandatory = $true)][string]$Key)
$ErrorActionPreference = "Stop"
$log = 'C:\hw\leakcam-server\install_ssh.log'
function Say($m) { $l = "$(Get-Date -Format s) $m"; Write-Output $l; Add-Content -Path $log -Value $l }
trap { Say "FAIL: $_ (line $($_.InvocationInfo.ScriptLineNumber))"; exit 1 }

$cap = Get-WindowsCapability -Online -Name 'OpenSSH.Server*'
Say "OpenSSH server: $($cap.State)"
if ($cap.State -ne 'Installed') { Add-WindowsCapability -Online -Name $cap.Name | Out-Null; Say "installed" }
Set-Service -Name sshd -StartupType Automatic
Start-Service sshd                                   # the first start writes sshd_config and the host keys
$cfg = 'C:\ProgramData\ssh\sshd_config'
$c = (Get-Content $cfg) -replace '^#?\s*PasswordAuthentication\s.*', 'PasswordAuthentication no'
Set-Content -Path $cfg -Value $c
$keys = 'C:\ProgramData\ssh\administrators_authorized_keys'
if (-not (Test-Path $keys) -or -not (Select-String -Path $keys -SimpleMatch $Key -Quiet)) { Add-Content -Path $keys -Value $Key }
icacls $keys /inheritance:r /grant 'Administrators:F' /grant 'SYSTEM:F' | Out-Null
$rule = Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue
if (-not $rule) { New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server (sshd)' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow | Out-Null }
Set-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -Enabled True -RemoteAddress LocalSubnet -Profile Any
Restart-Service sshd
Say "OK: sshd $((Get-Service sshd).Status), keys $((Get-Content $keys).Count), passwords off, port 22 from the local subnet"
