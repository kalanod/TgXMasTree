param(
    [string] $Python = 'python',
    [string] $FfmpegBin = (Split-Path (Get-Command ffmpeg.exe).Source)
)

$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path $PSScriptRoot
$output = Join-Path $root 'dist'
$work = Join-Path $root 'build/windows'
$staging = Join-Path $work 'staging'
$bundleName = 'tgtree-windows-x64'
$bundle = Join-Path $staging $bundleName

$ffmpegLicense = Join-Path (Split-Path $FfmpegBin) 'LICENSE'
foreach ($file in @((Join-Path $FfmpegBin 'ffmpeg.exe'), (Join-Path $FfmpegBin 'ffprobe.exe'), $ffmpegLicense)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required file missing: $file" }
}

Push-Location $root
try {
    New-Item -ItemType Directory -Force -Path $work, $output | Out-Null
    & $Python -c "import struct, platform; assert platform.machine().lower() in ('amd64', 'x86_64') and struct.calcsize('P') == 8, 'AMD64 Python required'"
    & $Python -m PyInstaller --noconfirm --onedir --name $bundleName --paths src `
        --workpath $work --specpath $work --distpath $staging `
        --add-data "$root/src/app/static:app/static" --add-data "$root/src/app/templates:app/templates" `
        --add-data "$root/src/app/scene_layout.json:app" `
        --add-data "$root/src/app/db/migrations/env.py:app/db/migrations" `
        --add-data "$root/src/app/db/migrations/sqlite:app/db/migrations/sqlite" `
        --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl `
        --hidden-import uvicorn.protocols.websockets.websockets_sansio_impl `
        --hidden-import uvicorn.lifespan.on src/portable/main.py

    Rename-Item -LiteralPath (Join-Path $bundle "$bundleName.exe") -NewName 'tgtree.exe'
    $tools = Join-Path $bundle 'media-tools'
    New-Item -ItemType Directory -Path $tools | Out-Null
    Copy-Item -LiteralPath (Join-Path $FfmpegBin 'ffmpeg.exe'), (Join-Path $FfmpegBin 'ffprobe.exe'), $ffmpegLicense -Destination $tools
    & (Join-Path $tools 'ffmpeg.exe') -version | Set-Content -LiteralPath (Join-Path $tools 'BUILD.txt') -Encoding utf8
    Copy-Item -LiteralPath 'scripts/Запустить ёлку.cmd', 'scripts/README-Windows.txt' -Destination $bundle
    $archive = Join-Path $output "$bundleName.zip"
    Compress-Archive -LiteralPath $bundle -DestinationPath $archive -Force
    Write-Output $archive
} finally {
    Pop-Location
}
