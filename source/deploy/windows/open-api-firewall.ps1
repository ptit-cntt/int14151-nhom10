# Mở cổng API DocQA (8020) trên Windows Firewall CHỈ cho reverse proxy trong LAN.
# Chạy bằng PowerShell quyền Administrator: .\open-api-firewall.ps1 -ProxyIp <IP proxy trong LAN>
param(
    [Parameter(Mandatory = $true)][string]$ProxyIp,
    [int]$ApiPort = 8020
)
$ruleName = "DocQA API $ApiPort from reverse proxy"
if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP `
        -LocalPort $ApiPort -RemoteAddress $ProxyIp -Action Allow | Out-Null
    Write-Output "Đã tạo rule: $ruleName"
} else {
    Write-Output "Rule đã tồn tại: $ruleName"
}
