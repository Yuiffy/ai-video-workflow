param(
    [string]$InstallRoot = 'F:\ai\video',
    [int]$Port = 8188,
    [string]$StudioRoot = 'F:\fworkspace\minimax-h3-comfyui-studio',
    [switch]$LegacyComfyUI
)
$ErrorActionPreference = 'Stop'
if (-not $LegacyComfyUI) {
    & (Join-Path $StudioRoot 'tools\start_tela_studio.ps1') -InstallRoot $InstallRoot -Port $Port
    return
}
$python = Join-Path $InstallRoot 'venv\Scripts\python.exe'
$comfy = Join-Path $InstallRoot 'ComfyUI'
$logs = Join-Path $InstallRoot 'logs'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath (Join-Path $comfy 'main.py'))) {
    throw "MiniMax H3 installation not found under $InstallRoot"
}
try {
    $null = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/system_stats" -TimeoutSec 3
    Write-Output "ComfyUI is already running: http://127.0.0.1:$Port/h3_easy/app"
    return
} catch [System.Net.Http.HttpRequestException] {
} catch [System.Threading.Tasks.TaskCanceledException] {
}
New-Item -ItemType Directory -Path $logs -Force | Out-Null
$env:H3_AUTH_DIRECTORY = Join-Path $InstallRoot 'private'
$env:HF_HOME = Join-Path $InstallRoot 'cache\huggingface'
$env:TORCH_HOME = Join-Path $InstallRoot 'cache\torch'
$env:TEMP = Join-Path $InstallRoot 'cache\temp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stdout = Join-Path $logs "comfy-$stamp.stdout.log"
$stderr = Join-Path $logs "comfy-$stamp.stderr.log"
$arguments = @(
    '-u', 'main.py', '--listen', '127.0.0.1', '--port', "$Port",
    '--fast-disk', '--cache-none', '--disable-pinned-memory',
    '--async-offload', '1', '--reserve-vram', '2', '--disable-partner-nodes'
)
$process = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $comfy -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
Write-Output "MiniMax H3 starting (PID $($process.Id)): http://127.0.0.1:$Port/h3_easy/app"
Write-Output "Log: $stderr"
