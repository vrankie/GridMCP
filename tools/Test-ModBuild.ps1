[CmdletBinding()]
param(
    [string] $GamePath = (Join-Path ${env:ProgramFiles(x86)} 'Steam/steamapps/common/SpaceEngineers'),
    [string] $ScriptsPath = (Join-Path $PSScriptRoot '../mod/Data/Scripts/SEShipMcp'),
    [string] $FrameworkPath = (Join-Path ${env:ProgramFiles(x86)} 'Reference Assemblies/Microsoft/Framework/.NETFramework/v4.7.1'),
    # Optional: keep the compiled assembly here, for example to compare its game API references.
    [string] $KeepAssembly
)

$ErrorActionPreference = 'Stop'

$gameBin = (Resolve-Path -LiteralPath (Join-Path $GamePath 'Bin64')).Path
$framework = (Resolve-Path -LiteralPath $FrameworkPath).Path
$sources = @(Get-ChildItem -LiteralPath $ScriptsPath -Filter '*.cs' -File -Recurse | Sort-Object FullName)
if ($sources.Count -eq 0) {
    throw "No C# sources found in $ScriptsPath"
}

$dotnet = (Get-Command dotnet.exe -CommandType Application).Source
$sdkVersion = & $dotnet --version
if ($LASTEXITCODE -ne 0) {
    throw 'The .NET SDK could not be located.'
}
$sdkPattern = '^' + [regex]::Escape($sdkVersion) + ' \[(.+)\]$'
$sdkLine = & $dotnet --list-sdks | Where-Object { $_ -match $sdkPattern } | Select-Object -First 1
if ($LASTEXITCODE -ne 0 -or $sdkLine -notmatch $sdkPattern) {
    throw 'Install a .NET SDK with Roslyn.'
}
$sdkRoot = $Matches[1]
$csc = (Resolve-Path -LiteralPath (Join-Path $sdkRoot "$sdkVersion/Roslyn/bincore/csc.dll")).Path

$frameworkReferences = @('mscorlib', 'System', 'System.Core', 'System.Xml', 'System.Xml.Linq', 'Facades/netstandard')
$gameReferences = @(
    'Sandbox.Common', 'Sandbox.Game', 'SpaceEngineers.Game', 'SpaceEngineers.ObjectBuilders',
    'VRage', 'VRage.Audio', 'VRage.Game', 'VRage.Input', 'VRage.Library', 'VRage.Math',
    'ProtoBuf.Net', 'ProtoBuf.Net.Core'
)

$references = foreach ($name in $frameworkReferences) {
    (Resolve-Path -LiteralPath (Join-Path $framework "$name.dll")).Path
}
$references += foreach ($name in $gameReferences) {
    (Resolve-Path -LiteralPath (Join-Path $gameBin "$name.dll")).Path
}

$buildDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ('se-ship-mcp-compile-' + [guid]::NewGuid().ToString('N'))
[void] (New-Item -ItemType Directory -Path $buildDirectory)
$responsePath = Join-Path $buildDirectory 'compiler.rsp'
$outputPath = Join-Path $buildDirectory 'SEShipMcp.dll'
try {
    $options = @('/nologo', '/nostdlib+', '/target:library', '/langversion:6', '/warn:4', '/warnaserror+', "/out:`"$outputPath`"")
    $options += $references | ForEach-Object { "/reference:`"$_`"" }
    $options += $sources | ForEach-Object { "`"$($_.FullName)`"" }
    [System.IO.File]::WriteAllLines($responsePath, [string[]] $options)

    & $dotnet exec $csc '/noconfig' "@$responsePath"
    if ($LASTEXITCODE -ne 0) {
        throw "C# compilation failed with exit code $LASTEXITCODE."
    }
    Write-Output "Compiled $($sources.Count) C# source file(s) against $gameBin."
    if ($KeepAssembly) {
        Copy-Item -LiteralPath $outputPath -Destination $KeepAssembly -Force
    }
}
finally {
    if (Test-Path -LiteralPath $outputPath) {
        Remove-Item -LiteralPath $outputPath
    }
    if (Test-Path -LiteralPath $responsePath) {
        Remove-Item -LiteralPath $responsePath
    }
    Remove-Item -LiteralPath $buildDirectory
}
