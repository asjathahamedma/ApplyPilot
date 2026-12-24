param(
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ($env:OS -ne "Windows_NT") {
    throw "Windows packaging must be built on Windows."
}

Push-Location $repoRoot
try {
$projectVersion = & python -c "import sys, tomllib; print(tomllib.load(open(sys.argv[1], 'rb'))['project']['version'])" (Join-Path $repoRoot "pyproject.toml")
if ($LASTEXITCODE -ne 0 -or -not $projectVersion) {
    throw "Could not read the project version from pyproject.toml."
}
$env:APPLYPILOT_VERSION = $projectVersion

$frontendRoot = Join-Path $repoRoot "frontend"
if (-not $SkipFrontendBuild) {
    Push-Location $frontendRoot
    try {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed." }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    } finally {
        Pop-Location
    }
}

$webviewBootstrapper = Join-Path $repoRoot "build\dependencies\MicrosoftEdgeWebview2Setup.exe"
New-Item -ItemType Directory -Force -Path (Split-Path $webviewBootstrapper) | Out-Null
if (-not (Test-Path $webviewBootstrapper)) {
    Invoke-WebRequest `
        -Uri "https://go.microsoft.com/fwlink/p/?LinkId=2124703" `
        -OutFile $webviewBootstrapper
}
if ((Get-Item $webviewBootstrapper).Length -lt 100KB) {
    throw "The downloaded WebView2 bootstrapper is incomplete."
}

python -m PyInstaller --clean --noconfirm (Join-Path $repoRoot "packaging\applypilot.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$distRoot = Join-Path $repoRoot "dist"
$portableZip = Join-Path $distRoot "ApplyPilot-v$projectVersion-windows-x64.zip"
if (Test-Path $portableZip) { Remove-Item $portableZip -Force }
Compress-Archive -Path (Join-Path $distRoot "ApplyPilot") -DestinationPath $portableZip -CompressionLevel Optimal

$compiler = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
if ($null -eq $compiler) {
    $defaultCompiler = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
    if (-not (Test-Path $defaultCompiler)) {
        throw "Inno Setup 6 is required. Install it from https://jrsoftware.org/isinfo.php."
    }
    $compilerPath = $defaultCompiler
} else {
    $compilerPath = $compiler.Source
}
& $compilerPath (Join-Path $repoRoot "packaging\ApplyPilot.iss")
if ($LASTEXITCODE -ne 0) { throw "Inno Setup build failed." }

Write-Host "Created $portableZip and $(Join-Path $distRoot 'ApplyPilot-Setup.exe')"
} finally {
    Pop-Location
}
