param(
    [string]$OutputRoot = 'artifacts/reproduced',
    [ValidateRange(1, 12)][int]$Jobs = 6,
    [ValidateRange(1, 300)][int]$McpRequestTimeoutSeconds = 30
)

$ErrorActionPreference = 'Stop'
$previousTimeout = [Environment]::GetEnvironmentVariable('TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS')
$previousPowerState = [uint32]0
Push-Location (Join-Path $PSScriptRoot '..')
try {
    $env:TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS = "$McpRequestTimeoutSeconds"
    Write-Output "Reproduction settings: jobs=$Jobs, MCP request timeout=${McpRequestTimeoutSeconds}s"
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        if (-not ('TxAgentReproductionPower' -as [type])) {
            Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;

public static class TxAgentReproductionPower
{
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
        }
        # ES_CONTINUOUS | ES_SYSTEM_REQUIRED. Leave the display idle policy alone.
        $previousPowerState = [TxAgentReproductionPower]::SetThreadExecutionState(2147483649)
        if ($previousPowerState -eq 0) {
            Write-Warning 'Windows declined the keep-awake request. Idle standby can interrupt this run.'
        } else {
            Write-Output 'Windows keep-awake request active for this reproduction'
        }
    }
    if (-not [IO.Path]::IsPathRooted($OutputRoot)) {
        $OutputRoot = Join-Path (Get-Location) $OutputRoot
    }
    if (Test-Path -LiteralPath $OutputRoot) { throw "Use a new output directory: $OutputRoot" }
    $source = Join-Path $OutputRoot 'evaluations'
    $audit = Join-Path $OutputRoot 'audit'
    uv run --locked python scripts/regenerate_evaluations.py --specs evaluation-specs --out $source
    if ($LASTEXITCODE -ne 0) { throw 'Source evaluation failed' }
    uv run --locked python scripts/audit2.py --source $source --out $audit --jobs $Jobs
    if ($LASTEXITCODE -ne 0) { throw 'Audit execution failed' }

    $ledger = Join-Path $audit 'results.jsonl'
    $readme = [IO.File]::ReadAllText((Join-Path (Get-Location) 'README.md'))
    $readme = $readme.Replace("`r`n", "`n")
    $mismatches = @()
    foreach ($table in @('headline', 'compound')) {
        $script = "scripts/${table}_table.py"
        $lines = @(uv run --locked python $script $ledger)
        if ($LASTEXITCODE -ne 0) { throw "$table table generation failed" }
        $actual = $lines -join "`n"
        $actualPath = Join-Path $OutputRoot "$table.md"
        [IO.File]::WriteAllText($actualPath, "$actual`n")
        $name = [regex]::Escape($table)
        $match = [regex]::Match($readme, "(?s)<!-- BEGIN $name TABLES -->\n(.*?)\n<!-- END $name TABLES -->")
        if (-not $match.Success) { throw "README table markers missing for $table" }
        $expected = $match.Groups[1].Value
        if ($actual -cne $expected) {
            $expectedPath = Join-Path $OutputRoot "$table-readme.md"
            [IO.File]::WriteAllText($expectedPath, "$expected`n")
            git diff --no-index -- $expectedPath $actualPath
            $mismatches += $table
        } else {
            Write-Output "README matched exactly: $table (line endings normalized)"
        }
    }
    if ($mismatches.Count) { throw "README differences: $($mismatches -join ', ')" }
} finally {
    if ($previousPowerState -ne 0) {
        if ([TxAgentReproductionPower]::SetThreadExecutionState($previousPowerState) -eq 0) {
            Write-Warning 'Windows did not restore the previous execution state'
        }
    }
    [Environment]::SetEnvironmentVariable('TXAGENT_MCP_REQUEST_TIMEOUT_SECONDS', $previousTimeout)
    Pop-Location
}
