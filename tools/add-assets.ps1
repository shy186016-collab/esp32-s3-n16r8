param(
  [string]$Lib = 'F:\esp32调试区\素材库',
  [string]$Port = 'COM3',
  [string]$Project = 'C:\aquarium\src',
  [string]$BuildPath = 'C:\fwbuild\lean',
  [string]$Python = 'F:\Python313\python.exe',
  [switch]$NoFlash,
  [switch]$ReportOnly
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$env:PYTHONIOENCODING = 'utf-8'

$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Fw = Join-Path $Project 'firmware\CyberAquariumC3'

function Step($n, $t) { Write-Host ''; Write-Host ('[{0}] {1}' -f $n, $t) -ForegroundColor Cyan }

Write-Host '=========================================' -ForegroundColor Cyan
Write-Host ' 赛博鱼缸 · 一键添加素材' -ForegroundColor Cyan
Write-Host '=========================================' -ForegroundColor Cyan
Write-Host ('素材库: ' + $Lib)
Write-Host ('工程  : ' + $Project)

if (-not (Test-Path $Lib)) { throw ('素材库不存在: ' + $Lib) }
if (-not (Test-Path $Python)) { throw ('找不到 Python: ' + $Python) }

Step 1 '识别素材（静态 / 动态）、归位、生成头文件与清单'
$Extra = @()
if ($ReportOnly) { $Extra += '--report-only' }
& $Python (Join-Path $Here 'assets_io.py') --lib $Lib --fw $Fw @Extra
if ($LASTEXITCODE -ne 0) { throw '素材处理失败，后面两步不执行' }

if ($ReportOnly) {
  Write-Host ''
  Write-Host '只清点，没有改固件。' -ForegroundColor Yellow
  exit 0
}

Step 2 '编译固件'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Here 'build.ps1') -Project $Project -BuildPath $BuildPath
if ($LASTEXITCODE -ne 0) { throw '编译失败，已停止（不会烧录）' }

if ($NoFlash) {
  Write-Host ''
  Write-Host '已跳过烧录（-NoFlash）' -ForegroundColor Yellow
} else {
  Step 3 '烧录到设备'
  & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Here 'flash.ps1') -Port $Port -Project $Project -BuildPath $BuildPath
  if ($LASTEXITCODE -ne 0) { throw ('烧录失败，看 ' + (Join-Path (Split-Path $BuildPath -Parent) 'flash.log')) }
}

Write-Host ''
Write-Host '全部完成。素材清单:' -ForegroundColor Green
Write-Host ('  ' + (Join-Path $Lib '清单\素材清单.md'))
Write-Host '手机连 esp32（密码 12345678）→ http://192.168.4.1/'
Write-Host '静态图在「静态类」，动图在「动态类」。'
