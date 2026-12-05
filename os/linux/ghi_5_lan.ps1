# ghi_5_lan.ps1 - (chay tren LAPTOP) ghi N lan x S giay tren board, keo file ma hoa ve,
# giai ma, so sanh pho ban ma / ban ro, mo bao cao HTML (xem hinh + nghe).
#
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\ghi_5_lan.ps1
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\ghi_5_lan.ps1 -Shift 2
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\ghi_5_lan.ps1 -Src sine -Count 2
#
# Can: "ssh board" chay duoc (file C:\Users\<ban>\.ssh\config), /root/pbl5 da co script tren board.
param(
    [int]$Count = 5,
    [int]$Seconds = 10,
    [int]$Shift = 0,
    [ValidateSet("mic", "ramp", "sine")][string]$Src = "mic",
    [string]$OutRoot = "D:\PBL5\CKi\captures"
)
$ErrorActionPreference = "Stop"
$stamp  = Get-Date -Format "yyyyMMdd_HHmmss"
$remote = "/root/rec_$stamp"
$local  = Join-Path $OutRoot "run_$stamp"
$loop   = (1..$Count) -join " "

# Moi lan: 1 file ~S giay (--seconds S+1 de khong bi cat thanh 2 file), ctr moi moi lan.
$cmd = 'systemctl stop pbl5-recorder 2>/dev/null; cd /root/pbl5 || exit 1; ' +
       ('for i in {0}; do echo; echo === LAN $i/{1}: NOI VAO MICRO {2} GIAY ===; ' -f $loop, $Count, $Seconds) +
       ('python3 pbl5_recorder.py --src {0} --shift {1} --seconds {2} --duration {3} --dir {4} || exit 1; sleep 1; done; ' -f $Src, $Shift, ($Seconds + 1), $Seconds, $remote) +
       ('echo; ls -l {0}/ready' -f $remote)

Write-Host "== 1/3 Ghi $Count lan x $Seconds s (nguon $Src, SHIFT $Shift) tren board -> $remote" -ForegroundColor Cyan
ssh board $cmd
if ($LASTEXITCODE -ne 0) { throw "Ghi tren board loi (ma $LASTEXITCODE). Kiem COM36 / ssh board." }

Write-Host "== 2/3 Keo file ma hoa ve $local" -ForegroundColor Cyan
New-Item -ItemType Directory -Force $local | Out-Null
scp "board:$remote/ready/*.chau" "$local\"
if ($LASTEXITCODE -ne 0) { throw "scp loi (ma $LASTEXITCODE)." }
Get-ChildItem $local\*.chau | Format-Table Name, Length -AutoSize

Write-Host "== 3/3 Giai ma + so sanh pho (moi file mat vai chuc giay)" -ForegroundColor Cyan
python D:\PBL5\CKi\linux\compare_chau.py $local --open
if ($LASTEXITCODE -ne 0) { throw "compare_chau.py loi." }
Write-Host "Xong. Bao cao: $local\bao_cao.html" -ForegroundColor Green
