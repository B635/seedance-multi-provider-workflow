$ErrorActionPreference = "Continue"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$PidFile = Join-Path $Root ".dev-pids.json"

function Stop-Port([int]$Port) {
    $lines = netstat -ano -p tcp | Select-String "LISTENING"
    foreach ($line in $lines) {
        $text = $line.ToString()
        if ($text -match "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$") {
            $targetPid = [int]$Matches[1]
            if ($targetPid -and $targetPid -ne $PID) {
                Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

if (Test-Path $PidFile) {
    $pids = Get-Content $PidFile | ConvertFrom-Json
    foreach ($name in @("frontend", "backend", "tunnel")) {
        $id = $pids.$name
        if ($id) {
            Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
            Write-Host "Stopped $name (pid: $id)"
        }
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

Stop-Port 5173
Stop-Port 8000
Stop-Port 8010

Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*tunnel*--url*127.0.0.1:8010*" } |
    ForEach-Object {
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        Write-Host "Stopped cloudflared (pid: $($_.ProcessId))"
    }

Write-Host "Dev services stopped."
