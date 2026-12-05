# keo_drive.ps1 - (chay tren LAPTOP) keo file .chau tu Google Drive ve laptop, tu giai ma ra WAV.
#
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\keo_drive.ps1            # moi 60 s, Ctrl+C de dung
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\keo_drive.ps1 -Once      # keo 1 lan roi thoat
#   ... -NoDecode       chi keo file ma hoa, khong giai ma
#   ... -Report         sau khi keo, tao bao cao so sanh ban ma / ban ro cho ngay moi nhat
#
# "rclone copy" chi THEM file moi ve laptop, KHONG xoa gi tren Drive.
# Can: rclone.exe (Windows) da cau hinh remote "gdrive" (rclone config), Python + repo PBL5_DUT.
param(
    [string]$Remote = "gdrive:PBL5/recordings",
    [string]$Dest = "D:\PBL5\CKi\captures\drive",
    [string]$Key = "D:\PBL5\CKi\linux\dev_key_00_1f.hex",
    [int]$Interval = 60,
    [switch]$Once,
    [switch]$NoDecode,
    [switch]$Report
)
$ErrorActionPreference = "Stop"
if (-not (Get-Command rclone -ErrorAction SilentlyContinue)) { throw "Chua co rclone.exe trong PATH (xem muc 11.1 huong dan)." }
$repo = "D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1"
New-Item -ItemType Directory -Force $Dest | Out-Null

function Pull-Once {
    $t = Get-Date -Format "HH:mm:ss"
    rclone copy $Remote $Dest --include "*.chau" --transfers 4 --log-level ERROR
    if ($LASTEXITCODE -ne 0) { Write-Host "$t rclone loi (mang? token?) - thu lai sau" -ForegroundColor Yellow; return }
    $new = @(Get-ChildItem $Dest -Recurse -Filter *.chau | Where-Object { -not (Test-Path ([IO.Path]::ChangeExtension($_.FullName, ".wav"))) })
    $all = @(Get-ChildItem $Dest -Recurse -Filter *.chau).Count
    Write-Host "$t Tong $all file tren laptop, $($new.Count) file moi chua giai ma"
    if (-not $NoDecode) {
        foreach ($f in $new) {
            python "$repo\tools\decode_chau.py" $f.FullName --key $Key
        }
    }
}

do {
    Pull-Once
    if ($Once) { break }
    Start-Sleep -Seconds $Interval
} while ($true)

if ($Report) {
    $day = Get-ChildItem $Dest -Directory | Sort-Object Name | Select-Object -Last 1
    if ($day) { python D:\PBL5\CKi\linux\compare_chau.py $day.FullName --open }
}
