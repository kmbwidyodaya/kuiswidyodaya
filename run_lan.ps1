$ErrorActionPreference = 'Stop'

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'Virtual environment not found. Create .venv and install requirements first.'
}

$privateAddresses = @(
    Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object {
            $_.AddressState -eq 'Preferred' -and
            ($_.IPAddress -match '^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)')
        }
)
$wifiAddress = $privateAddresses |
    Where-Object { $_.InterfaceAlias -match 'wi.?fi|wireless|wlan' } |
    Select-Object -First 1
$lanAddress = if ($wifiAddress) {
    $wifiAddress.IPAddress
} else {
    ($privateAddresses | Select-Object -First 1).IPAddress
}

if (-not $lanAddress) {
    throw 'No private IPv4 address found. Connect this computer to Wi-Fi or Ethernet and try again.'
}

$env:ALLOWED_HOSTS = "localhost,127.0.0.1,$lanAddress,192.168.1.14,.vercel.app"
Write-Host "Open http://$lanAddress`:8000/ from a device on the same network."
Write-Host 'Press Ctrl+C to stop the server.'
& $python (Join-Path $PSScriptRoot 'manage.py') runserver 0.0.0.0:8000
