param(
  [string]$Port = 'COM3',
  [string]$Project = 'C:\aquarium\src',
  [string]$BuildPath = 'C:\fwbuild\lean',
  [string]$Cli = 'F:\Arduino Software\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe',
  [string]$DataDir = "$env:LOCALAPPDATA\Arduino15"
)
$ErrorActionPreference = 'Stop'
$fqbn = 'esp32:esp32:esp32s3:CPUFreq=240,FlashSize=16M,FlashMode=qio,PartitionScheme=custom,PSRAM=opi,USBMode=hwcdc,CDCOnBoot=cdc'
$sketch = Join-Path $Project 'firmware\CyberAquariumS3N16R8'

if (-not (Test-Path (Join-Path $BuildPath 'CyberAquariumS3N16R8.ino.bin'))) {
  throw "构建目录里没有固件，先跑 build.ps1: $BuildPath"
}

# 串口占用先探测，避免烧到一半失败
$probe = New-Object System.IO.Ports.SerialPort $Port, 115200
try { $probe.Open(); $probe.Close() }
catch { throw "$Port 被占用（关掉 Arduino IDE 串口监视器 / 烧录工具 / 串口助手后重试）: $($_.Exception.Message)" }

$env:ARDUINO_DIRECTORIES_DATA = $DataDir
$env:TMP = 'C:\Users\admin\AppData\Local\Temp'
$env:TEMP = $env:TMP

$log = Join-Path (Split-Path $BuildPath -Parent) 'flash.log'
& $Cli --no-color upload -p $Port --fqbn $fqbn --build-path $BuildPath $sketch *> $log
$exit = $LASTEXITCODE

Select-String -Path $log -Pattern 'Wrote \d+ bytes|Hash of data verified|Writing at .*100\.0%|Failed|error' |
  Select-Object -Last 6 | ForEach-Object { $_.Line }
if ($exit -eq 0 -and (Select-String -Path $log -Pattern 'Hash of data verified' -Quiet)) {
  "FLASH_OK port=$Port log=$log"
} else {
  "FLASH_FAILED exit=$exit log=$log"
  exit 1
}
