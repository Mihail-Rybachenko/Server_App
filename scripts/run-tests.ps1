$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "run-integration-tests.ps1") -All
