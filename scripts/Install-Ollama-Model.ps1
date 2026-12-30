[CmdletBinding()]
param([switch]$Try9B)
$ErrorActionPreference = 'Stop'
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw 'Perintah ollama tidak ditemukan. Instal/jalankan Ollama untuk Windows terlebih dahulu.' }
Write-Host 'Mengunduh model utama qwen3.5:4b...' -ForegroundColor Cyan
ollama pull qwen3.5:4b
Write-Host 'Mengunduh embedding nomic-embed-text...' -ForegroundColor Cyan
ollama pull nomic-embed-text
Write-Host 'Membuat model khusus fisheries-analyst...' -ForegroundColor Cyan
ollama create fisheries-analyst -f .\ollama\Modelfile
if ($Try9B) {
  Write-Warning 'Qwen3.5 9B membutuhkan memori lebih besar; uji setelah model 4B stabil.'
  ollama pull qwen3.5:9b
}
ollama list
