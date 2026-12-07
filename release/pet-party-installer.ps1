param(
    [ValidatePattern('^(latest|v[0-9]+\.[0-9]+\.[0-9]+)$')]
    [string]$Version = 'latest',
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\PetParty'),
    [switch]$NoPathChange
)
$ErrorActionPreference = 'Stop'
if (-not [Environment]::Is64BitOperatingSystem) {
    throw 'Pet Party requires 64-bit Windows.'
}

$repository = 'https://github.com/kelsierbot/pet-party-for-herdr'
$base = if ($Version -eq 'latest') { "$repository/releases/latest/download" }
        else { "$repository/releases/download/$Version" }
$archiveName = 'pet-party-windows-x64.zip'
$scratch = Join-Path ([IO.Path]::GetTempPath()) ('pet-party-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $scratch | Out-Null
try {
    $archive = Join-Path $scratch $archiveName
    $sum = Join-Path $scratch 'checksum'
    Invoke-WebRequest "$base/$archiveName" -UseBasicParsing -OutFile $archive
    Invoke-WebRequest "$base/$archiveName.sha256" -UseBasicParsing -OutFile $sum
    $pieces = ((Get-Content $sum -Raw).Trim() -split '\s+')
    if ($pieces.Length -ne 2 -or $pieces[1] -ne $archiveName -or
        (Get-FileHash -Algorithm SHA256 $archive).Hash -ine $pieces[0]) {
        throw 'The release archive did not pass its SHA-256 check.'
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $scratch
    $source = Join-Path $scratch 'pet-party.exe'
    & $source --version | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'The Pet Party executable did not start.' }
    $InstallDir = [IO.Path]::GetFullPath($InstallDir)
    New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
    Copy-Item -LiteralPath $source -Destination (Join-Path $InstallDir 'pet-party.exe') -Force
    if (-not $NoPathChange) {
        $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
        if (($userPath -split ';') -notcontains $InstallDir) {
            $newPath = (@($userPath, $InstallDir) | Where-Object { $_ }) -join ';'
            [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
        }
    }
    Write-Output "Installed Pet Party in $InstallDir. Open a terminal and run pet-party setup."
} finally {
    Remove-Item -LiteralPath $scratch -Recurse -Force
}
