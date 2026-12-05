#!/bin/sh
# pbl5_upload.sh - (chay tren BOARD) day file .chau da ghi xong tu /var/lib/pbl5/ready len Google Drive.
#
# Dung "rclone move": chi xoa file tren board SAU KHI Drive da nhan du (rclone tu so kich thuoc/hash).
# Mat mang / het han token -> giu file, thu lai sau INTERVAL giay. File ghi do (*.part) nam o spool/, khong dung toi.
# Moi ngay (UTC) mot thu muc tren Drive: <REMOTE>/YYYY-MM-DD/rec_....chau
#
# Chay tay:  sh /opt/pbl5/pbl5_upload.sh          Dich vu: systemctl start pbl5-upload
READY=${READY:-/var/lib/pbl5/ready}
REMOTE=${REMOTE:-gdrive:PBL5/recordings}
CONF=${CONF:-/etc/pbl5/rclone.conf}
INTERVAL=${UPLOAD_INTERVAL:-${INTERVAL:-20}}
RCLONE=${RCLONE:-/usr/local/bin/rclone}

# Anh Yocto co the thieu bo chung chi CA -> dung file chep tu laptop neu co
if [ -f /etc/pbl5/cacert.pem ]; then
    export SSL_CERT_FILE=/etc/pbl5/cacert.pem
fi

[ -x "$RCLONE" ] || { echo "Khong thay $RCLONE"; exit 1; }
[ -f "$CONF" ]   || { echo "Khong thay $CONF (chep rclone.conf tu laptop)"; exit 1; }
mkdir -p "$READY"

echo "pbl5-upload: $READY -> $REMOTE/<ngay>, moi $INTERVAL s"
while true; do
    n=$(ls "$READY"/*.chau 2>/dev/null | wc -l)
    if [ "$n" -gt 0 ]; then
        day=$(date -u +%Y-%m-%d)
        echo "Dang day $n file -> $REMOTE/$day"
        if "$RCLONE" --config "$CONF" move "$READY" "$REMOTE/$day" \
               --include "*.chau" --min-age 2s --transfers 2 \
               --retries 3 --low-level-retries 10 --log-level NOTICE; then
            echo "Xong. Con lai tren board: $(ls "$READY"/*.chau 2>/dev/null | wc -l) file"
        else
            echo "Loi upload (mat mang / sai gio / het token?). Giu file, thu lai sau $INTERVAL s"
        fi
    fi
    sleep "$INTERVAL"
done
