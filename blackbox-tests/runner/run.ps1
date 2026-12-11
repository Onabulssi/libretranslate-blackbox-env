<#
.SYNOPSIS
  Run the suite in a container that can reach the service only over the network.

.DESCRIPTION
  Builds the runner image, then runs pytest in a container attached to -Network
  (default lt-edge), with the operator's handoff folder mounted read-only.
  Reports are written to .\reports. Extra arguments go to pytest.

.EXAMPLE
  .\runner\run.ps1 -Handoff ..\LibreTranslate\blackbox_env\handoff
.EXAMPLE
  .\runner\run.ps1 -Handoff C:\handoffs\staging -Network bridge -Target staging -- -m auth

  Put pytest arguments after "--" so PowerShell passes them through untouched.
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Mandatory = $true)][string]$Handoff,
    [string]$Network = "lt-edge",
    [string]$Target = "local-docker",
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$PytestArgs
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$handoffPath = (Resolve-Path $Handoff).Path
if (-not (Test-Path (Join-Path $handoffPath "handoff.env"))) {
    throw "No handoff.env in $handoffPath"
}

docker build --quiet --tag lt-blackbox-runner --file (Join-Path $root "runner\Dockerfile") $root | Out-Null
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$reports = Join-Path $root "reports"
New-Item -ItemType Directory -Force $reports | Out-Null

$envArgs = @("-e", "LT_TARGET=$Target")
if ($env:LT_ALLOW_DESTRUCTIVE) { $envArgs += @("-e", "LT_ALLOW_DESTRUCTIVE=$env:LT_ALLOW_DESTRUCTIVE") }
if (-not $PytestArgs) { $PytestArgs = @() }

docker run --rm --network $Network `
    -v "${handoffPath}:/handoff:ro" `
    -v "${reports}:/suite/reports" `
    @envArgs lt-blackbox-runner @PytestArgs
exit $LASTEXITCODE
