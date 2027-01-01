# Local installation only. No modification of existing client configuration.
param([Parameter(Mandatory)][string]$Directory,[string]$NX=$env:UGII_BASE_DIR,[string]$Project,[string]$Https,[switch]$Live,
      [ValidateSet('WorkBuddy','Antigravity','DeepSeek','Doubao','CLI','MCP','All')][string]$Client='All')
$Client=@('WorkBuddy','Antigravity','DeepSeek','Doubao','CLI','MCP','All') -eq $Client | Select-Object -First 1
if ($Project -and $Client -notin 'WorkBuddy','Antigravity','All') { throw 'Project is only for WorkBuddy or Antigravity' }
if ($Https -and $Client -notin 'Doubao','All') { throw 'Https is only for Doubao' }
$ErrorActionPreference='Stop'
if (!(Test-Path -LiteralPath $Directory)) { New-Item -ItemType Directory -Path $Directory | Out-Null }
$root=(Resolve-Path -LiteralPath $Directory).Path
$venv=Join-Path $root '.venv'
if (Test-Path -LiteralPath $venv) { throw 'Use an empty destination or rerun configure.py with the existing environment.' }
python -c 'import sys;sys.exit(not (sys.version_info[:2]==(3,11) and sys.maxsize>2**32 and sys.platform=="win32"))'
if ($LASTEXITCODE) {throw 'Requires Windows Python 3.11 x64'}
python -m venv $venv
if ($LASTEXITCODE) {throw 'Failed to create virtual environment'}
$py=Join-Path $venv 'Scripts/python.exe'
& $py -m pip install -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) {throw 'Dependency installation failed'}
& $py -m pip check
if ($LASTEXITCODE) {throw 'Inconsistent virtual environment'}
$options=@('--client',$Client)
if($Live){$options+='--live'}
if($NX){$options+=@('--nx',$NX)}
if($Project){$options+=@('--project',$Project)}
if($Https){$options+=@('--https',$Https)}
& $py -B -X utf8 (Join-Path $PSScriptRoot 'configure.py') $root @options
if ($LASTEXITCODE) {throw 'Configuration failed. Existing files are never replaced.'}
& $py -B -X utf8 (Join-Path $PSScriptRoot 'gateway.py') --config (Join-Path $root 'local.json') nx_doctor
exit $LASTEXITCODE
