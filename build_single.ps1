# Build from the same Tesseract and templates already staged for the portable ZIP.
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$source = 'dist/MDCollectionStudio'
foreach ($file in @('dependencies/tesseract/tesseract.exe', 'dependencies/tesseract/tessdata/eng.traineddata', 'templates/header.PNG', 'templates/count_header.png', 'templates/card_header.PNG')) {
    if (!(Test-Path -LiteralPath "$source/$file" -PathType Leaf)) { throw "Missing $file" }
}
$name = python -c "from runtime_paths import SINGLE_EXE; print(SINGLE_EXE[:-4])"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m PyInstaller --noconfirm --onefile --windowed --noupx --name $name `
    --add-data "${source}/dependencies:embedded/dependencies" `
    --add-data "${source}/templates:embedded/templates" `
    --add-data "UPSTREAM_LICENSE.txt:embedded" `
    --add-data "THIRD_PARTY_NOTICES.md:embedded" app.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (!(Test-Path -LiteralPath "dist/$name.exe" -PathType Leaf)) { throw "Missing single EXE" }
