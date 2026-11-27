# DiskLens installer for Windows.
#   irm https://raw.githubusercontent.com/sayyedscholar/disklens/main/install.ps1 | iex
$ErrorActionPreference = 'Stop'

$repo  = 'sayyedscholar/disklens'
$asset = 'disklens-windows-x86_64.exe'
$dir   = Join-Path $env:LOCALAPPDATA 'Programs\DiskLens'
$exe   = Join-Path $dir 'disklens.exe'
$base  = "https://github.com/$repo/releases/latest/download"

New-Item -ItemType Directory -Force -Path $dir | Out-Null

Write-Host "Downloading $asset ..."
Invoke-WebRequest -Uri "$base/$asset" -OutFile $exe -UseBasicParsing

$sumFile = Join-Path $env:TEMP 'disklens.sha256'
$haveSum = $false
try {
  Invoke-WebRequest -Uri "$base/$asset.sha256" -OutFile $sumFile -UseBasicParsing -ErrorAction Stop
  $haveSum = $true
} catch {
  Write-Host "No checksum published, skipping verification."
}

if ($haveSum) {
  $expected = ((Get-Content $sumFile -Raw) -split '\s+')[0].Trim().ToLower()
  $actual = (Get-FileHash $exe -Algorithm SHA256).Hash.ToLower()
  Remove-Item $sumFile -Force -ErrorAction SilentlyContinue
  if ($expected -ne $actual) {
    Remove-Item $exe -Force -ErrorAction SilentlyContinue
    throw "Checksum mismatch. Nothing was installed."
  }
  Write-Host "Checksum verified."
}

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
if ($userPath -notlike "*$dir*") {
  $newPath = if ($userPath.TrimEnd(';')) { "$($userPath.TrimEnd(';'));$dir" } else { $dir }
  [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
  Write-Host "Added $dir to your user PATH. Open a new terminal to use it."
}

& $exe --version
Write-Host "Installed $exe"
