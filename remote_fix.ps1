$ErrorActionPreference = 'Continue'
$out = Join-Path $PSScriptRoot 'remote_check.txt'
$log = New-Object System.Collections.Generic.List[string]
function Say($t) { $s = ($t | Out-String).TrimEnd(); Write-Host $s; $log.Add($s) }

# 1. 停用擋住 Python 的規則（只停用，不刪除）
$bad = @(Get-NetFirewallRule -Direction Inbound -Action Block -Enabled True -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like '*python*' })
Say "停用擋住 Python 的規則：$($bad.Count) 條"
foreach ($r in $bad) { Say "  $($r.Name) / $($r.DisplayName)"; $r | Disable-NetFirewallRule }

# 2. 只放行 VideoAI 的連接埠，而且只給同一個網路和 Tailscale
Get-NetFirewallRule -DisplayName 'VideoAI Remote' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
try {
  New-NetFirewallRule -DisplayName 'VideoAI Remote' -Direction Inbound -Action Allow -Protocol TCP -LocalPort '9760-9799' -RemoteAddress @('LocalSubnet', '100.64.0.0/10') -ErrorAction Stop | Out-Null
  Say '已放行 9760-9799'
} catch { Say "放行失敗：$_" }

# 3. 檢查（只看，不改）
Say '--- 網路類型'
Say (Get-NetConnectionProfile | Select-Object InterfaceAlias, NetworkCategory | Format-Table -AutoSize)
Say '--- 防火牆'
Say (Get-NetFirewallProfile -PolicyStore ActiveStore | Select-Object Name, Enabled, DefaultInboundAction, AllowInboundRules | Format-Table -AutoSize)
Say '--- 防毒軟體'
Say (Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct -ErrorAction SilentlyContinue | Select-Object -ExpandProperty displayName)
Say (Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct -ErrorAction SilentlyContinue | Select-Object -ExpandProperty displayName)
Say '--- 誰在聽 9760'
Say (Get-NetTCPConnection -LocalPort 9760 -State Listen -ErrorAction SilentlyContinue | Select-Object LocalAddress, @{n='Program';e={(Get-Process -Id $_.OwningProcess).Path}} | Format-Table -AutoSize)
Say '--- 代理伺服器'
$p = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
Say "開啟=$($p.ProxyEnable)"
Say '--- 自己連自己'
$ips = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -ne '127.0.0.1' -and $_.IPAddress -notlike '169.254.*' })
foreach ($i in $ips) {
  $c = New-Object System.Net.Sockets.TcpClient
  try { $ok = $c.ConnectAsync($i.IPAddress, 9760).Wait(3000) } catch { $ok = $false }
  $c.Close()
  Say "$($i.InterfaceAlias)  $($i.IPAddress)  連得上=$ok"
}
Say '--- Tailscale'
$ts = Join-Path $env:ProgramFiles 'Tailscale\tailscale.exe'
if (Test-Path $ts) { Say (& $ts status 2>&1) } else { Say '沒有安裝' }

[IO.File]::WriteAllLines($out, $log, (New-Object Text.UTF8Encoding($true)))
Write-Host ''
Write-Host '完成。請回另一台電腦重新整理網頁。'
Read-Host '按 Enter 關閉'
