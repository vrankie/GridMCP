[CmdletBinding()]
param(
    [string] $GamePath = (Join-Path ${env:ProgramFiles(x86)} 'Steam/steamapps/common/SpaceEngineers'),
    [string] $ModPath = (Join-Path $PSScriptRoot '../mod')
)

$ErrorActionPreference = 'Stop'

$mod = (Resolve-Path -LiteralPath $ModPath).Path
$content = (Resolve-Path -LiteralPath (Join-Path $GamePath 'Content')).Path
$files = Get-ChildItem -LiteralPath (Join-Path $mod 'Data') -Filter '*.sbc' -File -Recurse
$sizes = @{ SEShipMcpLarge = 'Large'; SEShipMcpSmall = 'Small' }
$builders = @{
    UpgradeModule = 'MyObjectBuilder_UpgradeModuleDefinition'
}
$seen = @{}

foreach ($file in $files) {
    $settings = [System.Xml.XmlReaderSettings]::new()
    $settings.DtdProcessing = [System.Xml.DtdProcessing]::Prohibit
    $reader = [System.Xml.XmlReader]::Create($file.FullName, $settings)
    try {
        $document = [System.Xml.XmlDocument]::new()
        $document.Load($reader)
    }
    finally {
        $reader.Dispose()
    }

    foreach ($definition in $document.SelectNodes('/Definitions/CubeBlocks/Definition')) {
        $subtype = [string] $definition.Id.SubtypeId
        if (-not $sizes.ContainsKey($subtype)) {
            continue
        }
        $type = [string] $definition.Id.TypeId
        $id = "$type/$subtype"
        if ($seen.ContainsKey($id)) {
            throw "Duplicate interface definition: $id"
        }
        if (-not $builders.ContainsKey($type) -or
            $definition.GetAttribute('type', 'http://www.w3.org/2001/XMLSchema-instance') -cne $builders[$type] -or
            $definition.CubeSize -cne $sizes[$subtype]) {
            throw "Unexpected builder or grid size for $id"
        }
        if ($definition.Size.x -cne '1' -or $definition.Size.y -cne '1' -or $definition.Size.z -cne '1') {
            throw "Expected a one-cell interface block for $id"
        }
        if ($type -ceq 'UpgradeModule') {
            $upgrades = $definition.SelectSingleNode('Upgrades')
            if ($null -eq $upgrades -or $upgrades.HasChildNodes -or $upgrades.HasAttributes -or
                $null -ne $definition.SelectSingleNode('ScreenAreas')) {
                throw "Expected no upgrade effects or LCD surfaces for $id"
            }
            $model = "Models\Cubes\$($sizes[$subtype].ToLowerInvariant())\$subtype.mwm"
            if ($definition.Model -cne $model -or
                $definition.GuiVisible -cne 'true' -or $definition.BlockPairName -cne 'SEShipMcpInterface') {
                throw "Expected a buildable interface with the mod's own model $model for $id"
            }
            if (-not (Test-Path -LiteralPath (Join-Path $mod $model) -PathType Leaf)) {
                throw "Missing mod model for ${id}: $model (export it with tools/blender/seut_prepare.py)"
            }
            $icon = "Textures\GUI\Icons\Cubes\$subtype.dds"
            if ($definition.Icon -cne $icon -or -not (Test-Path -LiteralPath (Join-Path $mod $icon) -PathType Leaf)) {
                throw "Expected the mod's own icon $icon for $id (render it with tools/blender/render_icons.py)"
            }
            # The model is a full cube: every face is airtight and fully mountable.
            $sides = @($definition.SelectNodes('MountPoints/MountPoint') | Where-Object {
                    $_.GetAttribute('StartX') -in '0', '0.0' -and $_.GetAttribute('StartY') -in '0', '0.0' -and
                    $_.GetAttribute('EndX') -in '1', '1.0' -and $_.GetAttribute('EndY') -in '1', '1.0'
                } | ForEach-Object { $_.GetAttribute('Side') } | Sort-Object -Unique)
            if ($definition.IsAirTight -cne 'true' -or
                (Compare-Object $sides @('Back', 'Bottom', 'Front', 'Left', 'Right', 'Top'))) {
                throw "Expected an airtight full cube with full mount points on all six sides for $id"
            }
        }
        $paths = @([string] $definition.Model, [string] $definition.Icon)
        $paths += @($definition.SelectNodes('BuildProgressModels/Model') | ForEach-Object { $_.GetAttribute('File') })
        foreach ($asset in $paths) {
            if ([string]::IsNullOrWhiteSpace($asset) -or [System.IO.Path]::IsPathRooted($asset) -or
                ($asset -split '[/\\]') -contains '..') {
                throw "Invalid asset reference for $id"
            }
            if (-not (Test-Path -LiteralPath (Join-Path $mod $asset) -PathType Leaf) -and
                -not (Test-Path -LiteralPath (Join-Path $content $asset) -PathType Leaf)) {
                throw "Missing asset for ${id}: $asset"
            }
        }
        $seen[$id] = $file.FullName
    }
}

foreach ($subtype in $sizes.Keys) {
    foreach ($type in $builders.Keys) {
        if (-not $seen.ContainsKey("$type/$subtype")) {
            throw "Missing interface definition: $type/$subtype"
        }
    }
}

Write-Output 'Validated both interface definitions and their referenced assets.'
