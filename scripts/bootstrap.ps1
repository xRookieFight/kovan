param([string]$Destination = "$env:RUNNER_TEMP\iyi")
$ErrorActionPreference = 'Stop'
$archive = Join-Path $env:TEMP 'iyi-0.22.0.zip'
Invoke-WebRequest 'https://github.com/iyilang/iyi/releases/download/v0.22.0/iyi-0.22.0-windows-x86_64.zip' -OutFile $archive
if ((Get-FileHash $archive).Hash -ne 'b784489390127f5d26a95016c7593256f3ebad2df0529d0c2058cdbafda8325b') { throw 'Invalid compiler checksum' }
Expand-Archive $archive $Destination -Force
$binary = Get-ChildItem -Path $Destination -Recurse -Filter iyi.exe | Select-Object -First 1
if (!$binary) { throw 'Compiler not found' }
if ($env:GITHUB_PATH) { $binary.DirectoryName | Out-File $env:GITHUB_PATH -Append }
& $binary.FullName version
