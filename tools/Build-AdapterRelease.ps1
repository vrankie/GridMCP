[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^v\d+\.\d+\.\d+$')] [string] $Version,
    [string] $ServerPath = (Join-Path $PSScriptRoot '../server'),
    [string] $OutPath = (Join-Path $PSScriptRoot '../dist')
)

# Packs the local MCP adapter for a GitHub release: dist/GridMCP-adapter-<version>.zip with one top folder,
# GridMCP-adapter, holding the server source, protocol, skill, tests, the companion folder and the license.

$ErrorActionPreference = 'Stop'

$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$server = (Resolve-Path -LiteralPath $ServerPath).Path
New-Item -ItemType Directory -Force -Path $OutPath | Out-Null
$out = (Resolve-Path -LiteralPath $OutPath).Path
$stage = Join-Path $out 'GridMCP-adapter'
$zip = Join-Path $out "GridMCP-adapter-$Version.zip"
foreach ($path in $stage, $zip) {
    if (Test-Path -LiteralPath $path) {
        Remove-Item -LiteralPath $path -Recurse -Force
    }
}

New-Item -ItemType Directory -Path $stage | Out-Null
Get-ChildItem -LiteralPath $server -Recurse -File |
    Where-Object { $_.FullName -notmatch '[\\/]__pycache__[\\/]' -and $_.Extension -ne '.pyc' } |
    ForEach-Object {
        $relative = $_.FullName.Substring($server.Length + 1)
        $dest = Join-Path $stage $relative
        New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $dest
    }
Copy-Item -LiteralPath (Join-Path $root 'LICENSE') -Destination $stage
$companion = Join-Path $stage 'companion'
New-Item -ItemType Directory -Path $companion | Out-Null
# Only the template: never a character, memory or client configuration written by the wizard.
foreach ($name in 'README.md', 'AGENTS.md', 'CLAUDE.md', 'character.example.md', 'setup.py', 'test_setup.py', '.gitignore') {
    Copy-Item -LiteralPath (Join-Path $root "companion/$name") -Destination $companion
}
Set-Content -LiteralPath (Join-Path $stage 'VERSION') -Value $Version -NoNewline

Compress-Archive -Path $stage -DestinationPath $zip
Remove-Item -LiteralPath $stage -Recurse -Force

$hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Output ("Built {0} ({1:N0} bytes)" -f $zip, (Get-Item -LiteralPath $zip).Length)
Write-Output "SHA256 $hash"
