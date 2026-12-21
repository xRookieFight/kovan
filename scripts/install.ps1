param([string]$Destination = "$HOME\.local\bin")
$ErrorActionPreference = 'Stop'
$base = 'https://github.com/xRookieFight/kovan/releases/download/v1.0.0'
$name = 'kovan-windows-amd64.exe'
$temp = New-TemporaryFile
try {
    Invoke-WebRequest "$base/$name" -OutFile $temp.FullName
    $sums = Invoke-RestMethod "$base/SHA256SUMS"
    $line = $sums -split "\n" | Where-Object { $_.Trim().EndsWith("  $name") }
    if (!$line -or (Get-FileHash $temp.FullName -Algorithm SHA256).Hash -ne $line.Substring(0, 64)) {
        throw "Checksum mismatch"
    }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null
    Copy-Item $temp.FullName (Join-Path $Destination 'kovan.exe') -Force
} finally {
    Remove-Item $temp.FullName
}
