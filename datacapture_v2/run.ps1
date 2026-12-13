param([ValidateSet('zh','ja','en')][string]$Lang = 'zh')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$localPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$referencePython = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv313\Scripts\python.exe'
if (Test-Path -LiteralPath $localPython) { $runtime = $localPython }
elseif (Test-Path -LiteralPath $referencePython) { $runtime = $referencePython }
else { $runtime = 'python' }
& $runtime (Join-Path $PSScriptRoot 'app.py') --lang $Lang
exit $LASTEXITCODE
