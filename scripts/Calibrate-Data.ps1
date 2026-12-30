[CmdletBinding()]
param(
    [string]$ProjectRoot = 'C:\AI-Fisheries',
    [switch]$Strict
)
$ErrorActionPreference = 'Stop'
$culture = [Globalization.CultureInfo]::InvariantCulture
$raw = Join-Path $ProjectRoot 'data\raw'
$processed = Join-Path $ProjectRoot 'data\processed'
New-Item -ItemType Directory -Force -Path $processed | Out-Null

function Read-CsvRequired([string]$Path, [string[]]$Columns) {
    if (-not (Test-Path -LiteralPath $Path)) { throw "File wajib tidak ditemukan: $Path" }
    $rows = @(Import-Csv -LiteralPath $Path -Encoding UTF8)
    if ($rows.Count -eq 0) { throw "File kosong: $Path" }
    $actual = @($rows[0].PSObject.Properties.Name)
    foreach ($col in $Columns) { if ($col -notin $actual) { throw "Kolom '$col' tidak ada di $Path" } }
    return ,$rows
}
function Parse-Number($Value, [string]$Field, [int]$Row) {
    $n = 0.0
    if ([string]::IsNullOrWhiteSpace([string]$Value) -or -not [double]::TryParse([string]$Value,[Globalization.NumberStyles]::Float,$culture,[ref]$n)) {
        throw "Nilai numerik tidak valid pada $Field baris $Row: '$Value'"
    }
    return $n
}
$checks = [System.Collections.Generic.List[object]]::new()
function Add-Check([string]$Name,[string]$Status,[string]$Detail) {
    $checks.Add([pscustomobject]@{check=$Name;status=$Status;detail=$Detail})
}

$regions = Read-CsvRequired (Join-Path $raw 'region_master.csv') @('region_code','region_name','region_type','parent_region_code')
$fishers = Read-CsvRequired (Join-Path $raw 'fisher_jabar_2019_2024.csv') @('year','region_code','region_name','fishers_sea_capture_persons','source','status')
$district = Read-CsvRequired (Join-Path $raw 'capture_production_2021_district.csv') @('year','region_code','region_name','marine_volume_ton','marine_value_thousand_rp','inland_volume_ton','inland_value_thousand_rp','source','status')
$province = Read-CsvRequired (Join-Path $raw 'capture_production_province_2021_2024.csv') @('year','region_code','region_name','marine_volume_kg','marine_value_rp','inland_volume_kg','inland_value_rp','total_volume_kg','total_value_rp','source','status')
$obs = Read-CsvRequired (Join-Path $processed 'observations_long.csv') @('dataset_code','observation_year','metric_code','region_code','value','unit','data_status','is_valid')

$regionCodes = @($regions | ForEach-Object { ([string]$_.region_code).Trim() })
$regionSet = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
foreach ($c in $regionCodes) { if (-not $regionSet.Add($c)) { Add-Check 'region_unique_code' 'FAIL' "Kode wilayah duplikat: $c" } }
if ($regions.Count -ne 28) { Add-Check 'region_count' 'WARN' "Ditemukan $($regions.Count); target master 28 wilayah." } else { Add-Check 'region_count' 'PASS' '28 wilayah (1 provinsi + 27 kabupaten/kota).' }
$provCount = @($regions | Where-Object region_type -eq 'province').Count
$districtCount = @($regions | Where-Object { $_.region_type -in @('regency','city') }).Count
if ($provCount -ne 1 -or $districtCount -ne 27) { Add-Check 'region_types' 'FAIL' "province=$provCount; kabupaten/kota=$districtCount" } else { Add-Check 'region_types' 'PASS' '1 province; 27 regency/city.' }

# Primary-key uniqueness and referential checks
$sets = @(
    @{name='fisher_year_region_unique'; rows=$fishers; key={param($x) "$($x.year)|$($x.region_code)"}},
    @{name='district_year_region_unique'; rows=$district; key={param($x) "$($x.year)|$($x.region_code)"}},
    @{name='province_year_unique'; rows=$province; key={param($x) "$($x.year)"}},
    @{name='observation_key_unique'; rows=$obs; key={param($x) "$($x.dataset_code)|$($x.observation_year)|$($x.metric_code)|$($x.region_code)"}}
)
foreach ($set in $sets) {
    $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase); $dupes=0
    foreach ($r in $set.rows) { $k = & $set.key $r; if (-not $seen.Add($k)) { $dupes++ } }
    if ($dupes) { Add-Check $set.name 'FAIL' "$dupes duplikasi kunci." } else { Add-Check $set.name 'PASS' "Tidak ada duplikasi; $($set.rows.Count) baris." }
}
foreach ($group in @(@{name='fisher';rows=$fishers},@{name='district';rows=$district},@{name='province';rows=$province},@{name='observations';rows=$obs})) {
    $unknown = @($group.rows | Where-Object { -not $regionSet.Contains(([string]$_.region_code).Trim()) })
    if ($unknown.Count) { Add-Check "$($group.name)_region_fk" 'FAIL' "$($unknown.Count) baris memakai kode wilayah di luar master." } else { Add-Check "$($group.name)_region_fk" 'PASS' 'Semua kode wilayah terdaftar.' }
}

$badStatus = @($obs | Where-Object { $_.data_status.Trim().ToLowerInvariant() -notin @('official','verified','derived','survey','unverified','pending','unavailable') -or $_.is_valid.Trim().ToLowerInvariant() -notin @('true','false') })
if ($badStatus.Count) { Add-Check 'observation_status_domain' 'FAIL' "$($badStatus.Count) status/is_valid tidak sesuai kamus." } else { Add-Check 'observation_status_domain' 'PASS' 'Status dan flag valid sesuai kamus.' }

# Numeric domain checks; zero is retained, never replaced for blanks.
$numericFields = @(
    @{name='fishers';rows=$fishers;fields=@('fishers_sea_capture_persons')},
    @{name='district';rows=$district;fields=@('marine_volume_ton','marine_value_thousand_rp','inland_volume_ton','inland_value_thousand_rp')},
    @{name='province';rows=$province;fields=@('marine_volume_kg','marine_value_rp','inland_volume_kg','inland_value_rp','total_volume_kg','total_value_rp')},
    @{name='observations';rows=$obs;fields=@('value')}
)
foreach ($group in $numericFields) {
    $bad=0; $rowNo=1
    foreach ($r in $group.rows) { foreach ($f in $group.fields) { try { $v=Parse-Number $r.$f $f $rowNo; if ($v -lt 0) { $bad++ } } catch { $bad++ } }; $rowNo++ }
    if ($bad) { Add-Check "$($group.name)_numeric_nonnegative" 'FAIL' "$bad nilai kosong/tidak numerik/negatif." } else { Add-Check "$($group.name)_numeric_nonnegative" 'PASS' 'Semua nilai numerik valid dan tidak negatif.' }
}

$badTotals=0
foreach ($r in $province) {
    $m=Parse-Number $r.marine_volume_kg 'marine_volume_kg' 0; $i=Parse-Number $r.inland_volume_kg 'inland_volume_kg' 0; $t=Parse-Number $r.total_volume_kg 'total_volume_kg' 0
    $mv=Parse-Number $r.marine_value_rp 'marine_value_rp' 0; $iv=Parse-Number $r.inland_value_rp 'inland_value_rp' 0; $tv=Parse-Number $r.total_value_rp 'total_value_rp' 0
    if ([math]::Abs(($m+$i)-$t) -gt 0.01 -or [math]::Abs(($mv+$iv)-$tv) -gt 1) { $badTotals++ }
}
if ($badTotals) { Add-Check 'province_totals' 'FAIL' "$badTotals baris total tidak sama dengan komponen." } else { Add-Check 'province_totals' 'PASS' 'Total volume dan nilai sama dengan jumlah komponen.' }

# Normalize processed files into separate outputs; raw files remain untouched.
$calObs = foreach ($r in $obs) {
    $v=Parse-Number $r.value 'value' 0
    [pscustomobject]@{
        dataset_code=([string]$r.dataset_code).Trim(); source_name=([string]$r.source_name).Trim(); release_date=([string]$r.release_date).Trim()
        observation_year=([string]$r.observation_year).Trim(); metric_code=([string]$r.metric_code).Trim(); region_code=([string]$r.region_code).Trim()
        region_name=([string]$r.region_name).Trim(); value=$v.ToString('0.################',$culture); unit=([string]$r.unit).Trim()
        data_status=([string]$r.data_status).Trim().ToLowerInvariant(); is_valid=([string]$r.is_valid).Trim().ToLowerInvariant(); notes=([string]$r.notes).Trim()
    }
}
$calObs | Export-Csv -LiteralPath (Join-Path $processed 'observations_long_calibrated.csv') -NoTypeInformation -Encoding UTF8
$calRegions = foreach ($r in $regions) { [pscustomobject]@{region_code=([string]$r.region_code).Trim();region_name=([string]$r.region_name).Trim();region_type=([string]$r.region_type).Trim().ToLowerInvariant();parent_region_code=([string]$r.parent_region_code).Trim()} }
$calRegions | Export-Csv -LiteralPath (Join-Path $processed 'region_master_calibrated.csv') -NoTypeInformation -Encoding UTF8

$failCount=@($checks | Where-Object status -eq 'FAIL').Count
$warnCount=@($checks | Where-Object status -eq 'WARN').Count
$checks | Export-Csv -LiteralPath (Join-Path $processed 'calibration_audit.csv') -NoTypeInformation -Encoding UTF8
$lines=@('# Laporan Kalibrasi Data AI Fisheries Jawa Barat','',"- Waktu proses: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss K')","- Master wilayah: $($regions.Count)","- Nelayan: $($fishers.Count)","- Produksi kabupaten/kota: $($district.Count)","- Produksi provinsi: $($province.Count)","- Observasi long: $($obs.Count)","- Gagal: $failCount; peringatan: $warnCount",'','## Hasil pemeriksaan','', '| Pemeriksaan | Status | Detail |','|---|---|---|')
foreach ($c in $checks) { $lines += "| $($c.check) | $($c.status) | $($c.detail.Replace('|','/')) |" }
$lines += @('','## Aturan kalibrasi','- Folder `data/raw` tidak diubah.','- Kolom teks dipangkas; kode/status dinormalisasi; angka ditulis dengan format invariant.','- Nol sumber dipertahankan; nilai kosong tidak diganti nol.','- Tahun observasi tidak disamakan dengan tanggal/tahun rilis.','- It, Ib, dan NTN tidak dihitung sebelum seri dan metodologi resmi tersedia.','- `observations_long_calibrated.csv` dan `region_master_calibrated.csv` adalah output kalibrasi; data raw tetap menjadi bukti sumber.')
$lines | Set-Content -LiteralPath (Join-Path $processed 'CALIBRATION_REPORT.md') -Encoding UTF8
Write-Host "Kalibrasi selesai. FAIL=$failCount WARN=$warnCount" -ForegroundColor $(if($failCount){'Red'}elseif($warnCount){'Yellow'}else{'Green'})
Write-Host "Laporan: $processed\CALIBRATION_REPORT.md"
if ($Strict -and $failCount -gt 0) { throw 'Kalibrasi gagal: perbaiki seluruh pemeriksaan FAIL sebelum impor PostgreSQL.' }
if ($failCount -gt 0) { exit 2 }
