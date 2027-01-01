param(
  [string]$Project = 'C:\aquarium\src',
  [string]$BuildPath = 'C:\fwbuild\lean',
  [switch]$Map,
  [string]$Cli = 'F:\Arduino Software\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe',
  [string]$DataDir = "$env:LOCALAPPDATA\Arduino15"
)
$ErrorActionPreference = 'Stop'
$fqbn = 'esp32:esp32:esp32s3:CPUFreq=240,FlashSize=16M,FlashMode=qio,PartitionScheme=custom,PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc'
$sketch = Join-Path $Project 'firmware\CyberAquariumS3N16R8'

if (-not (Test-Path $Cli)) { throw "找不到 arduino-cli: $Cli" }
if (-not (Test-Path $sketch)) { throw "找不到工程: $sketch" }
# 构建路径必须是 ASCII，且不能落在草图目录里（否则 esptool/PyInstaller 会失败）
if ($BuildPath -match '[^\x20-\x7E]') { throw "构建路径含非 ASCII 字符: $BuildPath" }
if ($BuildPath -match '[()]') { throw "构建路径含括号: $BuildPath" }

New-Item -ItemType Directory -Force -Path $BuildPath | Out-Null
$env:ARDUINO_DIRECTORIES_DATA = $DataDir
$env:TMP = 'C:\Users\admin\AppData\Local\Temp'
$env:TEMP = $env:TMP

$cliArgs = @('--no-color', 'compile', '--fqbn', $fqbn,
  '--build-property', 'upload.maximum_size=8126464',
  '--build-path', $BuildPath, $sketch)
if ($Map) {
  $mapFile = Join-Path $BuildPath 'fw.map'
  $cliArgs = @('--no-color', 'compile', '--fqbn', $fqbn,
    '--build-property', 'upload.maximum_size=8126464',
    '--build-property', "compiler.c.elf.extra_flags=-Wl,-Map=$mapFile",
    '--build-path', $BuildPath, $sketch)
}

$log = Join-Path (Split-Path $BuildPath -Parent) 'build.log'
& $Cli @cliArgs *> $log
$exit = $LASTEXITCODE

$sketchLine = Select-String -Path $log -Pattern 'Sketch uses (.+) of program storage' | Select-Object -First 1
$ramLine = Select-String -Path $log -Pattern 'Global variables use (.+) of dynamic memory' | Select-Object -First 1
if ($sketchLine) {
  $used = [regex]::Match($sketchLine.Line, 'Sketch uses (\d+)').Groups[1].Value
  $max = [regex]::Match($sketchLine.Line, 'Maximum is (\d+)').Groups[1].Value
  if ($used -and $max) {
    $free = [int]$max - [int]$used
    "USED=$used MAX=$max FREE=$free FREE_IMAGES=" + [math]::Floor($free / 93312)
  }
  $sketchLine.Line
}
if ($ramLine) { $ramLine.Line }
$bin = Join-Path $BuildPath 'CyberAquariumS3N16R8.ino.bin'
if (Test-Path $bin) { "BIN=" + (Get-Item $bin).Length + " " + $bin }
if ($exit -ne 0) {
  Select-String -Path $log -Pattern 'error:|Error during|undefined reference' | Select-Object -First 8 | ForEach-Object { $_.Line }
  "BUILD_FAILED exit=$exit log=$log"
  exit $exit
}
"BUILD_OK log=$log"
