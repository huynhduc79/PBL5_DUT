#!/bin/sh
# install.sh - cai dich vu ghi am PBL5 len Linux cua board (chay bang root).
#   sh install.sh           # cai + bat tu chay khi boot (chua chay ngay)
#   sh install.sh --now     # cai + chay ngay
# /etc/pbl5/pbl5.conf chi duoc tao neu chua co (khong ghi de cau hinh ban da sua).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)

mkdir -p /opt/pbl5 /var/lib/pbl5 /etc/pbl5
for f in pbl5_ring.py pbl5_status.py pbl5_recorder.py pbl5_live.py; do
    [ -f "$HERE/$f" ] && cp "$HERE/$f" /opt/pbl5/
done
if [ ! -f /etc/pbl5/pbl5.conf ]; then
    cp "$HERE/pbl5.conf" /etc/pbl5/pbl5.conf
    echo "Tao /etc/pbl5/pbl5.conf (sua tai day: so ngay, SHIFT, IP laptop nghe truc tiep)"
fi

# Mang: systemd-networkd tu xin IP cho end0 moi khi cam day (truoc day phai go udhcpc tay)
if [ -f "$HERE/10-pbl5-end0.network" ]; then
    mkdir -p /etc/systemd/network
    cp "$HERE/10-pbl5-end0.network" /etc/systemd/network/
    # DNS lay tu networkd/resolved (file resolv.conf do udhcpc ghi tay se sai khi doi laptop <-> router)
    if [ -f /etc/resolv.conf ] && [ ! -L /etc/resolv.conf ] && [ -d /run/systemd/resolve ]; then
        ln -sf /run/systemd/resolve/resolv.conf /etc/resolv.conf
    fi
    killall udhcpc 2>/dev/null || true
    systemctl enable systemd-networkd 2>/dev/null || true
    systemctl restart systemd-networkd || true
    echo "Mang: end0 tu xin IP khi cam day (dang cho DHCP...)"
fi

# Man hinh dang nhap COM35 hien IP cua board (agetty thay \4{end0} bang IPv4 cua end0)
if [ -f /etc/issue ] && ! grep -q 'end0' /etc/issue; then
    printf '%s\n\n' 'PBL5 board - IP end0: \4{end0}' >> /etc/issue
fi

cp "$HERE/pbl5-recorder.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable pbl5-recorder.service
echo "Da cai vao /opt/pbl5, dich vu pbl5-recorder se tu chay moi lan boot."

if [ "$1" = "--now" ]; then
    systemctl restart pbl5-recorder.service
    sleep 3
    systemctl --no-pager status pbl5-recorder.service | head -n 15
fi
echo "Xem log:   journalctl -u pbl5-recorder -f"
echo "File xong: ls -l /var/lib/pbl5/ready/"
