# lam_moi_token.ps1 - (chay tren LAPTOP bang PowerShell "Run as administrator")
# Dang nhap lai Google Drive cho rclone (token che do Testing chi song 7 ngay), roi chep rclone.conf moi
# sang D:\PBL5\CKi\drive\ va (neu board dang ket noi) day len board + khoi dong lai dich vu upload.
#
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\lam_moi_token.ps1
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\lam_moi_token.ps1 -NoBoard   # chi lam tren laptop
#
# Lam ngay TRUOC moi dot ghi dai va TRUOC buoi bao ve -> token con du 7 ngay.
param([switch]$NoBoard)
$ErrorActionPreference = "Stop"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { throw "Hay mo PowerShell bang 'Run as administrator' (can dung winnat de mo cong 53682)." }

Write-Host "== 1/4 Tam dung WinNAT de nha cong 53682" -ForegroundColor Cyan
net stop winnat 2>$null | Out-Null
try {
    Write-Host "== 2/4 Dang nhap lai Google: tra loi y, y, y; trinh duyet mo -> chon tai khoan -> Continue/Allow; Shared Drive: n" -ForegroundColor Cyan
    rclone config reconnect gdrive:
    if ($LASTEXITCODE -ne 0) { throw "rclone reconnect loi" }
} finally {
    net start winnat 2>$null | Out-Null
    Write-Host "   (da bat lai WinNAT)"
}

Write-Host "== 3/4 Kiem tra Drive + chep rclone.conf" -ForegroundColor Cyan
rclone lsd gdrive:
if ($LASTEXITCODE -ne 0) { throw "Khong doc duoc Drive sau khi dang nhap lai." }
New-Item -ItemType Directory -Force D:\PBL5\CKi\drive | Out-Null
Copy-Item (rclone config file | Select-Object -Last 1) D:\PBL5\CKi\drive\rclone.conf -Force
Write-Host "   -> D:\PBL5\CKi\drive\rclone.conf (token moi, song 7 ngay tu bay gio: $((Get-Date).AddDays(7).ToString('dd/MM HH:mm')))"

if ($NoBoard) { Write-Host "Xong (khong day len board)." -ForegroundColor Green; return }
Write-Host "== 4/4 Day len board + khoi dong lai pbl5-upload" -ForegroundColor Cyan
scp D:\PBL5\CKi\drive\rclone.conf board:/etc/pbl5/rclone.conf
if ($LASTEXITCODE -ne 0) { Write-Host "Khong chep duoc len board (board chua cam / sai IP?). Chay lai khi co board." -ForegroundColor Yellow; return }
ssh board "chmod 600 /etc/pbl5/rclone.conf; systemctl restart pbl5-upload; sleep 3; journalctl -u pbl5-upload -n 3 --no-pager"
Write-Host "Xong." -ForegroundColor Green
