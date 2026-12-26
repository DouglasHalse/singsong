$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "Installing SingSong dependencies..."
uv sync
if ($LASTEXITCODE -ne 0) { throw "uv sync failed." }

$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $pythonw)) {
    throw "pythonw.exe was not found at $pythonw"
}

$shell = New-Object -ComObject WScript.Shell
$links = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "SingSong.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "SingSong.lnk")
)
foreach ($linkPath in $links) {
    $shortcut = $shell.CreateShortcut($linkPath)
    $shortcut.TargetPath = $pythonw
    $shortcut.Arguments = "-m singsong.launch"
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = "Start SingSong and open the host page"
    $shortcut.Save()
    Write-Host "Created $linkPath"
}
Write-Host "Done. Double-click the SingSong shortcut to start."
