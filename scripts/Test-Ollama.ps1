[CmdletBinding()]
param([string]$Model = 'fisheries-analyst')
$ErrorActionPreference = 'Stop'
try {
  $tags = Invoke-RestMethod -Uri 'http://localhost:11434/api/tags' -TimeoutSec 10
} catch { throw 'Ollama API tidak dapat diakses di localhost:11434. Pastikan aplikasi Ollama berjalan.' }
$found = @($tags.models | Where-Object { $_.name -like "$Model*" })
if ($found.Count -eq 0) {
  Write-Host "Model '$Model' belum ditemukan. Model tersedia:" -ForegroundColor Yellow
  $tags.models | ForEach-Object { Write-Host " - $($_.name)" }
  throw "Jalankan: ollama pull qwen3.5:4b; ollama create fisheries-analyst -f .\ollama\Modelfile"
}
$body = @{ model=$Model; messages=@(@{role='user';content='Balas singkat: koneksi AI Fisheries aktif. Jelaskan bahwa data Kaggle bukan pengganti statistik resmi.'}); stream=$false; options=@{num_ctx=4096} } | ConvertTo-Json -Depth 8
$result = Invoke-RestMethod -Uri 'http://localhost:11434/api/chat' -Method Post -ContentType 'application/json' -Body $body -TimeoutSec 180
Write-Host "Model: $Model" -ForegroundColor Green
Write-Host $result.message.content
Write-Host "\nStatus model aktif:"; ollama ps
