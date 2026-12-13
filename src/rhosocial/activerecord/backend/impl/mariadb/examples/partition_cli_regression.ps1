# src/rhosocial/activerecord/backend/impl/mariadb/examples/partition_cli_regression.ps1
<#
.SYNOPSIS
    Live CLI regression for MariaDB partition maintenance.

.DESCRIPTION
    Walks through the real backend CLI
    (``python -m rhosocial.activerecord.backend.impl.mariadb partition ...``)
    against a scratch table, printing every command before its output. It is
    the command-line counterpart of ``partition_maintenance_regression.py`` and
    doubles as a walkthrough of the CLI.

    The default is a dry run: the scratch table is created, the read-only
    commands (status, list, plan) run, and the table is dropped. ``-Apply`` also
    runs the DDL-bearing commands (apply, reorganize) against that scratch
    table. Every command's exit code is checked against the expected one: 0 for
    a valued answer, 1 for a refusal, 2 for no action, 3 for an operation this
    backend has no protocol for, and 4 for a usage answer.

    Connection settings come from the same ``MARIADB_*`` environment variables
    the CLI reads, so the printed commands never carry credentials.

.EXAMPLE
    $env:MARIADB_HOST='127.0.0.1'; $env:MARIADB_PORT='3306'
    $env:MARIADB_DATABASE='ar_partition_regression'
    $env:MARIADB_USER='root'; $env:MARIADB_PASSWORD='password'
    ./partition_cli_regression.ps1 -Apply
#>
[CmdletBinding()]
param(
    [switch]$Apply
)

$ErrorActionPreference = 'Stop'

$module = 'rhosocial.activerecord.backend.impl.mariadb'
$scratch = 'ar_mariadb_partition_cli_regression'
$stage = 'ar_mariadb_partition_cli_regression_stage'
$python = if ($env:PYTHON) { $env:PYTHON } else { 'python' }

$script:passed = 0
$script:skipped = 0
$script:failed = @()

function Write-Command {
    param([string[]]$Arguments)
    Write-Host ''
    Write-Host ('$ python -m {0} {1}' -f $module, ($Arguments -join ' ')) -ForegroundColor Cyan
}

function Invoke-Cli {
    param(
        [string[]]$Arguments,
        [int]$Expect = 0,
        [switch]$ApplyOnly
    )
    if ($ApplyOnly -and -not $Apply) {
        Write-Command -Arguments (@('partition') + $Arguments)
        Write-Host '# skipped (pass -Apply to run it)' -ForegroundColor DarkGray
        $script:skipped++
        return
    }
    $full = @('partition') + $Arguments
    Write-Command -Arguments $full
    & $python -m $module @full
    $code = $LASTEXITCODE
    if ($code -eq $Expect) {
        $script:passed++
    }
    else {
        $script:failed += ('{0} -> {1} (expected {2})' -f ($full -join ' '), $code, $Expect)
        Write-Host ('!! exit {0}, expected {1}' -f $code, $Expect) -ForegroundColor Red
    }
}

function Invoke-Sql {
    param([string]$Sql)
    Write-Host ''
    Write-Host ('$ python -m {0} query {1}' -f $module, $Sql) -ForegroundColor DarkCyan
    & $python -m $module query $Sql
    if ($LASTEXITCODE -ne 0) { throw "setup query failed with exit $LASTEXITCODE" }
}

function Clear-Scratch {
    & $python -m $module query "DROP TABLE IF EXISTS $scratch" | Out-Null
    & $python -m $module query "DROP TABLE IF EXISTS $stage" | Out-Null
}

Write-Host "CLI regression for $module" -ForegroundColor Green
Write-Host 'connection comes from the MARIADB_* environment variables'

Clear-Scratch
Invoke-Sql @"
CREATE TABLE $scratch (
  id BIGINT NOT NULL,
  created_at DATE NOT NULL,
  payload VARCHAR(255),
  KEY idx_created_at (created_at)
) PARTITION BY RANGE COLUMNS (created_at) (
  PARTITION p2026_01 VALUES LESS THAN ('2026-02-01'),
  PARTITION p2026_02 VALUES LESS THAN ('2026-03-01'))
"@
Invoke-Sql "CREATE TABLE $stage LIKE $scratch"
Invoke-Sql "ALTER TABLE $stage REMOVE PARTITIONING"

try {
    Invoke-Cli @('status')
    Invoke-Cli @('list', '--table', $scratch)
    # CREATE-side plan: `build` is the PARTITION BY fragment the CREATE TABLE
    # carries, so it prints a clause and has nothing to apply.
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'build', '--strategy', 'RANGE COLUMNS', '--key', 'created_at', '--definition', 'p2026_01=2026-02-01', '--definition', 'p2026_02=2026-03-01')
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'exchange', '--name', 'p2026_01', '--target-table', $stage)
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'exchange', '--name', 'p2026_01', '--target-table', $stage, '--yes')
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'add', '--definition', 'p2026_03=2026-05-01')
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'add', '--definition', 'p2026_03=2026-05-01', '--yes')
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'split', '--source', 'p2026_03', '--target', 'p2026_03a=2026-04-01', '--target', 'p2026_03b=2026-05-01')
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'split', '--source', 'p2026_03', '--target', 'p2026_03a=2026-04-01', '--target', 'p2026_03b=2026-05-01', '--yes')
    Invoke-Cli -Expect 4 @('reorganize', '--table', $scratch, '--name', 'p2026_03a', '--definition', 'p2026_03a1=2026-03-15', '--definition', 'p2026_03a2=2026-04-01')
    Invoke-Cli -ApplyOnly @('reorganize', '--table', $scratch, '--name', 'p2026_03a', '--definition', 'p2026_03a1=2026-03-15', '--definition', 'p2026_03a2=2026-04-01', '--yes')
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'drop', '--name', 'p2026_03b')
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'drop', '--name', 'p2026_03b', '--yes')
    Invoke-Cli -Expect 1 @('plan', '--table', $scratch, '--op', 'coalesce', '--count', '1')
    Invoke-Cli -Expect 3 @('plan', '--table', $scratch, '--op', 'merge', '--name', 'p2026_01', '--name', 'p2026_02')
    Invoke-Cli -Expect 1 @('plan', '--table', $scratch, '--op', 'attach', '--name', 'p2026_01')
    Invoke-Cli -Expect 2 @('plan', '--table', $scratch, '--op', 'drop')
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'remove_partitioning')
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'remove_partitioning', '--yes')
    Invoke-Cli @('list', '--table', $scratch)
    Invoke-Cli @('plan', '--table', $scratch, '--op', 'table_drop')
    # apply without --yes is a usage answer (exit 4): it prints the chain, runs nothing.
    Invoke-Cli -Expect 4 -ApplyOnly @('apply', '--table', $scratch, '--op', 'table_drop')
    Invoke-Cli -ApplyOnly @('apply', '--table', $scratch, '--op', 'table_drop', '--yes')
}
finally {
    Clear-Scratch
}

Write-Host ''
Write-Host ('summary: passed={0} skipped={1} failed={2}' -f $script:passed, $script:skipped, $script:failed.Count)
foreach ($failure in $script:failed) {
    Write-Host "  failure: $failure" -ForegroundColor Red
}
if ($script:failed.Count -gt 0) { exit 1 }
