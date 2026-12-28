$ErrorActionPreference = "Stop"

$env:POSTGRES_PORT = if ($env:POSTGRES_PORT) { $env:POSTGRES_PORT } else { "5433" }
$env:API_PORT = if ($env:API_PORT) { $env:API_PORT } else { "8001" }
$env:PAYMENT_PORT = if ($env:PAYMENT_PORT) { $env:PAYMENT_PORT } else { "8002" }
$env:INVENTORY_PORT = if ($env:INVENTORY_PORT) { $env:INVENTORY_PORT } else { "8003" }

$env:DATABASE_URL = "postgresql://pulse:pulse@localhost:$($env:POSTGRES_PORT)/pulse"
$env:API_URL = "http://localhost:$($env:API_PORT)"
$env:PAYMENT_URL = "http://localhost:$($env:PAYMENT_PORT)"
$env:INVENTORY_URL = "http://localhost:$($env:INVENTORY_PORT)"

Write-Host "==> Starting PULSE stack with 5 worker containers..."
docker compose up -d --build --wait --scale worker=5
if ($LASTEXITCODE -ne 0) {
    Write-Host "FAIL: docker compose up failed" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "==> Running chaos test suite..."
$pytest = if (Test-Path ".venv\Scripts\pytest.exe") { ".venv\Scripts\pytest.exe" } else { "pytest" }
& $pytest tests/chaos/test_chaos.py -v -s
$rc = $LASTEXITCODE

if ($rc -eq 0) {
    Write-Host "PASS: Chaos test suite succeeded." -ForegroundColor Green
} else {
    Write-Host "FAIL: Chaos test suite failed (exit code $rc)." -ForegroundColor Red
}
exit $rc
