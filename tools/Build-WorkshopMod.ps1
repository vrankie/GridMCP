[CmdletBinding()]
param(
    [string] $Name = 'GridMCP',
    [string] $ModPath = (Join-Path $PSScriptRoot '../mod'),
    [string] $WorkshopPath = (Join-Path $PSScriptRoot '../workshop'),
    [string] $OutPath = (Join-Path $PSScriptRoot '../dist'),
    # Also copy the build into %APPDATA%\SpaceEngineers\Mods\<Name>, ready for the in-game Publish button.
    # Run that from your own shell: folders written under %APPDATA% by sandboxed tools may not be visible to the game.
    [switch] $Install,
    # With -Install: allow the game to be open at its main menu (no world loaded), where Publish is found.
    [switch] $AtMainMenu
)

# Assembles the Steam Workshop / mod.io upload folder for the mod:
#   <Name>/Data, <Name>/Models, <Name>/Textures and <Name>/thumb.jpg
# Official publishing notes: https://spaceengineers.wiki.gg/wiki/Modding/Tutorials/Creating_And_Uploading_Mods
# (Data folder required; thumb.jpg or thumb.png in the root, under 1 MB, at least 512 x 288 for mod.io) and
# https://spaceengineers.wiki.gg/wiki/Modding/Official_Mod_Policy (no plugins, DLLs or executables).

$ErrorActionPreference = 'Stop'

& (Join-Path $PSScriptRoot 'Test-ModAssets.ps1') -ModPath $ModPath | Write-Output

$source = (Resolve-Path -LiteralPath $ModPath).Path
$thumb = Join-Path (Resolve-Path -LiteralPath $WorkshopPath).Path 'thumb.jpg'
if (-not (Test-Path -LiteralPath $thumb -PathType Leaf)) {
    throw "Missing $thumb (create it with tools/blender/make_thumbnail.py)"
}

New-Item -ItemType Directory -Force -Path $OutPath | Out-Null
$target = Join-Path (Resolve-Path -LiteralPath $OutPath).Path $Name
if (Test-Path -LiteralPath $target) {
    Remove-Item -LiteralPath $target -Recurse -Force
}
New-Item -ItemType Directory -Path $target | Out-Null
foreach ($part in 'Data', 'Models', 'Textures') {
    Copy-Item -LiteralPath (Join-Path $source $part) -Destination $target -Recurse
}
Copy-Item -LiteralPath $thumb -Destination $target

# Only definitions, scripts, models, textures and the thumbnail may be uploaded.
$allowed = '.sbc', '.cs', '.mwm', '.dds', '.jpg'
$files = Get-ChildItem -LiteralPath $target -Recurse -File
$unexpected = @($files | Where-Object { $_.Extension.ToLowerInvariant() -notin $allowed })
if ($unexpected.Count -gt 0) {
    throw "Unexpected files in the upload: $($unexpected.FullName -join ', ')"
}
$thumbFile = Get-Item -LiteralPath (Join-Path $target 'thumb.jpg')
if ($thumbFile.Length -ge 1MB) {
    throw "thumb.jpg is $($thumbFile.Length) bytes; Steam requires less than 1 MB."
}
Add-Type -AssemblyName System.Drawing
$image = [System.Drawing.Image]::FromFile($thumbFile.FullName)
try {
    if ($image.Width -lt 512 -or $image.Height -lt 288) {
        throw "thumb.jpg is $($image.Width) x $($image.Height); mod.io requires at least 512 x 288."
    }
    $size = "$($image.Width) x $($image.Height)"
}
finally {
    $image.Dispose()
}

$total = ($files | Measure-Object -Property Length -Sum).Sum
Write-Output ("Built {0}: {1} files, {2:N0} bytes, thumbnail {3}" -f $target, $files.Count, $total, $size)
$files | Sort-Object FullName | ForEach-Object {
    Write-Output ("  {0}  {1:N0} bytes" -f $_.FullName.Substring($target.Length + 1), $_.Length)
}

if ($Install) {
    if (-not $AtMainMenu -and (Get-Process -Name 'SpaceEngineers' -ErrorAction SilentlyContinue)) {
        throw 'Space Engineers is running. Close the game, or leave the world for the main menu and use -AtMainMenu.'
    }
    $local = Join-Path $env:APPDATA "SpaceEngineers/Mods/$Name"
    New-Item -ItemType Directory -Force -Path $local | Out-Null
    # Keep modinfo.sbmi: the game writes it on the first publish and needs it to update the same Workshop item.
    foreach ($part in 'Data', 'Models', 'Textures') {
        $to = Join-Path $local $part
        if (Test-Path -LiteralPath $to) {
            Remove-Item -LiteralPath $to -Recurse -Force
        }
        Copy-Item -LiteralPath (Join-Path $target $part) -Destination $local -Recurse
    }
    Copy-Item -LiteralPath (Join-Path $target 'thumb.jpg') -Destination $local -Force
    # Restore the backup in workshop/ when the local copy is missing, so an update reaches the same item.
    $info = Join-Path $local 'modinfo.sbmi'
    $backup = Join-Path $WorkshopPath 'modinfo.sbmi'
    if (-not (Test-Path -LiteralPath $info) -and (Test-Path -LiteralPath $backup)) {
        Copy-Item -LiteralPath $backup -Destination $info
    }
    $kept = if (Test-Path -LiteralPath $info) { ' (with modinfo.sbmi: Publish updates the existing item)' } else { ' (no modinfo.sbmi: Publish creates a new item)' }
    Write-Output "Installed into $local$kept"
}
