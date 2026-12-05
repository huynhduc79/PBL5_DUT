# build_rclone_riscv64.ps1 - (chay tren LAPTOP) build rclone cho board (Linux riscv64) tu ma nguon.
# rclone khong phat hanh ban linux-riscv64 chinh thuc, nhung Go build cheo duoc.
#
# Can: Go (https://go.dev/dl/ -> ban Windows amd64 .msi, ban moi nhat), git.
#   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\build_rclone_riscv64.ps1
# Ket qua: D:\PBL5\CKi\drive\rclone  (file Linux riscv64, ~50-70 MB, khong chay tren Windows)
param(
    [string]$Version = "v1.74.0",
    [string]$OutDir = "D:\PBL5\CKi\drive"
)
$ErrorActionPreference = "Stop"
if (-not (Get-Command go -ErrorAction SilentlyContinue)) {
    throw "Chua cai Go. Tai https://go.dev/dl/ (Windows amd64 .msi), cai xong MO LAI PowerShell roi chay lai."
}
Write-Host "Go: $(go version)"
$src = Join-Path $env:TEMP "rclone-src-$Version"
if (-not (Test-Path $src)) {
    Write-Host "Tai ma nguon rclone $Version ..." -ForegroundColor Cyan
    git clone --depth 1 --branch $Version https://github.com/rclone/rclone.git $src
    if ($LASTEXITCODE -ne 0) { throw "git clone loi" }
}
New-Item -ItemType Directory -Force $OutDir | Out-Null
$out = Join-Path $OutDir "rclone"
Write-Host "Build linux/riscv64 (vai phut) ..." -ForegroundColor Cyan
Push-Location $src
try {
    $env:GOOS = "linux"; $env:GOARCH = "riscv64"; $env:CGO_ENABLED = "0"
    go build -trimpath -ldflags "-s -w" -o $out .
    if ($LASTEXITCODE -ne 0) { throw "go build loi" }
} finally {
    Remove-Item Env:GOOS, Env:GOARCH, Env:CGO_ENABLED -ErrorAction SilentlyContinue
    Pop-Location
}
Get-Item $out | Format-Table Name, Length -AutoSize
Write-Host "Xong: $out (chep len board bang: scp $out board:/root/pbl5_drive/)" -ForegroundColor Green
