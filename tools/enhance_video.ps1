param(
    [Parameter(Mandatory=$true)][string]$InputVideo,
    [Parameter(Mandatory=$true)][string]$OutputVideo,
    [int]$Width = 1920,
    [int]$Height = 1080,
    [double]$Denoise = 0,
    [double]$Deblur = 0,
    [int]$MaxFrames = 0,
    [string]$PythonPath = 'F:/ai/video/venv/Scripts/python.exe',
    [string]$DependencyPath = 'F:/ai/video/vfx-deps',
    [string]$FFmpeg = 'ffmpeg',
    [string]$FFprobe = 'ffprobe'
)
$ErrorActionPreference = 'Stop'
$taskInput = (Resolve-Path -LiteralPath $InputVideo).Path
$taskOutput = [System.IO.Path]::GetFullPath($OutputVideo)
$taskOldPythonPath = $env:PYTHONPATH
$taskExitCode = 1
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    if ($DependencyPath) {
        $taskDeps = (Resolve-Path -LiteralPath $DependencyPath).Path
        $env:PYTHONPATH = $taskDeps + [System.IO.Path]::PathSeparator + $taskOldPythonPath
    }
    $taskArgs = @('-m', 'src.video_enhance', $taskInput, $taskOutput,
        '--width', "$Width", '--height', "$Height", '--denoise', $Denoise.ToString([cultureinfo]::InvariantCulture),
        '--deblur', $Deblur.ToString([cultureinfo]::InvariantCulture), '--max-frames', "$MaxFrames",
        '--ffmpeg', $FFmpeg, '--ffprobe', $FFprobe)
    & $PythonPath @taskArgs
    $taskExitCode = $LASTEXITCODE
} finally {
    $env:PYTHONPATH = $taskOldPythonPath
    Pop-Location
}
if ($taskExitCode -ne 0) { throw "Video enhancement failed with exit code $taskExitCode" }
