[CmdletBinding()]
param([string[]]$Terms = @('fisheries Indonesia','capture fishery production','fish prices Indonesia'))
$cli = Join-Path (Get-Location) '.venv\Scripts\kaggle.exe'
if (-not (Test-Path $cli)) { throw 'Kaggle CLI belum ada. Ikuti langkah instalasi di kaggle\README.md.' }
foreach ($term in $Terms) {
  Write-Host "`n=== Kaggle search: $term ===" -ForegroundColor Cyan
  & $cli datasets list -s $term
  if ($LASTEXITCODE -ne 0) { throw "Pencarian Kaggle gagal untuk: $term" }
}
