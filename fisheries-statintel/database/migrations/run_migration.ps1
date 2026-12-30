
$ErrorActionPreference = "Stop"

$SQLFile = "C:\AI-Fisheries\fisheries-statintel\database\migrations\01_qualitative_repository_clean.sql"
$Container = "fisheries-postgres"
$ContainerSQL = "/tmp/01_qualitative_repository_clean.sql"

try {
    Write-Host "`n=== PHASE 1: FILE VALIDATION ===" -ForegroundColor Cyan

    if (!(Test-Path $SQLFile)) {
        throw "File SQL tidak ditemukan."
    }

    $SQLContent = Get-Content $SQLFile -Raw

    if ($SQLContent -notmatch '(?i)\bBEGIN\s*;') {
        throw "BEGIN tidak ditemukan."
    }

    if ($SQLContent -notmatch '(?i)\bCOMMIT\s*;\s*$') {
        throw "COMMIT tidak ditemukan."
    }

    if ($SQLContent -match '\$SQL\s*=|docker exec|Start-Process|Write-Host|Set-Content') {
        throw "File SQL tercampur perintah PowerShell."
    }

    Write-Host "File SQL valid." -ForegroundColor Green

    Write-Host "`n=== PHASE 2: POSTGRESQL CHECK ===" -ForegroundColor Cyan

    $Running = docker inspect -f '{{.State.Running}}' $Container

    if ($LASTEXITCODE -ne 0 -or $Running -ne "true") {
        throw "Container PostgreSQL tidak aktif."
    }

    Write-Host "PostgreSQL aktif." -ForegroundColor Green

    Write-Host "`n=== PHASE 3: COPY SQL ===" -ForegroundColor Cyan

    docker cp "$SQLFile" "${Container}:${ContainerSQL}"

    if ($LASTEXITCODE -ne 0) {
        throw "Gagal menyalin file SQL."
    }

    Write-Host "File berhasil disalin." -ForegroundColor Green

    Write-Host "`n=== PHASE 4: EXECUTE MIGRATION ===" -ForegroundColor Cyan

    docker exec $Container psql `
        -v ON_ERROR_STOP=1 `
        -U fisheries `
        -d fisheries `
        -f $ContainerSQL

    if ($LASTEXITCODE -ne 0) {
        throw "Migrasi PostgreSQL gagal."
    }

    Write-Host "Migrasi berhasil." -ForegroundColor Green

    Write-Host "`n=== PHASE 5: VERIFY TABLES ===" -ForegroundColor Cyan

    docker exec $Container psql -U fisheries -d fisheries -c "
    SELECT table_name
    FROM information_schema.tables
    WHERE table_schema = 'fisheries_knowledge'
      AND table_type = 'BASE TABLE'
    ORDER BY table_name;
    "

    if ($LASTEXITCODE -ne 0) {
        throw "Verifikasi tabel gagal."
    }

    Write-Host "`n=== PHASE 6: VERIFY COUNTS ===" -ForegroundColor Cyan

    docker exec $Container psql -U fisheries -d fisheries -c "
    SELECT
        (SELECT COUNT(*) FROM information_schema.tables
         WHERE table_schema = 'fisheries_knowledge'
         AND table_type = 'BASE TABLE') AS total_tables,
        (SELECT COUNT(*) FROM information_schema.views
         WHERE table_schema = 'fisheries_knowledge') AS total_views;
    "

    if ($LASTEXITCODE -ne 0) {
        throw "Verifikasi jumlah objek gagal."
    }

    Write-Host "`nSUCCESS: MIGRATION AND VERIFICATION COMPLETED." -ForegroundColor Green
}
catch {
    Write-Host "`nERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Migrasi dihentikan. Jangan jalankan ulang sebelum error diperiksa." -ForegroundColor Yellow
}
