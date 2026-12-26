$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if ($env:FFMPEG_BIN_DIR) {
    $ffmpegDir = $env:FFMPEG_BIN_DIR
} else {
    $cmd = Get-Command ffmpeg -ErrorAction Stop
    $ffmpegDir = Split-Path -Parent $cmd.Source
}

New-Item -ItemType Directory -Force -Path "packaging/ffmpeg" | Out-Null
Copy-Item (Join-Path $ffmpegDir "ffmpeg.exe") "packaging/ffmpeg/ffmpeg.exe" -Force
Copy-Item (Join-Path $ffmpegDir "ffprobe.exe") "packaging/ffmpeg/ffprobe.exe" -Force

uv sync
uv run pyinstaller --noconfirm --clean packaging/singsong-server.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }

$dest = "desktop/src-tauri/resources/singsong-server"
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
Copy-Item -Recurse "dist/singsong-server" $dest
Write-Host "Sidecar ready at $dest"
