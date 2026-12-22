$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$target = Join-Path $PSScriptRoot 'dist\MDCollectionStudio\dependencies\tesseract'
$source = Join-Path $env:ProgramFiles 'Tesseract-OCR'
if ($env:TESSERACT_CMD) { $source = Split-Path $env:TESSERACT_CMD }
if (!(Test-Path (Join-Path $source 'tesseract.exe'))) { throw "Tesseract not found: $source" }
New-Item -ItemType Directory -Force -Path $target | Out-Null
Copy-Item (Join-Path $source '*') $target -Recurse -Force
Get-ChildItem $target -Filter '*uninstall*.exe' | Remove-Item -Force
$data = Join-Path $target 'tessdata'
New-Item -ItemType Directory -Force -Path $data | Out-Null
$eng = Join-Path $data 'eng.traineddata'
if (!(Test-Path $eng)) {
  Invoke-WebRequest 'https://raw.githubusercontent.com/tesseract-ocr/tessdata/4.1.0/eng.traineddata' -OutFile $eng
}
if (!(Test-Path $eng)) { throw 'Missing English OCR model' }
Write-Host "OCR bundled: $target"
$dist = Join-Path $PSScriptRoot 'dist\MDCollectionStudio'
Copy-Item (Join-Path $PSScriptRoot 'templates') -Destination $dist -Recurse -Force
Copy-Item README.md, RELEASE_NOTES.md, THIRD_PARTY_NOTICES.md, UPSTREAM_LICENSE.txt -Destination $dist
