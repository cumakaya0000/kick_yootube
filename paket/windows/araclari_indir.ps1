# Windows derlemesi için harici araçları indirir (CI'da windows-latest üzerinde çalışır; yerelde de çalışır).
#   pwsh -File paket/windows/araclari_indir.ps1 [-Hedef paket/windows/araclar]
# Sonuç: <Hedef>/ffmpeg.exe, ffprobe.exe, yt-dlp.exe, libmpv-2.dll, cloudflared.exe (+ mpv.exe varsa). olayani.iss bu klasörü {app}\araclar'a koyar.
# Gizli bilgi YOK; yalnız herkese açık GitHub sürüm dosyaları. GITHUB_TOKEN ortamda varsa API sınırına takılmamak için kullanılır.
param([string]$Hedef = (Join-Path $PSScriptRoot "araclar"))
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
New-Item -ItemType Directory -Force -Path $Hedef | Out-Null
$gecici = Join-Path ([System.IO.Path]::GetTempPath()) ("olayani-araclar-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $gecici | Out-Null
$baslik = @{ "User-Agent" = "olayani-paketleme" }
if ($env:GITHUB_TOKEN) { $baslik["Authorization"] = "Bearer $env:GITHUB_TOKEN" }

function Indir($url, $dosya) {
    Write-Host "indiriliyor: $url"
    Invoke-WebRequest -Uri $url -OutFile $dosya -Headers $baslik -MaximumRedirection 5
    $h = (Get-FileHash $dosya -Algorithm SHA256).Hash
    Write-Host "  SHA256 $h  ($([math]::Round((Get-Item $dosya).Length/1MB,1)) MB)"
}
function SonSurum($depo, $desen) {
    $s = Invoke-RestMethod -Uri "https://api.github.com/repos/$depo/releases/latest" -Headers $baslik
    $a = $s.assets | Where-Object { $_.name -match $desen } | Select-Object -First 1
    if (-not $a) { throw "$depo son sürümünde '$desen' dosyası bulunamadı" }
    return $a.browser_download_url
}

# 1) yt-dlp
Indir "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe" (Join-Path $Hedef "yt-dlp.exe")

# 2) ffmpeg + ffprobe (BtbN, GPL, statik)
$ff = Join-Path $gecici "ffmpeg.zip"
Indir "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip" $ff
Expand-Archive -Path $ff -DestinationPath (Join-Path $gecici "ff") -Force
Get-ChildItem -Path (Join-Path $gecici "ff") -Recurse -Include ffmpeg.exe, ffprobe.exe | ForEach-Object { Copy-Item $_.FullName $Hedef -Force }

# 3) libmpv-2.dll (shinchiro mpv-winbuild "mpv-dev" paketi, .7z)
$mpvUrl = SonSurum "shinchiro/mpv-winbuild-cmake" '^mpv-dev-x86_64-(?!v3).*\.7z$'
$mpv7 = Join-Path $gecici "mpv-dev.7z"
Indir $mpvUrl $mpv7
$yediz = (Get-Command 7z -ErrorAction SilentlyContinue)
if (-not $yediz) { $yediz = (Get-Command "$env:ProgramFiles\7-Zip\7z.exe" -ErrorAction Stop) }
& $yediz.Source x $mpv7 "-o$(Join-Path $gecici 'mpv')" -y | Out-Null
$dll = Get-ChildItem -Path (Join-Path $gecici "mpv") -Recurse -Filter "libmpv-2.dll" | Select-Object -First 1
if (-not $dll) { throw "libmpv-2.dll arşivde bulunamadı" }
Copy-Item $dll.FullName $Hedef -Force

# 4) cloudflared (Cloudflare Tunnel; Apache-2.0) — chat webhook adresi için
Indir "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" (Join-Path $Hedef "cloudflared.exe")

# Doğrulama
foreach ($d in "ffmpeg.exe", "ffprobe.exe", "yt-dlp.exe", "libmpv-2.dll", "cloudflared.exe") {
    if (-not (Test-Path (Join-Path $Hedef $d))) { throw "eksik: $d" }
}
& (Join-Path $Hedef "ffmpeg.exe") -version | Select-Object -First 1
# SHA256 listesi (denetim için; kurulum paketine girer)
Get-ChildItem $Hedef -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | ForEach-Object {
    "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name } | Set-Content (Join-Path $Hedef "SHA256SUMS.txt") -Encoding ascii
Remove-Item -Recurse -Force $gecici -ErrorAction SilentlyContinue
Write-Host "Araçlar hazır: $Hedef"
