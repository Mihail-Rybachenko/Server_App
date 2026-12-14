param([switch]$All)
$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot ".env"

if (-not (Test-Path -LiteralPath $envPath)) {
    throw "Create .env from .env.example before running integration tests"
}

$settings = @{}
foreach ($line in Get-Content -LiteralPath $envPath) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)\s*$') {
        $value = $Matches[2].Trim().Trim('"').Trim("'")
        $settings[$Matches[1]] = $value
    }
}

$requiredSettings = @(
    "DB_USER",
    "DB_PASSWORD",
    "DB_HOST_PORT",
    "DB_TEST_NAME"
)
foreach ($name in $requiredSettings) {
    if (-not $settings[$name]) {
        throw "$name is not set in .env"
    }
}

$dbUser = $settings["DB_USER"]
$dbPassword = $settings["DB_PASSWORD"]
$dbHostPort = $settings["DB_HOST_PORT"]
$testDatabase = $settings["DB_TEST_NAME"]
if ($testDatabase -eq $settings["DB_NAME"] -or -not $testDatabase.EndsWith("_test")) {
    throw "Test database must differ from DB_NAME and end with _test"
}

if ($dbUser -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
    throw "DB_USER must contain only letters, digits and underscores"
}
if ($testDatabase -notmatch '^[A-Za-z_][A-Za-z0-9_]*$') {
    throw "DB_TEST_NAME must contain only letters, digits and underscores"
}
if ($dbHostPort -notmatch '^\d+$') {
    throw "DB_HOST_PORT must be a number"
}

$encodedUser = [Uri]::EscapeDataString($dbUser)
$encodedPassword = [Uri]::EscapeDataString($dbPassword)
$encodedDatabase = [Uri]::EscapeDataString($testDatabase)
$containerDsn = "postgres://${encodedUser}:${encodedPassword}@db:5432/${encodedDatabase}?sslmode=disable"
$hostDsn = "postgresql://${encodedUser}:${encodedPassword}@127.0.0.1:${dbHostPort}/${encodedDatabase}?sslmode=disable"

Push-Location $projectRoot
try {
    docker compose up -d db
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to start PostgreSQL"
    }

    $databaseIsReady = $false
    for ($attempt = 1; $attempt -le 20; $attempt++) {
        $containerId = docker compose ps -q db
        if ($containerId) {
            $health = docker inspect --format '{{.State.Health.Status}}' $containerId
            if ($health -eq "healthy") {
                $databaseIsReady = $true
                break
            }
        }
        Start-Sleep -Seconds 2
    }
    if (-not $databaseIsReady) {
        throw "PostgreSQL did not become healthy"
    }

    $databaseExists = docker compose exec -T db psql -U $dbUser -d postgres -tAc `
        "SELECT 1 FROM pg_database WHERE datname = '$testDatabase';"
    if (($databaseExists | Out-String).Trim() -ne "1") {
        docker compose exec -T db createdb -U $dbUser $testDatabase
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to create test database"
        }
    }

    docker compose run --rm `
        -e "DATABASE_URL=$containerDsn" `
        -e "MIGRATION_COMMAND=up" `
        migrate
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to apply migrations to test database"
    }

    $env:TEST_DATABASE_URL = $hostDsn
    [string[]]$pytestArgs = @("-v")
    if (-not $All) { $pytestArgs = @("-m", "integration", "-v") }
    & ".\.venv\Scripts\python.exe" -m pytest @pytestArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Integration tests failed"
    }
}
finally {
    Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
    Pop-Location
}
