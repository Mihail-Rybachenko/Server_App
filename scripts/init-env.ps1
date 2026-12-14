$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root ".env"
if (Test-Path -LiteralPath $target) {
    Write-Output ".env already exists; existing settings were preserved"
    exit 0
}
$rng = [Security.Cryptography.RandomNumberGenerator]::Create()
try {
    $jwtBytes = New-Object byte[] 48
    $dbBytes = New-Object byte[] 24
    $rng.GetBytes($jwtBytes)
    $rng.GetBytes($dbBytes)
    $jwtSecret = [BitConverter]::ToString($jwtBytes).Replace("-", "").ToLowerInvariant()
    $dbPassword = [BitConverter]::ToString($dbBytes).Replace("-", "").ToLowerInvariant()
    $template = [IO.File]::ReadAllText((Join-Path $root ".env.example"))
    $template = $template.Replace("replace_with_random_secret_at_least_32_chars", $jwtSecret)
    $template = $template.Replace("DB_PASSWORD=change_me", "DB_PASSWORD=$dbPassword")
    [IO.File]::WriteAllText($target, $template, (New-Object Text.UTF8Encoding($false)))
    Write-Output ".env created with generated secrets; values were not printed"
}
finally {
    $rng.Dispose()
}
