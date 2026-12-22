# Manual Quality Gates Script for Phase 1 Foundation (DEV04, DEV05, DEV07, P1-AC14, F09, FA08)
# Strictly fail-fast on every external command exit code; never prints PASS if any gate fails.
param(
    [string]$SimulateFailCommand = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Invoke-QualityGate {
    param(
        [Parameter(Mandatory = $true)][string]$GateName,
        [Parameter(Mandatory = $true)][scriptblock]$Command
    )

    Write-Host "=== $GateName ==="
    $global:LASTEXITCODE = 0
    try {
        & $Command
        $exitCode = $global:LASTEXITCODE
    }
    catch {
        [Console]::Error.WriteLine("GATE FAILED [$GateName]: $($_.Exception.Message)")
        exit 1
    }

    if ($null -ne $exitCode -and $exitCode -ne 0) {
        [Console]::Error.WriteLine("GATE FAILED [$GateName] with exit code $exitCode. Halting immediately.")
        exit $exitCode
    }
}

if ($SimulateFailCommand -ne "") {
    Invoke-QualityGate -GateName "Simulated Failing External Command (F09 Regression)" -Command {
        cmd /c $SimulateFailCommand
    }
}

Invoke-QualityGate -GateName "1a. Ruff Format Check" -Command {
    uv run --no-sync ruff format --check core backend worker scripts
}

Invoke-QualityGate -GateName "1b. Ruff Lint Check" -Command {
    uv run --no-sync ruff check core backend worker scripts
}

Invoke-QualityGate -GateName "2. Python Static Typecheck (mypy)" -Command {
    uv run --no-sync mypy core/src backend/src worker/src
}

Invoke-QualityGate -GateName "3. Pytest (Core + Backend + Worker)" -Command {
    uv run --no-sync pytest -v
}

Invoke-QualityGate -GateName "4. Core CLI Isolation Smoke" -Command {
    uv run --no-sync vieval-core check-isolation
}

Invoke-QualityGate -GateName "5a. Export OpenAPI Schema" -Command {
    uv run --no-sync python scripts/export_openapi.py
}

Invoke-QualityGate -GateName "5b. Generate TypeScript API Types" -Command {
    corepack pnpm --filter vieval-frontend gen:api
}

Invoke-QualityGate -GateName "6a. Frontend TypeScript Check" -Command {
    corepack pnpm --filter vieval-frontend typecheck
}

Invoke-QualityGate -GateName "6b. Frontend ESLint" -Command {
    corepack pnpm --filter vieval-frontend lint
}

Invoke-QualityGate -GateName "6c. Frontend Vitest" -Command {
    corepack pnpm --filter vieval-frontend test
}

Invoke-QualityGate -GateName "6d. Frontend Production Build" -Command {
    corepack pnpm --filter vieval-frontend build
}

Write-Host "=== Phase 1 Local Quality Gates PASSED ==="
exit 0
