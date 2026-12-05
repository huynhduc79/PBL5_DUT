#!/bin/sh
# install_upload.sh - (chay tren BOARD, bang root) cai rclone + dich vu day file len Google Drive.
#
# Truoc do chep vao /root/pbl5_drive/ (tu laptop):  rclone (ban riscv64), rclone.conf, [cacert.pem]
# va thu muc /root/pbl5 da co pbl5_upload.sh + pbl5-upload.service.
#   sh /root/pbl5/install_upload.sh            # cai + bat dich vu
DRV=${DRV:-/root/pbl5_drive}
HERE=$(cd "$(dirname "$0")" && pwd)
RC=/usr/local/bin/rclone

die() { echo "LOI: $*"; exit 1; }

[ -f "$DRV/rclone" ]      || die "Thieu $DRV/rclone (ban riscv64 build tren laptop, muc 11.1 buoc 4)"
[ -f "$DRV/rclone.conf" ] || die "Thieu $DRV/rclone.conf (tao bang 'rclone config' tren laptop, muc 11.1 buoc 5, 7)"
[ -f "$DRV/cacert.pem" ]  || echo "CANH BAO: thieu $DRV/cacert.pem - neu gap loi x509 thi chep file nay len"

# Anh Yocto core-image-minimal KHONG co san /usr/local/bin -> tu tao
mkdir -p /usr/local/bin /etc/pbl5 /opt/pbl5           || die "khong tao duoc thu muc"
cp "$DRV/rclone" "$RC"                                || die "khong chep duoc rclone vao $RC"
chmod 755 "$RC"
cp "$DRV/rclone.conf" /etc/pbl5/rclone.conf           || die "khong chep duoc rclone.conf"
chmod 600 /etc/pbl5/rclone.conf
if [ -f "$DRV/cacert.pem" ]; then
    cp "$DRV/cacert.pem" /etc/pbl5/cacert.pem && chmod 644 /etc/pbl5/cacert.pem
fi
cp "$HERE/pbl5_upload.sh" /opt/pbl5/                  || die "thieu $HERE/pbl5_upload.sh"
chmod 755 /opt/pbl5/pbl5_upload.sh
cp "$HERE/pbl5-upload.service" /etc/systemd/system/   || die "thieu $HERE/pbl5-upload.service"

# rclone phai chay duoc tren board (ban riscv64, khong phai ban Windows/amd64)
VER=$("$RC" version 2>&1 | head -n 1)
case "$VER" in
    rclone*) echo "== $VER" ;;
    *) die "rclone khong chay duoc tren board: '$VER'. File /root/pbl5_drive/rclone phai la ban linux riscv64 \
(build bang build_rclone_riscv64.ps1), khong phai rclone.exe cua Windows." ;;
esac

[ -f /etc/pbl5/cacert.pem ] && export SSL_CERT_FILE=/etc/pbl5/cacert.pem
echo "== Thu ket noi Drive:"
"$RC" --config /etc/pbl5/rclone.conf lsd gdrive: --max-depth 1 || \
    die "KHONG ket noi duoc Drive. Kiem: mang (ping google.com), gio (timedatectl), chung chi CA (cacert.pem), token (rclone.conf)."

systemctl daemon-reload
systemctl enable --now pbl5-upload.service
sleep 2
systemctl --no-pager status pbl5-upload.service | head -n 12
echo "Xem log: journalctl -u pbl5-upload -f"
