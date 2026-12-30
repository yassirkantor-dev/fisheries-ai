# Skrip Kalibrasi

File `Calibrate-Data.ps1` berjalan di Windows PowerShell 5.1+ atau PowerShell 7+. Tidak membutuhkan Python atau modul eksternal.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\scripts\Calibrate-Data.ps1 -ProjectRoot 'C:\AI-Fisheries' -Strict
```

Exit code 2 atau exception berarti ada pemeriksaan gagal; jangan lanjut impor. Output audit dan CSV terkalibrasi berada di `data\processed`. Skrip tidak menulis ke `data\raw` dan tidak membuat data NTN/It/Ib sintetis.
