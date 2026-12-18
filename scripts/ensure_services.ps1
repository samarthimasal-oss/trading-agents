# Keep the local dashboard and the dry-run paper runner alive.
#
# This script is deliberately conservative:
#   * it only ever starts the runner in DRY-RUN mode with a config*.json file;
#   * it never starts a live runner and never places an order;
#   * it never kills a process it did not start;
#   * it does nothing while state/watchdog.disabled exists.
#
# Run manually:
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/ensure_services.ps1
#
# A Windows Scheduled Task can run it every few minutes (see README).

[CmdletBinding()]
param(
    [string]$Root = "",
    [string]$DashboardUrl = "http://127.0.0.1:8766",
    [string]$PaperConfig = "config.paper-candidate.json",
    [string]$TokenFile = "",
    [int]$DashboardWaitSeconds = 20,
    [int]$RunnerWaitSeconds = 10
)

$ErrorActionPreference = "Stop"

if (-not $Root) {
    $scriptPath = $PSCommandPath
    if (-not $scriptPath) { $scriptPath = $MyInvocation.MyCommand.Path }
    if ($scriptPath) {
        $Root = Split-Path -Parent (Split-Path -Parent $scriptPath)
    } else {
        $Root = (Get-Location).Path
    }
}
$Root = (Resolve-Path -LiteralPath $Root).Path

$stateDir = Join-Path $Root "state"
$logPath = Join-Path $stateDir "watchdog.log"
$pauseFlag = Join-Path $stateDir "watchdog.disabled"
New-Item -ItemType Directory -Force -Path $stateDir | Out-Null

# Loopback dashboards normally run with auth disabled. If a token file exists,
# send it so the watchdog also works when the operator re-enables auth.
if (-not $TokenFile) { $TokenFile = Join-Path $stateDir "dashboard_token.txt" }
$script:AuthHeaders = @{}
if (Test-Path -LiteralPath $TokenFile) {
    $token = (Get-Content -LiteralPath $TokenFile -Raw -ErrorAction SilentlyContinue).Trim()
    if ($token) { $script:AuthHeaders["Authorization"] = "Bearer $token" }
}

function Write-WatchdogLog {
    param([string]$Message)
    $stamp = [datetime]::UtcNow.ToString(
        "yyyy-MM-ddTHH:mm:ssZ", [System.Globalization.CultureInfo]::InvariantCulture)
    $line = "{0} {1}" -f $stamp, $Message
    Add-Content -Path $logPath -Value $line -Encoding utf8
}

function Test-DashboardHealth {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "$DashboardUrl/api/v1/health" `
            -Headers $script:AuthHeaders -TimeoutSec 5
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Get-DashboardProcesses {
    return @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object {
            $_.Name -match '^python(w)?\.exe$' -and
            $_.CommandLine -match 'main\.py"?\s+dashboard'
        })
}

function Start-Dashboard {
    $python = (Get-Command python -ErrorAction Stop).Source
    $stdout = Join-Path $stateDir "dashboard.log"
    $stderr = Join-Path $stateDir "dashboard.err.log"
    $process = Start-Process -FilePath $python `
        -ArgumentList "-u", "main.py", "dashboard" `
        -WorkingDirectory $Root `
        -RedirectStandardOutput $stdout `
        -RedirectStandardError $stderr `
        -WindowStyle Hidden `
        -PassThru
    Write-WatchdogLog "started dashboard pid=$($process.Id)"
    return $process
}

function Wait-ForDashboard {
    param([int]$Seconds)
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-DashboardHealth) { return $true }
        Start-Sleep -Seconds 1
    }
    return (Test-DashboardHealth)
}

function Get-RunnerStatus {
    try {
        $response = Invoke-RestMethod -Uri "$DashboardUrl/api/v1/runner" `
            -Headers $script:AuthHeaders -TimeoutSec 10
        return $response.runner
    } catch {
        return $null
    }
}

function Test-RunnerAlive {
    param($Status)
    if ($null -eq $Status -or -not $Status.pid) { return $false }
    if ($Status.mode -eq "stopped") { return $false }
    $process = Get-Process -Id ([int]$Status.pid) -ErrorAction SilentlyContinue
    return [bool]$process
}

function Start-PaperRunner {
    $configPath = Join-Path $Root $PaperConfig
    $body = @{ mode = "dry-run" }
    if (Test-Path -LiteralPath $configPath) {
        $body["config"] = $PaperConfig
    }
    $headers = @{
        "X-Dashboard-Request" = "1"
        "Idempotency-Key"     = "watchdog-" + (Get-Date).ToUniversalTime().ToString("yyyyMMddHHmmss")
    }
    foreach ($name in $script:AuthHeaders.Keys) {
        $headers[$name] = $script:AuthHeaders[$name]
    }
    try {
        $response = Invoke-RestMethod -Method Post `
            -Uri "$DashboardUrl/api/v1/runner/start" `
            -ContentType "application/json" `
            -Headers $headers `
            -Body ($body | ConvertTo-Json -Compress) `
            -TimeoutSec 30
        $runner = $response.runner
        Write-WatchdogLog "started paper runner pid=$($runner.pid) config=$($runner.config)"
        return $runner
    } catch {
        $detail = $_.Exception.Message
        if ($_.ErrorDetails -and $_.ErrorDetails.Message) {
            $detail = $_.ErrorDetails.Message
        }
        if ($detail -match "runner_already_running") {
            Write-WatchdogLog "runner already running (409); leaving it alone"
            return (Get-RunnerStatus)
        }
        Write-WatchdogLog "runner start failed: $detail"
        return $null
    }
}

if (Test-Path -LiteralPath $pauseFlag) {
    Write-WatchdogLog "paused: $pauseFlag exists"
    exit 0
}

$failed = $false

# ---------------------------------------------------------------- dashboard
if (-not (Test-DashboardHealth)) {
    $dashboards = Get-DashboardProcesses
    if ($dashboards.Count -gt 0) {
        Write-WatchdogLog "dashboard health is down but pid(s) $($dashboards.ProcessId -join ',') exist; waiting once"
        if (-not (Wait-ForDashboard -Seconds 10)) {
            Write-WatchdogLog "dashboard still unhealthy; not spawning a duplicate (manual check needed)"
            $failed = $true
        }
    } else {
        try {
            Start-Dashboard | Out-Null
        } catch {
            Write-WatchdogLog "dashboard start failed: $($_.Exception.Message)"
            $failed = $true
        }
        if (-not $failed -and -not (Wait-ForDashboard -Seconds $DashboardWaitSeconds)) {
            Write-WatchdogLog "dashboard did not become healthy within ${DashboardWaitSeconds}s"
            $failed = $true
        }
    }
}

# ------------------------------------------------------------------- runner
if (-not $failed) {
    $runner = Get-RunnerStatus
    if (-not (Test-RunnerAlive $runner)) {
        $runner = Start-PaperRunner
        $deadline = (Get-Date).AddSeconds($RunnerWaitSeconds)
        while ((Get-Date) -lt $deadline -and -not (Test-RunnerAlive $runner)) {
            Start-Sleep -Seconds 1
            $runner = Get-RunnerStatus
        }
        if (-not (Test-RunnerAlive $runner)) {
            Write-WatchdogLog "paper runner is not alive after ${RunnerWaitSeconds}s"
            $failed = $true
        }
    }
}

if ($failed) { exit 1 }
exit 0
