"""
Ghi payload.bin vao phan vung HSS payload tren the microSD (Windows).

Phan vung HSS payload trong image Yocto co GPT type GUID
21686148-6449-6E6F-744E-656564454649 (thuong la phan vung 2, 8 MB, khong co filesystem).
Script tu doc bang GPT de tim dung phan vung, khong can biet offset.

Cach dung (mo PowerShell bang "Run as administrator"):
    python write_payload_sd.py                 # liet ke o dia, tim the SD
    python write_payload_sd.py --disk 2        # chay thu: doc GPT, kiem tra, KHONG ghi
    python write_payload_sd.py --disk 2 --write   # sao luu payload cu roi ghi payload moi

Thu tren file image (khong can the):
    python write_payload_sd.py --image core-image.wic
"""
import argparse
import datetime
import hashlib
import os
import subprocess
import sys
import uuid

HSS_TYPE_GUID = uuid.UUID("21686148-6449-6E6F-744E-656564454649")
MAX_SD_BYTES = 256 * 1024**3  # tu choi o dia lon hon 256 GB (chac chan khong phai the SD)
HERE = os.path.dirname(os.path.abspath(__file__))


def list_disks():
    ps = (
        "Get-Disk | Sort-Object Number | ForEach-Object { "
        "$d=$_; $hss=(Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue | "
        "Where-Object { $_.GptType -eq '{21686148-6449-6e6f-744e-656564454649}' }); "
        "'{0,-4} {1,-32} {2,8:N1} GB  bus={3,-6} boot={4,-5} HSS_payload={5}' -f "
        "$d.Number, $d.FriendlyName, ($d.Size/1GB), $d.BusType, $d.IsBoot, "
        "$(if($hss){'CO (phan vung '+$hss.PartitionNumber+')'}else{'-'}) }"
    )
    print("So  Ten o dia                            Dung luong  ...")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
    print("\nChon o dia co 'HSS_payload=CO' va dung luong ~15 GB, roi chay lai voi --disk <So>.")


def read_at(f, offset, length, sector):
    """Doc can theo sector (bat buoc voi \\\\.\\PhysicalDriveN)."""
    start = offset - (offset % sector)
    end = offset + length
    end += (-end) % sector
    f.seek(start)
    data = f.read(end - start)
    return data[offset - start: offset - start + length]


def find_hss_partition(f):
    for sector in (512, 4096):
        hdr = read_at(f, sector, 92, sector)
        if hdr[:8] == b"EFI PART":
            break
    else:
        sys.exit("LOI: khong tim thay bang GPT. Day khong phai the SD da ghi image Yocto.")

    entries_lba = int.from_bytes(hdr[72:80], "little")
    n_entries = int.from_bytes(hdr[80:84], "little")
    entry_size = int.from_bytes(hdr[84:88], "little")
    table = read_at(f, entries_lba * sector, n_entries * entry_size, sector)

    for i in range(n_entries):
        e = table[i * entry_size:(i + 1) * entry_size]
        if uuid.UUID(bytes_le=bytes(e[0:16])) == HSS_TYPE_GUID:
            first = int.from_bytes(e[32:40], "little")
            last = int.from_bytes(e[40:48], "little")
            return i + 1, first * sector, (last - first + 1) * sector, sector
    sys.exit("LOI: khong co phan vung HSS payload (GUID 21686148-...) tren o dia nay.")


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", type=int, help="So o dia (Get-Disk) cua the SD")
    ap.add_argument("--image", help="Thu tren file .wic thay vi the SD")
    ap.add_argument("--payload", default=os.path.join(HERE, "payload.bin"))
    ap.add_argument("--write", action="store_true", help="Thuc su ghi (mac dinh chi kiem tra)")
    args = ap.parse_args()

    if args.disk is None and args.image is None:
        list_disks()
        return

    payload = open(args.payload, "rb").read()
    print(f"Payload moi : {args.payload} ({len(payload)} bytes) sha256={sha256(payload)}")

    if args.image:
        path = args.image
        total = os.path.getsize(path)
    else:
        if args.disk == 0:
            sys.exit("LOI: o dia 0 thuong la o he thong cua laptop. Tu choi.")
        path = rf"\\.\PhysicalDrive{args.disk}"
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             f"(Get-Disk -Number {args.disk}).Size; (Get-Disk -Number {args.disk}).IsBoot"],
            capture_output=True, text=True).stdout.split()
        if len(out) < 2:
            sys.exit(f"LOI: khong doc duoc thong tin o dia {args.disk}.")
        total, is_boot = int(out[0]), out[1].lower() == "true"
        if is_boot or total > MAX_SD_BYTES:
            sys.exit(f"LOI: o dia {args.disk} la o khoi dong hoac qua lon ({total/1e9:.1f} GB). Tu choi.")

    mode = "r+b" if args.write else "rb"
    try:
        f = open(path, mode, buffering=0)
    except PermissionError:
        sys.exit("LOI: khong co quyen. Hay mo PowerShell bang 'Run as administrator'.")

    with f:
        num, offset, size, sector = find_hss_partition(f)
        print(f"O dia       : {path} ({total/1e9:.1f} GB), sector {sector} B")
        print(f"Phan vung   : #{num}, offset 0x{offset:X}, kich thuoc {size//1024} KB")
        if len(payload) > size:
            sys.exit("LOI: payload lon hon phan vung HSS.")

        old = read_at(f, offset, size, sector)
        if old[:4] != payload[:4]:
            sys.exit(f"LOI: 4 byte dau phan vung ({old[:4].hex()}) khac payload HSS ({payload[:4].hex()}). "
                     "Co the sai phan vung - dung lai de an toan.")
        print(f"Payload cu  : magic {old[:4].hex()} khop. sha256(phan dau)={sha256(old[:len(payload)])[:16]}...")

        if not args.write:
            print("\nCHAY THU xong, chua ghi gi. Them --write de ghi that.")
            return

        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = os.path.join(HERE, f"payload_backup_{stamp}.bin")
        with open(backup, "wb") as b:
            b.write(old)
        print(f"Da sao luu phan vung cu -> {backup}")

        data = payload + b"\x00" * ((-len(payload)) % sector)
        f.seek(offset)
        f.write(data)
        os.fsync(f.fileno())

        check = read_at(f, offset, len(payload), sector)
        if check != payload:
            sys.exit("LOI: doc lai khong khop! Ghi lai file sao luu bang --payload <file backup>.")
        print("GHI THANH CONG, da doc lai va xac nhan khop. Hay 'Eject' the SD truoc khi rut.")


if __name__ == "__main__":
    main()
