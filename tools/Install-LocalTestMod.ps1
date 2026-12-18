[CmdletBinding()]
param(
    [string] $Name = 'SEShipMcpDev',
    [string] $ModPath = (Join-Path $PSScriptRoot '../mod')
)

# Copies mod/Data, mod/Models and mod/Textures into the local Space Engineers mod folder, replacing an earlier copy.
# Run it from your own shell: folders written under %APPDATA% by sandboxed tools may not be visible to the game.

$ErrorActionPreference = 'Stop'

if (Get-Process -Name 'SpaceEngineers' -ErrorAction SilentlyContinue) {
    throw 'Space Engineers is running. Close the game first, then run this script again.'
}

$source = (Resolve-Path -LiteralPath $ModPath).Path
$target = Join-Path $env:APPDATA "SpaceEngineers/Mods/$Name"
New-Item -ItemType Directory -Force -Path $target | Out-Null

foreach ($part in 'Data', 'Models', 'Textures') {
    $from = Join-Path $source $part
    if (-not (Test-Path -LiteralPath $from -PathType Container)) {
        throw "Missing $from"
    }
    $to = Join-Path $target $part
    if (Test-Path -LiteralPath $to) {
        Remove-Item -LiteralPath $to -Recurse -Force
    }
    Copy-Item -LiteralPath $from -Destination $target -Recurse
}

$files = Get-ChildItem -LiteralPath $target -Recurse -File
Write-Output "Installed $($files.Count) files into $target"
$files | Where-Object { $_.Extension -in '.mwm', '.sbc', '.dds' } |
    ForEach-Object { Write-Output ("  {0}  {1:N0} bytes" -f $_.FullName.Substring($target.Length + 1), $_.Length) }
