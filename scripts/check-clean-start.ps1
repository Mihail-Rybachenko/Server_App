$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$project = "lab10-check-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
if ($project -notmatch '^lab10-check-[0-9a-f]{12}$') { throw "Invalid isolated project name" }

function Get-FreePort {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    try { return $listener.LocalEndpoint.Port }
    finally { $listener.Stop() }
}

$priorHttp = $env:HTTP_PORT
$priorDb = $env:DB_HOST_PORT
$env:HTTP_PORT = [string](Get-FreePort)
$env:DB_HOST_PORT = [string](Get-FreePort)
while ($env:DB_HOST_PORT -eq $env:HTTP_PORT) { $env:DB_HOST_PORT = [string](Get-FreePort) }
$base = "http://127.0.0.1:$($env:HTTP_PORT)"
Add-Type -AssemblyName System.Net.Http
$client = [Net.Http.HttpClient]::new()
$client.Timeout = [TimeSpan]::FromSeconds(5)

function Get-Health {
    $response = $client.GetAsync("$base/api/v1/health").GetAwaiter().GetResult()
    try {
        $body = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
        if (-not $response.Headers.Contains("X-Request-ID")) { throw "Missing request ID" }
        return @{ Status = [int]$response.StatusCode; Body = $body }
    }
    finally { $response.Dispose() }
}

function Wait-Ready {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $health = Get-Health
            if ($health.Status -eq 200 -and $health.Body.status -eq "UP" -and $health.Body.db -eq "UP") {
                return
            }
        }
        catch { }
        Start-Sleep -Seconds 1
    }
    throw "Readiness did not recover"
}

function Wait-HealthyContainers {
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        $healthy = $true
        foreach ($service in @("app", "db")) {
            $container = docker compose -p $project ps -q $service
            if (-not $container) { $healthy = $false; continue }
            $state = docker inspect --format '{{.State.Health.Status}}' $container
            if ($state -ne "healthy") { $healthy = $false }
        }
        if ($healthy) { return }
        Start-Sleep -Seconds 1
    }
    throw "Containers did not become healthy"
}

function Post-Json($path, $body) {
    $content = [Net.Http.StringContent]::new(
        ($body | ConvertTo-Json -Compress), [Text.Encoding]::UTF8, "application/json")
    try {
        $response = $client.PostAsync("$base$path", $content).GetAwaiter().GetResult()
        try {
            return @{
                Status = [int]$response.StatusCode
                Body = ($response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json)
            }
        }
        finally { $response.Dispose() }
    }
    finally { $content.Dispose() }
}

Push-Location $root
try {
    Write-Output "Isolated project: $project; API: $base"
    # This generated project has its own new named volume. Existing projects are untouched.
    docker compose -p $project down -v
    if ($LASTEXITCODE -ne 0) { throw "Failed to prepare isolated project" }
    docker compose -p $project up --build -d
    if ($LASTEXITCODE -ne 0) { throw "Clean build failed" }
    Wait-Ready
    Wait-HealthyContainers
    Write-Output "P1-P2: clean startup, automatic migrations, health=200 UP/UP"

    $password = [guid]::NewGuid().ToString("N")
    $registered = Post-Json "/api/v1/auth/register" @{
        email="clean-check@example.com"; password=$password; full_name="Clean Check"
    }
    if ($registered.Status -ne 201) { throw "Registration after clean startup failed" }
    $login = Post-Json "/api/v1/auth/login" @{email="clean-check@example.com"; password=$password}
    if ($login.Status -ne 200) { throw "Login after clean startup failed" }
    $token = $login.Body.access_token
    $client.DefaultRequestHeaders.Authorization = [Net.Http.Headers.AuthenticationHeaderValue]::new("Bearer", $token)
    $catalog = $client.GetAsync("$base/api/v1/venues").GetAwaiter().GetResult()
    if ([int]$catalog.StatusCode -ne 200) { throw "Protected request failed" }
    $catalog.Dispose()
    $client.DefaultRequestHeaders.Authorization = $null

    docker compose -p $project stop db
    if ($LASTEXITCODE -ne 0) { throw "Could not stop isolated database" }
    $down = Get-Health
    if ($down.Status -ne 503 -or $down.Body.status -ne "DOWN" -or $down.Body.db -ne "DOWN") {
        throw "Expected diagnostic 503 DOWN/DOWN"
    }
    docker compose -p $project start db
    if ($LASTEXITCODE -ne 0) { throw "Could not restart isolated database" }
    Wait-Ready
    Wait-HealthyContainers
    Write-Output "P3: health=503 DOWN/DOWN; restored to 200 UP/UP without app restart"

    $logs = docker compose -p $project logs --no-log-prefix --no-color app | Out-String
    if ($logs.Contains($password) -or $logs.Contains($token)) { throw "Secret appeared in logs" }
    $events = @($logs -split "`r?`n" | Where-Object { $_.StartsWith("{") } | ForEach-Object {
        try { $_ | ConvertFrom-Json } catch { }
    } | Where-Object { $_.event -eq "http_request" })
    if ($events.Count -eq 0) { throw "No JSON access logs" }
    foreach ($event in $events) {
        if (-not $event.requestId -or -not $event.method -or -not $event.path -or
            $null -eq $event.status -or $null -eq $event.durationMs) { throw "Incomplete access log" }
    }
    if (-not ($events | Where-Object { $_.userId -eq $registered.Body.id })) {
        throw "Authenticated request has no userId in log"
    }
    Write-Output "P4: JSON access logs contain ID/method/path/status/duration/userId; no password or JWT"
    docker compose -p $project ps -a
}
finally {
    $client.Dispose()
    # Only the project generated above is deleted, never the main project's data.
    docker compose -p $project down -v
    docker image rm "$project-app"
    if ($null -eq $priorHttp) { Remove-Item Env:HTTP_PORT -ErrorAction SilentlyContinue }
    else { $env:HTTP_PORT = $priorHttp }
    if ($null -eq $priorDb) { Remove-Item Env:DB_HOST_PORT -ErrorAction SilentlyContinue }
    else { $env:DB_HOST_PORT = $priorDb }
    Pop-Location
}
