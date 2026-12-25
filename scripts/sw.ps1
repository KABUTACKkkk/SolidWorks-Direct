$ErrorActionPreference = 'Stop'
$python = Join-Path $HOME '.codex\venvs\solidworks-direct\Scripts\python.exe'
& $python -B -X utf8 (Join-Path $PSScriptRoot 'run.py') @args
exit $LASTEXITCODE
