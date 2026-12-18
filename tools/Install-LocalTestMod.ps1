[CmdletBinding()]
param(
    [string] $Name = 'SEShipMcpDev',
    [string] $ModPath = (Join-Path $PSScriptRoot '../mod'),
    # Install while the game shows its main menu (no world loaded); reload the world afterwards.
    [switch] $AtMainMenu,
    # Validation only: switch cargo transfers on in the installed copy. The repository and the Workshop build
    # keep them off until the Survival validation in docs/lokale-test.md has passed.
    [switch] $EnableCargo
)

# Copies mod/Data, mod/Models and mod/Textures into the local Space Engineers mod folder, replacing an earlier copy.
# Run it from your own shell: folders written under %APPDATA% by sandboxed tools may not be visible to the game.

$ErrorActionPreference = 'Stop'

if (-not $AtMainMenu -and (Get-Process -Name 'SpaceEngineers' -ErrorAction SilentlyContinue)) {
    throw 'Space Engineers is running. Close the game, or leave the world for the main menu and use -AtMainMenu.'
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

if ($EnableCargo) {
    $operations = Join-Path $target 'Data/Scripts/SEShipMcp/ShipOperations.cs'
    $code = [System.IO.File]::ReadAllText($operations)
    $off = 'internal static readonly bool CargoTransfersValidated = false;'
    if (([regex]::Matches($code, [regex]::Escape($off))).Count -ne 1) {
        throw 'Could not find the cargo validation switch in the installed ShipOperations.cs.'
    }
    [System.IO.File]::WriteAllText($operations, $code.Replace($off, 'internal static readonly bool CargoTransfersValidated = true;'))
    Write-Warning 'Cargo transfers are ON in this local test copy only. Reinstall without -EnableCargo afterwards.'
}

$files = Get-ChildItem -LiteralPath $target -Recurse -File
Write-Output "Installed $($files.Count) files into $target"
$files | Where-Object { $_.Extension -in '.mwm', '.sbc', '.dds' } |
    ForEach-Object { Write-Output ("  {0}  {1:N0} bytes" -f $_.FullName.Substring($target.Length + 1), $_.Length) }
