
$ErrorActionPreference = "Stop"

# ==========================================
# KONFIGURASI OPEN WEBUI
# ==========================================
$Container = "fisheries-open-webui"
$Volume    = "fisheries-open-webui-data"
$Network   = "ai-fisheries_default"
$Image = "openwebui/open-webui:slim"
$Port      = 8080
$CorsAllowOrigin = "http://localhost:8080;http://127.0.0.1:8080;https://ai.fisheries-ai.my.id"

Write-Host "`n======================================" -ForegroundColor Cyan
Write-Host " INSTALASI OPEN WEBUI - AI FISHERIES" -ForegroundColor Cyan
Write-Host "======================================`n" -ForegroundColor Cyan

# 1. Periksa Docker
Write-Host "[1/8] Memeriksa Docker..."

docker info *> $null

if ($LASTEXITCODE -ne 0) {
    throw "Docker belum aktif. Jalankan Docker Desktop terlebih dahulu."
}

# 2. Periksa jaringan Docker
Write-Host "[2/8] Memeriksa jaringan Docker..."

docker network inspect $Network *> $null

if ($LASTEXITCODE -ne 0) {
    throw "Jaringan $Network tidak ditemukan. Container lama tidak diubah."
}

# 3. Periksa apakah container sudah ada
Write-Host "[3/8] Memeriksa container Open WebUI..."

$Existing = docker ps -a --filter "name=^/$Container$" --format "{{.Names}}"

if ($Existing -contains $Container) {

    $ExistingNetwork = docker inspect --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}' $Container

    if ($ExistingNetwork -ne $Network) {
        throw "Container sudah ada tetapi jaringannya tidak sesuai. Tidak ada perubahan dilakukan."
    }

    $ExistingEnv = docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' $Container

    if ($ExistingEnv -notcontains "CORS_ALLOW_ORIGIN=$CorsAllowOrigin" -or
        $ExistingEnv -notcontains "WEBUI_SECRET_KEY_FILE=/app/backend/data/.webui_secret_key") {
        throw "Container sudah ada tetapi konfigurasi origin atau signing key persisten tidak sesuai. Container tidak diubah."
    }

    $ExistingPorts = docker port $Container 8080/tcp

    if (-not ($ExistingPorts -match "127\.0\.0\.1:8080")) {
        throw "Container sudah ada tetapi konfigurasi port tidak sesuai. Tidak ada perubahan dilakukan."
    }

    $Running = docker inspect --format '{{.State.Running}}' $Container

    if ($Running -ne "true") {
        Write-Host "Menyalakan container Open WebUI yang sudah ada..."
        docker start $Container

        if ($LASTEXITCODE -ne 0) {
            throw "Gagal menyalakan container yang sudah ada."
        }
    }
}
else {

    # 4. Periksa port 8080
    Write-Host "[4/8] Memeriksa port 8080..."

    $PortUsed = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue

    if ($PortUsed) {
        throw "Port 8080 sedang digunakan aplikasi lain. Kosongkan port sebelum melanjutkan."
    }

    # 5. Download image
    Write-Host "[5/8] Mengunduh image Open WebUI..."

    docker pull $Image

    if ($LASTEXITCODE -ne 0) {
        throw "Gagal mengunduh image Open WebUI."
    }

    # 6. Membuat volume permanen
    Write-Host "[6/8] Memeriksa volume..."

    docker volume inspect $Volume *> $null

    if ($LASTEXITCODE -ne 0) {
        docker volume create $Volume

        if ($LASTEXITCODE -ne 0) {
            throw "Gagal membuat volume."
        }
    }

    # 7. Membuat container
    Write-Host "[7/8] Membuat container Open WebUI..."

    docker run -d `
        --name $Container `
        --restart unless-stopped `
        --network $Network `
        -p 127.0.0.1:8080:8080 `
        -e "CORS_ALLOW_ORIGIN=$CorsAllowOrigin" `
        -e "WEBUI_SECRET_KEY_FILE=/app/backend/data/.webui_secret_key" `
        -v "${Volume}:/app/backend/data" `
        $Image

    if ($LASTEXITCODE -ne 0) {
        throw "Gagal membuat container Open WebUI."
    }
}

# 8. Pemeriksaan kesehatan
Write-Host "`n[8/8] Memeriksa kesehatan Open WebUI..."

$Healthy = $false

for ($i = 1; $i -le 36; $i++) {
    try {
        $Response = Invoke-WebRequest `
            -Uri "http://127.0.0.1:8080/health" `
            -TimeoutSec 5 `
            -UseBasicParsing

        if ($Response.StatusCode -eq 200) {
            $Healthy = $true
            break
        }
    }
    catch {
        Start-Sleep -Seconds 5
    }
}

if (-not $Healthy) {
    Write-Host "`nOpen WebUI belum merespons. Log container:" -ForegroundColor Yellow
    docker logs --tail 80 $Container
    throw "Pemeriksaan kesehatan gagal. Periksa log di atas."
}

Write-Host "`n======================================" -ForegroundColor Green
Write-Host " INSTALASI OPEN WEBUI BERHASIL" -ForegroundColor Green
Write-Host "======================================" -ForegroundColor Green

Write-Host "`nAlamat Open WebUI:"
Write-Host "http://localhost:8080" -ForegroundColor Cyan

Write-Host "`nStatus container:"
docker ps --filter "name=fisheries-open-webui"

Write-Host "`nStatus volume:"
docker volume inspect $Volume --format '{{.Name}}'

Write-Host "`nStatus lima container AI Fisheries:"
docker ps --filter "name=fisheries-"

Write-Host "`nSelesai."
