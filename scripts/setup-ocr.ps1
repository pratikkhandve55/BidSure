[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$modelDirectory = Join-Path $projectRoot '.runtime/tessdata'
$modelPath = Join-Path $modelDirectory 'eng.traineddata'
$digest = '7D4322BD2A7749724879683FC3912CB542F19906C83BCC1A52132556427170B2'
$source = 'https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/923915d4ced2a7235221788285785a29c4a42d4a/eng.traineddata'

if ((Test-Path -LiteralPath $modelPath) -and ((Get-FileHash -LiteralPath $modelPath -Algorithm SHA256).Hash -eq $digest)) {
    Write-Output "English OCR model ready at $modelPath"
    return
}

New-Item -ItemType Directory -Force -Path $modelDirectory | Out-Null
$downloadPath = Join-Path $modelDirectory ([Guid]::NewGuid().ToString() + '.download')
try {
    Invoke-WebRequest -UseBasicParsing -Uri $source -OutFile $downloadPath
    if ((Get-FileHash -LiteralPath $downloadPath -Algorithm SHA256).Hash -ne $digest) {
        throw 'The downloaded English OCR model failed its SHA-256 check.'
    }
    Move-Item -LiteralPath $downloadPath -Destination $modelPath -Force
    Write-Output "Installed the English OCR model at $modelPath"
} finally {
    if (Test-Path -LiteralPath $downloadPath) {
        Remove-Item -LiteralPath $downloadPath
    }
}
