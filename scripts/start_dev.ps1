param(
    [switch]$Restart,
    [switch]$NoTunnel
)

$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$CondaEnv = "D:\miniconda3\envs\seedance-workflow"
$Python = Join-Path $CondaEnv "python.exe"
$Node = Join-Path $CondaEnv "node.exe"
$PidFile = Join-Path $Root ".dev-pids.json"

if (-not (Test-Path $Python)) { $Python = "python" }
if (-not (Test-Path $Node)) { $Node = "node" }

function Get-ListeningPids([int]$Port) {
    $matches = @()
    $lines = netstat -ano -p tcp | Select-String "LISTENING"
    foreach ($line in $lines) {
        $text = $line.ToString()
        if ($text -match "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$") {
            $matches += [int]$Matches[1]
        }
    }
    @($matches | Select-Object -Unique)
}

function Stop-Port([int]$Port) {
    foreach ($pid in Get-ListeningPids $Port) {
        if ($pid -and $pid -ne $PID) {
            Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
        }
    }
}

function Start-ManagedProcess($Name, [int]$Port, $FilePath, [string[]]$Arguments, $WorkingDirectory, $OutLog, $ErrLog) {
    $listening = Get-ListeningPids $Port
    if ($listening.Count -gt 0) {
        Write-Host "$Name already listening on port $Port (pid: $($listening -join ', '))"
        return $null
    }

    $process = Start-Process `
        -FilePath $FilePath `
        -ArgumentList $Arguments `
        -WorkingDirectory $WorkingDirectory `
        -RedirectStandardOutput $OutLog `
        -RedirectStandardError $ErrLog `
        -WindowStyle Hidden `
        -PassThru
    Write-Host "Started $Name (pid: $($process.Id), port: $Port)"
    Start-Sleep -Seconds 1
    if ($process.HasExited) {
        Write-Host "$Name exited immediately. See $ErrLog"
        return $null
    }
    return $process.Id
}

if ($Restart) {
    Stop-Port 8000
    Stop-Port 5173
    if (-not $NoTunnel) {
        Stop-Port 8010
        Get-CimInstance Win32_Process -Filter "name='cloudflared.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -like "*tunnel*--url*127.0.0.1:8010*" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    }
    Start-Sleep -Seconds 1
}

$pids = [ordered]@{}

$backendPid = Start-ManagedProcess `
    -Name "backend" `
    -Port 8000 `
    -FilePath $Python `
    -Arguments @("-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkingDirectory $Root `
    -OutLog (Join-Path $Root "server.out.log") `
    -ErrLog (Join-Path $Root "server.err.log")
if ($backendPid) { $pids.backend = $backendPid }

$frontendPid = Start-ManagedProcess `
    -Name "frontend" `
    -Port 5173 `
    -FilePath $Node `
    -Arguments @("node_modules\vite\bin\vite.js", "--host", "127.0.0.1", "--port", "5173") `
    -WorkingDirectory (Join-Path $Root "frontend") `
    -OutLog (Join-Path $Root "vite.out.log") `
    -ErrLog (Join-Path $Root "vite.err.log")
if ($frontendPid) { $pids.frontend = $frontendPid }

if (-not $NoTunnel) {
    $tunnelPid = Start-ManagedProcess `
        -Name "refs tunnel" `
        -Port 8010 `
        -FilePath $Python `
        -Arguments @("-u", "scripts\start_refs_tunnel.py") `
        -WorkingDirectory $Root `
        -OutLog (Join-Path $Root "refs_tunnel.out.log") `
        -ErrLog (Join-Path $Root "refs_tunnel.err.log")
    if ($tunnelPid) { $pids.tunnel = $tunnelPid }
}

Start-Sleep -Seconds 4

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 5
    Write-Host "Backend health: $($health.ok)"
} catch {
    Write-Host "Backend health check failed. See server.err.log"
}

try {
    $front = Invoke-WebRequest -Uri "http://127.0.0.1:5173/" -UseBasicParsing -TimeoutSec 5
    Write-Host "Frontend: http://127.0.0.1:5173 ($($front.StatusCode))"
} catch {
    Write-Host "Frontend check failed. See vite.err.log"
}

if (-not $NoTunnel) {
    Start-Sleep -Seconds 8
    $tunnelLog = Join-Path $Root "refs_tunnel.out.log"
    if (Test-Path $tunnelLog) {
        $publicUrl = Select-String -Path $tunnelLog -Pattern "https://(?!api\.)[-a-zA-Z0-9]+\.trycloudflare\.com" |
            Select-Object -Last 1 |
            ForEach-Object { $_.Matches.Value }
        if ($publicUrl) {
            Write-Host "Refs public URL: $publicUrl"
        } else {
            Write-Host "Refs tunnel still starting. See refs_tunnel.out.log"
        }
    }
}

$pids | ConvertTo-Json | Set-Content -Path $PidFile -Encoding UTF8
Write-Host "PID file: $PidFile"
