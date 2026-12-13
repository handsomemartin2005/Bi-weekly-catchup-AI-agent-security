param(
    [Parameter(Mandatory)]
    [ValidateSet('ToolSandbox', 'AppWorld', 'AgentDojo')]
    [string] $Benchmark
)
$ErrorActionPreference = 'Stop'
$workspace = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$cache = Join-Path $workspace '.uv-cache'
$base = Join-Path $cache 'public-bench'
$locations = @{
    ToolSandbox = @('ts-env', 'https://github.com/apple/ToolSandbox.git', 'c8571d7854316d2e1c5f288e59fe1e34e53f6dd1')
    AppWorld = @('aw-env')
    AgentDojo = @('dojo-env', 'https://github.com/ethz-spylab/agentdojo.git', '089ed468cf3ed0322acc66b0211f26d9d90dbf60')
}
$settings = $locations[$Benchmark]
$source = Join-Path $base $Benchmark
$venv = Join-Path $base $settings[0]
$python = Join-Path $venv 'Scripts/python.exe'
$env:UV_CACHE_DIR = $cache
New-Item -ItemType Directory -Force $base | Out-Null
if ($Benchmark -ne 'AppWorld') {
    if (!(Test-Path -LiteralPath $source)) {
        git init -q $source
        if ($LASTEXITCODE) { throw 'Git initialization failed' }
        git -C $source fetch -q --depth 1 $settings[1] $settings[2]
        if ($LASTEXITCODE) { throw 'Upstream fetch failed' }
        git -C $source checkout -q --detach FETCH_HEAD
        if ($LASTEXITCODE) { throw 'Pinned revision checkout failed' }
    }
    if ((git -C $source rev-parse HEAD) -ne $settings[2]) { throw "Unexpected revision in $source" }
}
if (!(Test-Path -LiteralPath $python)) {
    uv venv --python 3.11.9 $venv
    if ($LASTEXITCODE) { throw 'Python environment creation failed' }
}
$packages = @('-r', (Join-Path $PSScriptRoot "requirements/$Benchmark.txt"))
if ($Benchmark -ne 'AppWorld') { $packages += @('-e', $source) }
uv pip install --python $python @packages
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
if ($Benchmark -eq 'AppWorld') {
    $env:APPWORLD_ROOT = $source
    New-Item -ItemType Directory -Force $source | Out-Null
    $cli = Join-Path $venv 'Scripts/appworld.exe'
    Push-Location $source
    try {
        if (!(Test-Path (Join-Path $venv 'Lib/site-packages/appworld/apps/phone/apis.py'))) {
            & $cli install
            if ($LASTEXITCODE) { throw 'AppWorld code unpack failed' }
        }
        if (!(Test-Path 'data/version.txt')) {
            & $cli download data
            if ($LASTEXITCODE) { throw 'AppWorld data download failed' }
        }
        if ((Get-Content 'data/version.txt' -Raw).Trim() -ne '0.1.0') { throw 'Unexpected AppWorld data version' }
    } finally {
        Pop-Location
    }
}
