<#
Local mode runner: the whole app without Docker (SQLite + in-process jobs).
Use this when Docker Desktop is not available. Docker (`make up`) stays the main setup.

  .\scripts\local.ps1 setup     # create backend\.venv, install Python + npm packages
  .\scripts\local.ps1 migrate   # create/upgrade the SQLite database (backend\data\local.db)
  .\scripts\local.ps1 seed      # demo users + synthetic schemes + demo data
  .\scripts\local.ps1 real      # publish the real, source-verified schemes (non-destructive)
  .\scripts\local.ps1 ingest    # ingest the synthetic GR PDFs -> needs_review drafts
  .\scripts\local.ps1 api       # FastAPI on http://localhost:8000  (keep running)
  .\scripts\local.ps1 web       # Vite on http://localhost:5173    (second terminal)
  .\scripts\local.ps1 test      # all backend + frontend tests
  .\scripts\local.ps1 lint      # ruff + mypy + eslint + tsc
  .\scripts\local.ps1 eval      # python scripts\evaluate.py --all
  .\scripts\local.ps1 jobs      # run the daily jobs once (emails, purge, GR change check)
  .\scripts\local.ps1 reset     # DELETE the local database + stored files, then migrate
  .\scripts\local.ps1 demo      # reset + seed + ingest: a clean viva demo (stop "api" first)
#>
param([Parameter(Mandatory = $true)][string]$Command)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Py = Join-Path $Backend ".venv\Scripts\python.exe"

# Synthetic demo password: taken from .env.example unless already set.
if (-not $env:SEED_DEMO_PASSWORD) {
    $line = Select-String -Path (Join-Path $Root ".env.example") -Pattern "^SEED_DEMO_PASSWORD=" | Select-Object -First 1
    if ($line) { $env:SEED_DEMO_PASSWORD = $line.Line.Split("=", 2)[1] }
}
$env:PYTHONPATH = $Backend

function Invoke-Checked([scriptblock]$Block) {
    # Tools like alembic log to stderr; Windows PowerShell 5.1 would treat that as an
    # error under "Stop". So only the exit code decides success here.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { & $Block 2>&1 | ForEach-Object { "$_" } } finally { $ErrorActionPreference = $previous }
    if ($LASTEXITCODE -ne 0) { throw "Command failed with exit code $LASTEXITCODE" }
}

switch ($Command) {
    "setup" {
        Push-Location $Backend
        if (-not (Test-Path $Py)) { Invoke-Checked { python -m venv .venv } }
        Invoke-Checked { & $Py -m pip install --upgrade pip -q }
        Invoke-Checked { & $Py -m pip install -e ".[dev,ml]" -q }
        Pop-Location
        Push-Location $Frontend; Invoke-Checked { npm ci --no-audit --no-fund }; Pop-Location
    }
    "migrate" { Push-Location $Backend; Invoke-Checked { & $Py -m alembic upgrade head }; Pop-Location }
    "seed" {
        Push-Location $Backend
        Invoke-Checked { & $Py -m alembic upgrade head }
        Invoke-Checked { & $Py (Join-Path $Root "scripts\seed_demo.py") }
        Pop-Location
    }
    "real" {
        Push-Location $Backend
        Invoke-Checked { & $Py -m alembic upgrade head }
        Invoke-Checked { & $Py (Join-Path $Root "scripts\load_real_schemes.py") }
        Pop-Location
    }
    "ingest" {
        Push-Location $Backend
        Invoke-Checked { & $Py -m alembic upgrade head }
        Invoke-Checked { & $Py (Join-Path $Root "scripts\ingest_grs.py") --synthetic-demo }
        Pop-Location
    }
    "api" { Push-Location $Backend; & $Py -m uvicorn app.main:app --port 8000 --reload; Pop-Location }
    "web" { Push-Location $Frontend; npm run dev; Pop-Location }
    "test" {
        Push-Location $Backend; Invoke-Checked { & $Py -m pytest -p no:cacheprovider }; Pop-Location
        Push-Location $Frontend; Invoke-Checked { npm test }; Pop-Location
    }
    "lint" {
        Push-Location $Backend
        Invoke-Checked { & $Py -m ruff check --config pyproject.toml . ..\scripts }
        Invoke-Checked { & $Py -m ruff format --check --config pyproject.toml . ..\scripts }
        Invoke-Checked { & $Py -m mypy app }
        Pop-Location
        Push-Location $Frontend; Invoke-Checked { npm run lint }; Invoke-Checked { npm run typecheck }; Pop-Location
    }
    "jobs" { Push-Location $Backend; Invoke-Checked { & $Py (Join-Path $Root "scripts\run_jobs.py") }; Pop-Location }
    { $_ -in "reset", "demo" } {
        # Local demo data only: backend\data\local.db and the encrypted uploads in backend\data\storage.
        $Db = Join-Path $Backend "data\local.db"
        $Storage = Join-Path $Backend "data\storage"
        if (Test-Path $Db) {
            try { Remove-Item $Db -Force -ErrorAction Stop }
            catch { throw "The local database is in use. Stop the API server (.\scripts\local.ps1 api, Ctrl+C) and run this again." }
        }
        if (Test-Path $Storage) { Get-ChildItem $Storage -Recurse -File | Remove-Item -Force }
        Push-Location $Backend
        Invoke-Checked { & $Py -m alembic upgrade head }
        if ($Command -eq "demo") {
            Invoke-Checked { & $Py (Join-Path $Root "scripts\seed_demo.py") }
            Invoke-Checked { & $Py (Join-Path $Root "scripts\ingest_grs.py") --synthetic-demo }
            Write-Output "Demo data ready. Start '.\scripts\local.ps1 api' and '.\scripts\local.ps1 web', then open http://localhost:5173 (script: docs\DEMO_SCRIPT.md)."
        }
        Pop-Location
    }
    "eval" { Push-Location $Backend; Invoke-Checked { & $Py (Join-Path $Root "scripts\evaluate.py") --all }; Pop-Location }
    default { throw "Unknown command '$Command'. See the comment at the top of scripts\local.ps1." }
}
