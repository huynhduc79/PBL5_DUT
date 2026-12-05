# PBL5 – Hướng dẫn chạy toàn hệ thống

> Thu âm INMP441 → mã hóa trên FPGA → FreeRTOS (U54_1) đóng block `.chau` → Linux (U54_2..4) ghi file → lấy dữ liệu qua Ethernet.
> Board: PolarFire SoC Discovery Kit · Cập nhật: 26/11/2026

Làm lần lượt từ trên xuống. Phần có ghi **(một lần)** chỉ cần làm khi dựng hệ mới; phần **(mỗi lần sửa code)** làm lại mỗi khi đổi firmware FreeRTOS.

Quy ước trong tài liệu:
- **[PC]** = gõ trong PowerShell trên laptop, dấu nhắc `PS D:\...>`.
- **[BOARD]** = gõ trong Linux của board (COM35 hoặc `ssh board`), dấu nhắc `root@mpfs-disco-kit:~#`.
- Gõ `exit` để từ board quay về laptop. **Không** gõ `scp`/`ssh` khi đang ở dấu nhắc của board.

---

## Mục lục

0. [Tổng quan](#0-tổng-quan)
1. [Chuẩn bị phần mềm trên laptop](#1-chuẩn-bị-phần-mềm-trên-laptop-một-lần)
2. [Nối phần cứng](#2-nối-phần-cứng)
3. [Nạp bitstream FPGA + HSS vào board](#3-nạp-bitstream-fpga--hss-vào-board-một-lần)
4. [Ghi ảnh Linux vào thẻ SD và vá boot.scr](#4-ghi-ảnh-linux-vào-thẻ-sd-và-vá-bootscr-một-lần)
5. [Build FreeRTOS, tạo payload, ghi payload vào thẻ](#5-build-freertos-tạo-payload-ghi-payload-mỗi-lần-sửa-code)
6. [Boot board và kiểm tra](#6-boot-board-và-kiểm-tra)
7. [Cấp mạng cho board qua laptop](#7-cấp-mạng-cho-board-qua-laptop)
8. [Đưa phần mềm Linux lên board](#8-đưa-phần-mềm-linux-lên-board)
9. [Thu âm](#9-thu-âm)
10. [Lấy dữ liệu về laptop, giải mã, nghe](#10-lấy-dữ-liệu-về-laptop-giải-mã-nghe)
11. [Bước cuối: ghi 5 ngày → Google Drive mỗi phút → laptop](#11-bước-cuối-ghi-5-ngày--google-drive-mỗi-phút--laptop)
12. [Xử lý sự cố](#12-xử-lý-sự-cố)
13. [Phụ lục](#13-phụ-lục)
14. [Thay khóa mã hóa thật (K_master trong sNVM)](#14-thay-khóa-mã-hóa-thật-k_master-trong-snvm)

---

## 0. Tổng quan

```
 INMP441 ──I2S──► FPGA audio_crypt_top @0x4000_0500  (mã hóa chaos, fs = 15 625 Hz)
                        │ out_fifo
                        ▼
 U54_1  FreeRTOS  ── rút FIFO mỗi 10 ms → block .chau 142 B + CRC16
                        │ bộ đệm vòng DDR @0x91F0_1000 (4096 ô, ~16,8 s)
                        ▼
 U54_2..4 Linux   ── pbl5_recorder.py → /var/lib/pbl5/ready/rec_*.chau (60 s/file)
                        │ Ethernet (end0)
                        ▼
 Laptop           ── scp về, giải mã bằng khóa → .wav     (sau này: Google Drive)
```

| Thành phần | Chạy ở | Nhiệm vụ |
|---|---|---|
| HSS v2026.04.1 | E51, eNVM | Boot, nạp FreeRTOS cho U54_1 và U-Boot/Linux cho U54_2..4 |
| FreeRTOS | U54_1, M-mode, `0x91800000` | Tự kiểm khối mã hóa, chờ lệnh START/STOP từ Linux, đóng block `.chau` |
| Linux Yocto v2025.03 | U54_2..4 | Ra lệnh ghi, ghi file, cấp ctr, (sau này) upload |

Thư mục trên laptop:

| Đường dẫn | Nội dung |
|---|---|
| `D:\PBL5\CKi\MPFS_DISCOVERY.job` | Bitstream FPGA + sNVM + HSS (nạp bằng FlashPro Express) |
| `D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1\` | Repo FPGA: RTL, script Libero, `refmodel`, `tools\decode_chau.py` |
| `D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos\` | Project SoftConsole của FreeRTOS |
| `D:\PBL5\CKi\amp_pack\` | Đóng gói payload HSS: `amp_config.yaml`, `u-boot.bin`, `write_payload_sd.py`, `patch_bootscr.py` |
| `D:\PBL5\CKi\linux\` | Script chạy trên board và trên laptop |
| `D:\PBL5\CKi\captures\` | File `.chau` / `.wav` lấy về |
| `D:\PBL5\disco-linux.img` | Ảnh Yocto cho thẻ SD |
| `D:\PBL5\hss-payload-generator\binaries\` | `hss-payload-generator.exe` |

---

## 1. Chuẩn bị phần mềm trên laptop (một lần)

| Phần mềm | Dùng để |
|---|---|
| Libero SoC 2026.1 (kèm **FlashPro Express**) | Nạp bitstream (mục 3) |
| SoftConsole | Build FreeRTOS (mục 5) |
| Python 3 | Chạy các script `.py` trên laptop |
| balenaEtcher hoặc USBImager hoặc Win32 Disk Imager | Ghi ảnh Linux ra thẻ SD (mục 4) |
| MobaXterm hoặc PuTTY | Mở cổng COM 115200 8N1 |
| OpenSSH (có sẵn trong Windows 10/11) | `ssh`, `scp` |

Tạo file cấu hình SSH `C:\Users\<tên_bạn>\.ssh\config` (không có đuôi `.txt`):

```
Host board
    HostName 192.168.137.69
    User root
    Ciphers aes256-gcm@openssh.com
```

- `Ciphers aes256-gcm@openssh.com` là **bắt buộc**: thuật toán mặc định của Windows gây lỗi `Corrupted MAC on input` với board này.
- `HostName` sửa lại theo IP thật của board ở mục 7.

---

## 2. Nối phần cứng

**Tắt nguồn board trước khi cắm dây.**

### 2.1 Micro INMP441 → header Raspberry Pi của board

Chân 1 là chân có **ô hàn vuông**. Một hàng là các chân lẻ (1, 3, 5, …), hàng kia là các chân chẵn (2, 4, 6, …).

| INMP441 | Chân header | Tín hiệu |
|---|---|---|
| VDD | **1** | 3,3 V |
| GND | **6** | GND |
| **L/R** | **9** (hoặc GND bất kỳ) | **Bắt buộc nối GND**: micro phát kênh trái |
| SCK | **12** | xung 1 MHz từ FPGA |
| WS | **35** | 15,625 kHz từ FPGA |
| SD | **38** | dữ liệu từ micro vào FPGA |

Dây ngắn dưới 20 cm. Không cắm cảm biến DHT11 cũ.

### 2.2 Dây khác

| Dây | Nối |
|---|---|
| USB (cổng UART/JTAG của board) | Laptop. Windows thấy **3 cổng COM** |
| Dây LAN | Cổng RJ45 của board ↔ cổng LAN của laptop |
| Nguồn | Adapter của board |

### 2.3 Cổng COM (máy hiện tại)

| Cổng | Hiển thị | Ghi chú |
|---|---|---|
| **COM34** | HSS + Linux `ttyS0` | Log boot |
| **COM35** | Linux `ttyS1` | Đăng nhập `root`, gõ lệnh |
| **COM36** | FreeRTOS (U54_1) | Kết quả tự kiểm, log ghi âm mỗi giây |

Trên máy khác số COM có thể khác. Mở **Device Manager → Ports (COM & LPT)** để xem.

---

## 3. Nạp bitstream FPGA + HSS vào board (một lần)

Chỉ làm khi board mới hoặc đang chạy bitstream khác (ví dụ bản DHT11 cũ). File `.job` gồm **fabric + sNVM + eNVM (HSS v2026.04.1)**.

1. Cắm USB và nguồn board.
2. Mở **FlashPro Express** → **Project → New Job Project from FlashPro Express Job**.
   - Job file: `D:\PBL5\CKi\MPFS_DISCOVERY.job`
   - Project location: thư mục ngắn, ví dụ `D:\PBL5\CKi\fpe`
3. Bấm **Refresh/Rescan Programmers**, phải thấy chip `MPFS095T`.
4. Action: **PROGRAM**, bấm **RUN**. Chờ đến khi báo **PASSED** (vài phút).

> Dựng lại bitstream từ mã nguồn (chỉ khi RTL đổi): Libero → Ctrl+U → `PBL5_DUT-fpga-rtl-v1\fpga\soc\MPFS_DISCOVERY_KIT_REFERENCE_DESIGN.tcl` → Synthesize → Place and Route → Verify Timing → Ctrl+U → `pbl5_step4_hss_bitstream.tcl` → file `fpga\soc\fpe_job\MPFS_DISCOVERY.job`. Chi tiết trong `fpga\soc\README_PBL5.md`.

**Không** dùng `D:\PBL5\hss-envm-wrapper.mpfs-disco-kit.hex` (bản cũ của DHT11).

---

## 4. Ghi ảnh Linux vào thẻ SD và vá boot.scr (một lần)

Ghi ảnh mới sẽ **xóa** payload và bản vá `boot.scr` cũ. Sau mục này phải làm tiếp mục 5.

### 4.1 Ghi ảnh Yocto

1. Cắm thẻ microSD vào laptop.
2. Mở balenaEtcher (hoặc USBImager / Win32 Disk Imager):
   - Image: `D:\PBL5\disco-linux.img`
   - Target: **đúng thẻ SD** (khoảng 15 GB). Kiểm kỹ, đừng chọn ổ cứng laptop.
   - Bấm **Flash**.
3. Windows hỏi *"Format disk?"* thì bấm **Cancel**.

### 4.2 Vá `boot.scr` cho Linux chừa chỗ cho FreeRTOS

Bản vá thêm vào device tree: giữ riêng vùng `0x91800000` (8 MB) cho FreeRTOS và tắt `cpu@1` trong Linux. Thiếu bước này Linux sẽ đè lên FreeRTOS.

1. Mở File Explorer, tìm ổ **boot** của thẻ (có `fitImage`, `boot.scr`), ví dụ `E:`.
2. **[PC]** Chạy thử, chưa ghi:
   ```powershell
   cd D:\PBL5\CKi\amp_pack; python patch_bootscr.py E:\
   ```
3. **[PC]** Ghi thật:
   ```powershell
   python patch_bootscr.py E:\ --write
   ```
   Phải thấy `DA GHI E:\boot.scr...`. Bản cũ được giữ thành `boot.scr.bak`.

Trả lại bản gốc (nếu cần): `python patch_bootscr.py E:\ --restore`.

---

## 5. Build FreeRTOS, tạo payload, ghi payload (mỗi lần sửa code)

### 5.1 Build trong SoftConsole

1. Mở SoftConsole, workspace `D:\PBL5\CKi\RTOS`.
   - Lần đầu: **File → Import → Existing Projects into Workspace** → chọn `D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos`.
2. Bấm chuột phải vào project → **Refresh** (F5) để thấy file mới.
3. Chọn cấu hình **Master-Default** → **Build** (biểu tượng búa).
4. Kết quả: `D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos\Master-Default\mpfs-rpmsg-master.elf`.

### 5.2 Tạo payload HSS

`amp_config.yaml` đang tìm file tên `dht11_amp.elf` (tên cũ, nội dung là firmware audio).

**[PC]**
```powershell
Copy-Item D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos\Master-Default\mpfs-rpmsg-master.elf D:\PBL5\CKi\amp_pack\dht11_amp.elf
```
```powershell
cd D:\PBL5\CKi\amp_pack; & D:\PBL5\hss-payload-generator\binaries\hss-payload-generator.exe -c amp_config.yaml payload.bin
```
Phải chạy **trong thư mục `amp_pack`** vì yaml gọi `dht11_amp.elf` và `u-boot.bin` bằng đường dẫn tương đối.

### 5.3 Ghi payload vào thẻ SD

Tắt board, rút thẻ cắm vào laptop. Mở PowerShell bằng **Run as administrator**.

1. Liệt kê ổ đĩa, tìm dòng có `HSS_payload=CO`, dung lượng khoảng 15 GB:
   ```powershell
   cd D:\PBL5\CKi\amp_pack; python write_payload_sd.py
   ```
2. Chạy thử (thay `2` bằng số ổ của thẻ):
   ```powershell
   python write_payload_sd.py --disk 2
   ```
   Phải thấy `Payload cu : magic ... khop`.
3. Ghi thật:
   ```powershell
   python write_payload_sd.py --disk 2 --write
   ```
   Phải thấy `GHI THANH CONG, da doc lai va xac nhan khop`. Payload cũ được sao lưu thành `payload_backup_<ngày>.bin`.
4. **Eject** thẻ trong Windows rồi mới rút ra, cắm vào board.

---

## 6. Boot board và kiểm tra

Mở cả 3 cổng COM (115200 8N1) **trước** khi bật nguồn.

### 6.1 COM34 – HSS

Phải thấy:
- Banner HSS, dòng `DESIGNID: MPFS_DISCOVERY_KIT`.
- `boot_service(u54_1)::Processing boot image: "dht11_amp.elf"`.
- `boot_service(u54_2)::Registering domain "u-boot.bin" (hart mask 0x1c)`.
- Sau đó U-Boot rồi Linux. Các dòng `loop ... took ... ticks` là log định kỳ của HSS, bình thường.

**Đừng gõ phím** trong cửa sổ này lúc HSS đang boot (dấu nhắc `>>` là HSS, không phải U-Boot).

### 6.2 COM36 – FreeRTOS

```
[FreeRTOS - U54_1] PBL5 audio_crypt - BUOC 4 @ 0x40000500
[A] VERSION = 0x00020100 (mong doi 0x00020100) -> PASS
[C] REG ENC: b44a 646d f72c (mong doi b44a 646d f72c) -> PASS (rc=0)
[2] CRC16 -> PASS
[FreeRTOS] San sang. Cho lenh START tu Linux (pbl5_recorder.py) @ 0x91f00800
[FreeRTOS] Dang cho lenh START (ctr cuoi da dung 0x00001000)      <- lặp mỗi 10 s
```

FreeRTOS **không tự ghi âm**; nó chờ lệnh từ Linux (mục 9).

### 6.3 LED1 (do FreeRTOS điều khiển qua GPIO2[17])

| LED1 | Nghĩa |
|---|---|
| Nháy chậm: sáng 1 s, tắt 1 s | Tự kiểm PASS, đang chờ lệnh |
| Nháy nhanh: 0,25 s | Đang ghi âm, mọi thứ OK |
| Sáng liên tục | Đang ghi nhưng có lỗi (mất mẫu, CRC, thứ tự) |
| Nháy rất nhanh: 0,15 s | Tự kiểm FAIL (thường do chưa nạp bitstream mã hóa) |

### 6.4 COM35 – Linux

1. Đăng nhập `root` (không có mật khẩu).
2. **[BOARD]** Kiểm Linux chỉ dùng 3 hart:
   ```
   grep -c processor /proc/cpuinfo
   ```
   Phải ra **3**. Ra 4 nghĩa là chưa vá `boot.scr` (mục 4.2).
3. **[BOARD]** Đọc trạng thái FreeRTOS và FPGA từ Linux (sau mục 8):
   ```
   python3 /root/pbl5/pbl5_status.py
   ```

---

## 7. Cấp mạng cho board qua laptop

Laptop vào Internet bằng Wi-Fi và chia sẻ cho board qua dây LAN (Windows ICS). Board nhận IP dải `192.168.137.x`.

### 7.1 Bật ICS trên Windows (một lần)

1. **Win + R** → `ncpa.cpl` → Enter.
2. Bấm chuột phải vào **Wi-Fi** (card có Internet) → **Properties** → tab **Sharing**.
3. Tick **Allow other network users to connect through this computer's Internet connection**.
4. *Home networking connection*: chọn **Ethernet** (card nối với board) → OK.
5. Wi-Fi sẽ hiện chữ **Shared**. Card Ethernet tự nhận IP `192.168.137.1`; dòng "Mạng không xác định" là bình thường.

### 7.2 Trên board

Card mạng của board tên là **`end0`** (không phải `eth0`).

**[BOARD]** Xem IP:
```
ip -4 addr show end0 | grep inet
```
Thấy `inet 192.168.137.xx/24 ... dynamic end0` là đã có mạng. Nếu chưa có:
```
udhcpc -i end0
```
**[BOARD]** Kiểm Internet:
```
ping -c 3 8.8.8.8 && ping -c 3 google.com
```
**[BOARD]** Kiểm giờ (cần đúng cho upload HTTPS sau này):
```
timedatectl | grep -E "Universal|synchronized"
```
Phải thấy `System clock synchronized: yes`. Giờ hiển thị là **UTC** (giờ Việt Nam trừ 7). **Không** dùng `date -s`.

### 7.3 Cập nhật IP cho SSH

IP có thể đổi sau mỗi lần boot. Sửa dòng `HostName` trong `C:\Users\<tên_bạn>\.ssh\config`, rồi thử:

**[PC]**
```powershell
ssh board "uname -a"
```
Lần đầu được hỏi `Are you sure you want to continue connecting` thì gõ `yes`.

Đèn ở cổng RJ45: một đèn **sáng đứng** = đã nối dây; đèn kia **chỉ nháy khi có dữ liệu** đi qua.

### 7.4 Tìm IP của board (cắm vào laptop hoặc cắm vào router)

Board luôn tự xin IP bằng DHCP trên `end0`, dù cắm vào laptop (ICS) hay router. Chỉ khác **ai cấp IP** và **dải IP**:

| Cắm vào | Ai cấp IP | Dải IP board | IP laptop (dùng cho `--live-to`) |
|---|---|---|---|
| Cổng LAN laptop (ICS, mục 7.1) | Windows ICS | `192.168.137.x` | **`192.168.137.1`** (cố định) |
| Router (Wi-Fi nhà / modem) | Router | Dải của router, ví dụ `192.168.1.x` | IP laptop trong mạng đó: **[PC]** `ipconfig` → dòng IPv4 của card đang nối router |

Tìm IP board, dùng cách nào cũng được:

1. **Màn hình đăng nhập COM35** (sau khi chạy `install.sh` ở mục 11): ngay trên `login:` có dòng `PBL5 board - IP end0: 192.168.x.y`.
   Hoặc đăng nhập rồi gõ **[BOARD]** `ip -4 addr show end0 | grep inet`.
2. **Tên mạng `mpfs-disco-kit.local`** (board chạy Avahi/mDNS, không cần biết IP):
   ```powershell
   ping -4 -n 2 mpfs-disco-kit.local
   ```
   Có trả lời thì sửa `.ssh\config` thành `HostName mpfs-disco-kit.local` – từ đó **không phải sửa IP nữa**, kể cả khi đổi laptop ↔ router. Một số mạng (trường, công ty) chặn mDNS → dùng cách khác.
3. **Theo địa chỉ MAC** của board **`00:04:a3:0e:c0:9e`** – **[PC]**, đổi `192.168.137` thành dải mạng của bạn nếu cắm router:
   ```powershell
   1..254 | % { ping -n 1 -w 100 "192.168.137.$_" > $null }; arp -a | findstr /i "00-04-a3-0e-c0-9e"
   ```
   Lệnh quét mất khoảng 30–60 s; dòng in ra có IP của board.
4. **Router**: mở trang quản trị (thường `192.168.1.1` hoặc `192.168.0.1`) → *DHCP Clients / Thiết bị đã kết nối* → tìm `mpfs-disco-kit` hoặc MAC trên. Nên đặt **DHCP Reservation** (gán IP cố định) cho MAC này.

Mạng có trang đăng nhập (captive portal – Wi-Fi trường, quán cà phê) **không dùng được**: board không tự đăng nhập. Dùng router nhà, hoặc điện thoại phát Wi-Fi → laptop → ICS.

---

## 8. Đưa phần mềm Linux lên board

**[PC]**
```powershell
ssh board "rm -rf /root/pbl5"; scp -r D:\PBL5\CKi\linux board:/root/pbl5
```
**Phải xóa thư mục cũ trước** (lệnh trên đã có `rm -rf`): nếu `/root/pbl5` đã tồn tại, `scp -r` sẽ chép thành `/root/pbl5/linux/` và board vẫn chạy script cũ. Các file đã cài ở `/opt/pbl5`, `/etc/pbl5` và dữ liệu `/var/lib/pbl5` không bị ảnh hưởng.

Thư mục `/root/pbl5` nằm trên phân vùng `root` của thẻ, **không mất** khi ghi lại payload (mục 5), chỉ mất khi ghi lại ảnh Yocto (mục 4).

| Script | Chạy ở | Dùng để |
|---|---|---|
| `pbl5_recorder.py` | board | Ghi âm ra file `.chau` 60 s (dịch vụ chính) |
| `pbl5_ring.py` | board | Đọc bộ đệm vòng DDR (được recorder dùng) |
| `pbl5_status.py` | board | Xem trạng thái FreeRTOS + FPGA |
| `pbl5_live.py` | board | Gửi luồng trực tiếp sang laptop để nghe ngay |
| `install.sh`, `pbl5-recorder.service` | board | Cài dịch vụ tự chạy khi boot |
| `live_player.py` | laptop | Nhận luồng trực tiếp, giải mã, phát loa |
| `check_ramp.py` | laptop | Kiểm file ghi từ nguồn RAMP |
| `analyze_chau.py` | laptop | Chẩn đoán tín hiệu micro |
| `dev_key_00_1f.hex` | laptop | Khóa thử để giải mã |

Không có mạng thì chép qua thẻ SD: chép file vào ổ `boot` (E:) của thẻ, rồi trên board chạy `mkdir -p /mnt/boot && mount /dev/mmcblk0p1 /mnt/boot && mkdir -p /root/pbl5 && cp /mnt/boot/*.py /mnt/boot/*.sh /mnt/boot/*.service /root/pbl5/`.

---

## 9. Thu âm

Mọi lệnh ghi đều tự **đặt trước một khối ctr 2²⁰ mới** (lưu ở `/var/lib/pbl5/ctr_reserved`) nên không bao giờ dùng lại keystream. Ctr nhảy qua mỗi lần chạy là đúng thiết kế.

Chỉ chạy **một** chương trình ra lệnh cho FreeRTOS cùng lúc: hoặc dịch vụ `pbl5-recorder`, hoặc chạy tay, hoặc `pbl5_live.py`. Nếu dịch vụ đang chạy, dừng nó trước: `systemctl stop pbl5-recorder`.

### 9.1 Thử nhanh không cần micro

**RAMP** (dãy 0, 1, 2… để máy kiểm, không để nghe):
```
cd /root/pbl5 && python3 pbl5_recorder.py --src ramp --seconds 5 --duration 6 --dir /root/test_ramp
```
**SINE** (tiếng bíp 1 kHz để nghe thử đường giải mã):
```
cd /root/pbl5 && python3 pbl5_recorder.py --src sine --seconds 5 --duration 6 --dir /root/test_sine
```

### 9.2 Ghi micro bằng tay

**[BOARD]**
```
cd /root/pbl5 && python3 pbl5_recorder.py --src mic --seconds 10 --duration 25
```
Trong lúc ghi, nói cách micro khoảng 20 cm. COM36 in mỗi giây:
```
[REC MIC] t=3s mau/s=15625 block/s=244 ctr=0x0130.... | gap=0 drop=0 clip=0 seq_err=0 crc_bad=0 I2S=1 fifo_max=... -> OK
[REC MIC]   OUT_DATA: ........ ........ ........ ...
```

| Trường | Đúng là |
|---|---|
| `mau/s` | khoảng 15625 |
| `block/s` | khoảng 244 |
| `gap`, `seq_err`, `crc_bad` | 0 |
| `I2S` | 1 (FPGA đang cấp xung cho micro) |
| `clip` | nhỏ; tăng nhanh nghĩa là `--shift` quá cao |

Tùy chọn của `pbl5_recorder.py`:

| Tùy chọn | Mặc định | Ý nghĩa |
|---|---|---|
| `--src mic/ramp/sine` | `mic` | Nguồn tín hiệu |
| `--shift 0..8` | `0` | Khuếch đại ×2^SHIFT. Tiếng nhỏ thì thử 2–4 |
| `--seconds N` | `60` | Độ dài mỗi file |
| `--duration N` | `0` | Tự dừng sau N giây (0 = chạy đến khi Ctrl+C) |
| `--dir PATH` | `/var/lib/pbl5` | Nơi ghi `spool/` (file đang ghi) và `ready/` (file xong) |
| `--max-spool-mb N` | `2000` | Quá dung lượng thì xóa file cũ nhất |

Dừng giữa chừng: **Ctrl+C**. Script gửi STOP, lấy nốt block và đóng file.

### 9.3 Nghe trực tiếp trên laptop (không cần ghi file)

1. **[PC]** Lần đầu cài thư viện âm thanh: `pip install sounddevice numpy`.
2. **[PC]** Chạy **trước**:
   ```powershell
   python D:\PBL5\CKi\linux\live_player.py --save D:\PBL5\CKi\captures\live.wav
   ```
   Nếu Windows Firewall hỏi, cho phép **Private network**.
3. **[BOARD]** Chạy sau:
   ```
   cd /root/pbl5 && python3 pbl5_live.py --src mic --to 192.168.137.1
   ```
   Laptop phát tiếng ra loa và in mức tín hiệu mỗi 0,5 s. Ctrl+C trên board để dừng.

### 9.4 Ghi tự động khi boot (dịch vụ)

1. Muốn đổi mức khuếch đại thì sửa trước khi cài, ví dụ thành 2:
   ```
   sed -i 's/--shift 0/--shift 2/' /root/pbl5/pbl5-recorder.service
   ```
2. **[BOARD]** Cài và chạy:
   ```
   cd /root/pbl5 && sh install.sh --now
   ```
3. Theo dõi log (Ctrl+C để thoát xem log, dịch vụ vẫn chạy):
   ```
   journalctl -u pbl5-recorder -f
   ```
   Mỗi 60 s có dòng `Xong file rec_..._xxxxxxxx.chau (2130... B, 60.0 s)`.

| Việc | Lệnh |
|---|---|
| Dừng ghi | `systemctl stop pbl5-recorder` |
| Chạy lại | `systemctl start pbl5-recorder` |
| Tắt tự chạy khi boot | `systemctl disable pbl5-recorder` |
| Xem file đã xong | `ls -l /var/lib/pbl5/ready/` |
| Dung lượng còn trống | `df -h /` |

Mỗi phút khoảng **2,08 MB**; phân vùng root còn khoảng 13 GB (khoảng 100 giờ).

---

## 10. Lấy dữ liệu về laptop, giải mã, nghe

### 10.1 Chép file về

**[PC]**
```powershell
mkdir D:\PBL5\CKi\captures\mic -Force; scp board:/var/lib/pbl5/ready/*.chau D:\PBL5\CKi\captures\mic\
```
Thử RAMP/SINE thì đổi đường dẫn thành `board:/root/test_ramp/ready/*.chau` hoặc `board:/root/test_sine/ready/*.chau`.

### 10.2 Giải mã ra WAV

**[PC]**
```powershell
cd D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1; Get-ChildItem D:\PBL5\CKi\captures\mic\*.chau | % { python tools\decode_chau.py $_.FullName --key D:\PBL5\CKi\linux\dev_key_00_1f.hex }
```
Mỗi file tạo một `.wav` cùng tên. Mở nghe:
```powershell
Start-Process (Get-ChildItem D:\PBL5\CKi\captures\mic\*.wav | Select-Object -First 1).FullName
```

### 10.3 Ghi 5 lần × 10 s và so sánh bản mã / bản rõ (một lệnh)

**[PC]** (lần đầu nên chép lại script mới lên board: `ssh board "rm -rf /root/pbl5"; scp -r D:\PBL5\CKi\linux board:/root/pbl5`)
```powershell
powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\ghi_5_lan.ps1
```
Tự làm: ghi 5 lần × 10 s trên board → kéo `.chau` về `D:\PBL5\CKi\captures\run_<giờ>\` → giải mã → tạo `*_plain.wav`, `*_cipher.wav` (bản mã, giảm 20 dB), `*_compare.png` (dạng sóng, phổ, spectrogram, histogram) và mở `bao_cao.html`. Tùy chọn: `-Shift 2`, `-Src sine`, `-Count 3`, `-Seconds 20`. So sánh file có sẵn: `python D:\PBL5\CKi\linux\compare_chau.py <thư mục> --open`.

### 10.4 Kiểm và chẩn đoán

| Muốn biết | Lệnh **[PC]** |
|---|---|
| File RAMP có đúng từng mẫu không | `python D:\PBL5\CKi\linux\check_ramp.py <file.chau>` → phải báo `KHOP` |
| Micro có tín hiệu không | `python D:\PBL5\CKi\linux\analyze_chau.py <file.chau>` |

`analyze_chau.py` in đỉnh, RMS, % mẫu bằng 0 và kết luận. **100 % mẫu bằng 0** nghĩa là chân SD của micro không bao giờ lên mức cao; xem mục 12.

Lưu ý: đang dùng **khóa thử** `00 01 … 1F` (key_id 0). Ai có file cũng giải mã được; chưa phải bản ghi bí mật.

---

## 11. Bước cuối: ghi 5 ngày → Google Drive mỗi phút → laptop

### 11.0 Đọc trước: luồng dữ liệu, độ trễ, dung lượng

```
 board: ghi file 60 s ──(≤ 20 s)──► Google Drive ──(mỗi 60 s)──► laptop: giải mã → WAV
   │                     pbl5-upload              keo_drive.ps1
   └── LIVE song song qua LAN (trễ < 1 s) ─────────────────────► laptop: live_player.py → loa
```

| Cách xem dữ liệu | Độ trễ | Cần gì |
|---|---|---|
| **Nghe trực tiếp (realtime)** | dưới 1 giây | Laptop cùng mạng với board, chạy `live_player.py` |
| **Qua Google Drive (gần realtime)** | khoảng 1–3 phút (file 60 s + upload + kéo về) | Board có Internet; laptop ở đâu cũng được |

Hai đường chạy **song song**: nghe trực tiếp không làm ảnh hưởng việc ghi file và đẩy Drive; tắt laptop thì board vẫn ghi và đẩy bình thường.

**Dung lượng – phải chọn trước khi chạy 5 ngày:**

| | Giá trị |
|---|---|
| Mỗi phút | khoảng 2,08 MB (1 file) |
| Mỗi ngày | khoảng 3 GB |
| **5 ngày** | **khoảng 15 GB** |
| Google Drive miễn phí | 15 GB, **dùng chung** với Gmail và Google Photos |

→ Drive miễn phí **không đủ** cho trọn 5 ngày. Chọn một:
1. Mua **Google One 100 GB** (đủ thoải mái) – khuyên dùng nếu cần đúng 5 ngày.
2. Dùng **một tài khoản Google mới, chỉ cho đồ án**, và ghi **4 ngày** (`--max-days 4`, khoảng 12 GB).
3. Ghi 5 ngày nhưng sau mỗi ngày tải về laptop rồi xóa trên Drive bằng tay.

Kiểm dung lượng còn trống: **[PC]** `rclone about gdrive:` (sau bước 11.1). Drive đầy thì board giữ file lại trên thẻ (tối đa 8 GB ≈ 64 giờ), không mất ngay.

**Mạng cho 5 ngày:** nên **cắm board vào router**. Nếu dùng ICS qua laptop thì laptop phải bật suốt 5 ngày: *Settings → System → Power → Screen and sleep* đặt **Never** cho cả lúc cắm sạc.

Thẻ SD 16 GB **đủ**: phân vùng root còn khoảng 13 GB, file được đẩy lên Drive rồi xóa ngay, chỉ đầy lên khi mất mạng lâu.

### 11.1 Chuẩn bị Google Drive trên laptop (một lần, không cần board)

Đã làm thật ngày 30/11/2026. Kết quả cuối: thư mục `D:\PBL5\CKi\drive\` có đủ 3 file `rclone` (Linux riscv64, khoảng 68 MB), `rclone.conf` (token Drive), `cacert.pem`.

#### 11.1.1 Cài Go và rclone cho Windows

1. **Go**: https://go.dev/dl/ → bản *Windows amd64 `.msi`* mới nhất → Next đến hết.
2. **rclone**: https://rclone.org/downloads/ → *Windows, Intel/AMD 64 Bit* → giải nén, chép `rclone.exe` vào `C:\rclone\`. Thêm vào PATH: **Win + R** → `sysdm.cpl` → *Advanced → Environment Variables* → *User variables → Path → Edit → New* → `C:\rclone` → OK.
3. Đóng và mở lại PowerShell, kiểm: `go version; rclone version`.

#### 11.1.2 Bật xác minh 2 bước cho tài khoản Google

Từ 07/11/2026, Google Cloud **bắt buộc** xác minh 2 bước (MFA) mới cho vào Console; tiện thể bảo vệ luôn tài khoản chứa file ghi âm.

1. https://myaccount.google.com/signinoptions/two-step-verification → **Bật** → chọn lời nhắc trên điện thoại / SMS / ứng dụng xác thực.
2. Tải hoặc chép **mã dự phòng** (*Backup codes*) cất chỗ an toàn.
3. Mở https://console.cloud.google.com. Nếu vẫn báo *"Accès à Google Cloud bloqué"* thì chờ 5–10 phút rồi F5.

#### 11.1.3 Tạo client_id riêng trên Google Cloud

Client_id dùng chung của rclone **đang bị ngừng trong 2026** – không nên dựa vào khi chạy 5 ngày.

1. Chọn project (góc trên trái) → **New project** → tên `PBL5` → Create → chọn project **PBL5**.
2. Ô tìm kiếm: `Google Drive API` → **Enable**.
3. Menu **APIs & Services → OAuth consent screen** (giao diện mới: *Google Auth Platform*) → **Get started**: App name `PBL5 rclone`, support email của bạn → Audience **External** → contact email → đồng ý → Create.
4. **Audience → Test users → + Add users** → nhập **đúng email Gmail sẽ dùng để đăng nhập rclone** → Save. Dòng *OAuth user cap* phải hiện **"1 user (1 test, 0 other)"**.
   - Để ở **Testing** (không bấm *Publish app*): Publish bắt buộc điền trang chủ + chính sách riêng tư, không cần cho đồ án.
   - Hệ quả của Testing: **token chỉ sống 7 ngày** → làm mới bằng `lam_moi_token.ps1` (11.1.6) trước mỗi đợt ghi dài và trước buổi bảo vệ.
5. **Clients → + Create client** → Application type **Desktop app** → Name `rclone board` → Create → chép **Client ID** (`....apps.googleusercontent.com`) và **Client secret** (`GOCSPX-...`). **Giữ bí mật**, không dán vào chat / repo.

#### 11.1.4 Tạo remote `gdrive` trong rclone

Mọi lệnh ở đây chạy trong **PowerShell "Run as administrator"**.

**Vì sao phải dừng WinNAT:** rclone nhận kết quả đăng nhập qua cổng `127.0.0.1:53682`. Trên máy này dịch vụ WinNAT (Hyper-V/WSL/Docker/VMware) giữ dải cổng `53619–53718` → lỗi `bind: An attempt was made to access a socket in a way forbidden`. Kiểm: `netsh interface ipv4 show excludedportrange protocol=tcp`. Phải **dừng WinNAT, đăng nhập xong rồi mới bật lại** (không chạy `net stop` và `net start` liền một dòng).

1. Dừng WinNAT:
   ```powershell
   net stop winnat
   ```
2. Tạo remote:
   ```powershell
   rclone config
   ```

   | Câu hỏi | Gõ |
   |---|---|
   | `n/s/q>` | `n` |
   | `name>` | `gdrive` |
   | `Storage>` | `drive` |
   | `client_id>` | Client ID ở 11.1.3 |
   | `client_secret>` | Client secret ở 11.1.3 (**không** gõ ký tự thừa như `/`) |
   | `scope>` | `drive.file` (rclone chỉ thấy file nó tạo) |
   | `service_account_file>` | Enter |
   | `Edit advanced config?` | `n` |
   | `Use web browser to automatically authenticate?` | `y` → trình duyệt mở → chọn **đúng tài khoản đã thêm làm Test user** → *"Google chưa xác minh ứng dụng này"* → **Tiếp tục** (hoặc *Nâng cao → Đi tới PBL5 rclone*) → tick quyền truy cập tệp Drive → **Tiếp tục** → trang báo *Success* |
   | `Configure this as a Shared Drive?` | `n` |
   | `Keep this "gdrive" remote?` | `y` → `q` |

   Đã có remote `gdrive` từ trước (ví dụ tạo bằng client_id dùng chung) thì thay vì tạo mới:
   ```powershell
   rclone config update gdrive client_id "CLIENT_ID" client_secret "CLIENT_SECRET"
   ```
   ```powershell
   rclone config reconnect gdrive:
   ```
   Trả lời `y` (replace token), `y` (web browser), `n` (Shared Drive).
3. Bật lại WinNAT:
   ```powershell
   net start winnat
   ```
4. Kiểm tra – **không** còn dòng NOTICE *"shared Google Drive client_id"* là đã dùng client riêng:
   ```powershell
   rclone mkdir gdrive:PBL5/recordings; rclone lsd gdrive:; rclone about gdrive:
   ```
   Thấy thư mục `PBL5` và dung lượng *Total / Used / Free*. Với quyền `drive.file`, client mới **không thấy** thư mục do client cũ tạo → trên drive.google.com có thể có 2 thư mục `PBL5`; xóa tay thư mục cũ.
5. Thử upload:
   ```powershell
   rclone copy D:\PBL5\CKi\captures\mic gdrive:PBL5/test --include "*.chau" -P; rclone ls gdrive:PBL5/test
   ```
   Xong thì dọn: `rclone purge gdrive:PBL5/test`.

#### 11.1.5 Build rclone cho board và gom file

1. rclone **không** phát hành bản `linux-riscv64` (đã kiểm danh sách v1.74.0) → build từ mã nguồn (vài phút):
   ```powershell
   powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\build_rclone_riscv64.ps1
   ```
   Kiểm đúng là file cho RISC-V (phải in `ELF 64-bit machine=0xf3`):
   ```powershell
   python -c "import struct;d=open(r'D:\PBL5\CKi\drive\rclone','rb').read(20);print(d[:4]==b'\x7fELF','64-bit' if d[4]==2 else '32-bit',hex(struct.unpack('<H',d[18:20])[0]))"
   ```
2. Gom cấu hình và chứng chỉ:
   ```powershell
   Copy-Item (rclone config file | Select-Object -Last 1) D:\PBL5\CKi\drive\rclone.conf -Force
   ```
   ```powershell
   Copy-Item (python -c "import certifi;print(certifi.where())") D:\PBL5\CKi\drive\cacert.pem -Force
   ```
3. Kiểm `Get-ChildItem D:\PBL5\CKi\drive` → đủ `rclone` (khoảng 68 MB), `rclone.conf`, `cacert.pem`.

`rclone.conf` chứa **token truy cập Drive – giữ như mật khẩu**. Lỡ để lộ (dán vào chat…): https://myaccount.google.com/permissions → *PBL5 rclone* → **Remove access**, rồi chạy 11.1.6.

#### 11.1.6 Làm mới token (mỗi 7 ngày, trước mỗi lần dùng quan trọng)

**PowerShell "Run as administrator"**:
```powershell
powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\lam_moi_token.ps1
```
Script tự: dừng WinNAT → `rclone config reconnect gdrive:` (trả lời `y`, `y`, chọn tài khoản → Tiếp tục, `n`) → bật lại WinNAT → chép `rclone.conf` vào `D:\PBL5\CKi\drive\` → nếu board đang nối thì đẩy lên `/etc/pbl5/rclone.conf` và khởi động lại `pbl5-upload`; in giờ hết hạn token. Chưa cắm board: thêm `-NoBoard`.

| Khi nào chạy | Lý do |
|---|---|
| Ngay trước đợt ghi 5 ngày | Token còn 7 ngày > 5 ngày ghi |
| 1 ngày trước buổi bảo vệ | Demo không bị hết hạn giữa chừng |
| Log `pbl5-upload` báo `invalid_grant` / `token expired` | Token đã hết – board vẫn giữ file trên thẻ, chạy script là đẩy tiếp |

### 11.2 Chọn mạng và sửa cấu hình (trên laptop)

1. Cắm board vào router (khuyên dùng) hoặc vào laptop (ICS, mục 7.1). Tìm IP board theo **mục 7.4**, sửa `HostName` trong `.ssh\config`.
2. Mở `D:\PBL5\CKi\linux\pbl5.conf` bằng Notepad, sửa dòng `PBL5_ARGS`:

   | Muốn | Sửa |
   |---|---|
   | Số ngày ghi | `--max-days 5` (hoặc 4 nếu dùng Drive miễn phí) |
   | Tiếng to hơn | `--shift 2` (thử trước ở mục 9.2) |
   | Nghe trực tiếp, cắm qua laptop | `--live-to 192.168.137.1:5005` (mặc định) |
   | Nghe trực tiếp, cắm router | `--live-to <IP laptop từ ipconfig>:5005` |
   | Không cần nghe trực tiếp | xóa cả cụm `--live-to ...` |

   Dòng `UPLOAD_INTERVAL=20`: cứ 20 s kiểm một lần, nên **mỗi file 1 phút lên Drive trong vòng khoảng 20 s sau khi ghi xong**.

### 11.3 Cài lên board

1. **[PC]** Chép script và gói Drive:
   ```powershell
   ssh board "rm -rf /root/pbl5"; scp -r D:\PBL5\CKi\linux board:/root/pbl5
   ```
   ```powershell
   ssh board "rm -rf /root/pbl5_drive"; scp -r D:\PBL5\CKi\drive board:/root/pbl5_drive
   ```
2. **[BOARD]** Kiểm board có Internet và đúng giờ (bắt buộc cho HTTPS tới Google):
   ```
   ping -c 2 google.com && timedatectl | grep synchronized
   ```
   Phải thấy trả lời ping và `System clock synchronized: yes`.
3. **[BOARD]** Cài dịch vụ ghi (chưa chạy) và chép cấu hình vừa sửa:
   ```
   systemctl stop pbl5-recorder 2>/dev/null; cd /root/pbl5 && sh install.sh && cp /root/pbl5/pbl5.conf /etc/pbl5/pbl5.conf
   ```
4. **[BOARD]** Cài dịch vụ đẩy Drive (tự thử kết nối Drive trước):
   ```
   sh /root/pbl5/install_upload.sh
   ```
   Phải in danh sách thư mục Drive (có `PBL5`) rồi `active (running)`.

### 11.4 Bắt đầu đợt ghi 5 ngày

**[BOARD]**
```
rm -f /var/lib/pbl5/campaign.json; systemctl restart pbl5-recorder
```
```
journalctl -u pbl5-recorder -n 20 --no-pager
```
Phải thấy:
```
Bat dau dot ghi moi: 5 ngay, tu 2026-..-.. ..:..:.. UTC
Dot ghi: bat dau ... UTC, ket thuc ... UTC, con 120.0 gio
Dang ghi: nguon MIC SHIFT 0, file 60 s -> /var/lib/pbl5/ready
```
COM36 chuyển sang in `[REC MIC] t=..s mau/s=15625 ... I2S=1 ... -> OK` mỗi giây; LED1 nháy nhanh.

Sau khoảng 1–2 phút:
```
journalctl -u pbl5-upload -n 10 --no-pager
```
Phải có `Dang day 1 file -> gdrive:PBL5/recordings/2026-..-..` và `Xong. Con lai tren board: 0 file`. Trên drive.google.com, thư mục `PBL5/recordings/<ngày>` có thêm 1 file mỗi phút.

Thời điểm bắt đầu được lưu ở `/var/lib/pbl5/campaign.json`: **mất điện / reboot thì board tự ghi tiếp phần còn lại của 5 ngày**, không đếm lại từ đầu.

### 11.5 Nghe trực tiếp trên laptop (realtime)

1. **[PC]** Lần đầu: `pip install sounddevice numpy`.
2. **[PC]** Chạy và để mở:
   ```powershell
   python D:\PBL5\CKi\linux\live_player.py
   ```
   Windows Firewall hỏi → tick **Private networks** → Allow.
3. Trong vòng 5 s board tự kết nối, laptop in `Board ... da ket noi` và phát ra loa; mỗi 0,5 s in mức tín hiệu.
4. Đóng bằng Ctrl+C lúc nào cũng được; mở lại thì board tự nối lại. Board ghi log `LIVE: da ket noi` / `LIVE: mat ket noi ...; van ghi file binh thuong`.

Muốn lưu luôn bản nghe trực tiếp: thêm `--save D:\PBL5\CKi\captures\live.wav`.

#### 11.5.1 Cắm qua laptop (ICS) hay cắm qua router – sửa IP nghe trực tiếp

Board **tự kết nối tới laptop** theo địa chỉ ghi trong `--live-to` (file `/etc/pbl5/pbl5.conf`). Địa chỉ đó **khác nhau** tùy cách cắm – sai địa chỉ thì board vẫn ghi + đẩy Drive bình thường nhưng **laptop không nghe được gì**.

| | Cắm qua laptop (ICS) | Cắm qua router |
|---|---|---|
| IP board | `192.168.137.x` | dải router, ví dụ `192.168.2.254` (hiện ngay trên màn hình đăng nhập COM35) |
| IP laptop dùng cho `--live-to` | **`192.168.137.1`** (cố định) | IP laptop trong mạng router: **[PC]** `ipconfig` → dòng *IPv4 Address* của card Wi-Fi/Ethernet đang nối router, ví dụ `192.168.2.134` |
| Tường lửa Windows | mạng ICS thường là *Private* | mạng mới hay bị xếp *Public* → chặn board kết nối vào laptop |

**Khi đổi sang cắm router (làm theo thứ tự):**

1. **[PC]** Lấy IP laptop: `ipconfig` → ghi lại IPv4 của card đang nối router (ví dụ `192.168.2.134`).
2. **[PC]** Đặt mạng đó là *Private*: *Settings → Network & internet → Wi-Fi* (hoặc *Ethernet*) → bấm tên mạng → *Network profile type* → **Private**.
   Hoặc mở cổng 5005 cho mọi loại mạng – PowerShell **Run as administrator**:
   ```powershell
   New-NetFirewallRule -DisplayName "PBL5 live 5005" -Direction Inbound -Protocol TCP -LocalPort 5005 -Action Allow -Profile Any
   ```
3. **[PC]** Chạy trình nghe và để mở: `python D:\PBL5\CKi\linux\live_player.py`.
4. **[BOARD]** Thử board tới được laptop chưa (đổi IP cho đúng):
   ```
   python3 -c "import socket;socket.create_connection(('192.168.2.134',5005),3);print('KET NOI DUOC')"
   ```
   `KET NOI DUOC` → sang bước 5. Báo `timed out` / `refused` → xem lại bước 1–3 (sai IP, tường lửa, `live_player.py` chưa chạy).
5. **[BOARD]** Sửa `--live-to` cho dịch vụ ghi rồi khởi động lại nó:
   ```
   sed -i 's/--live-to [0-9.]*:5005/--live-to 192.168.2.134:5005/' /etc/pbl5/pbl5.conf; systemctl restart pbl5-recorder
   ```
   ```
   journalctl -u pbl5-recorder -n 15 --no-pager | grep -E "LIVE|Dang ghi|Dot ghi"
   ```
   Phải thấy `LIVE: da ket noi laptop 192.168.2.134:5005`; laptop in `Board ... da ket noi` và phát tiếng. Đợt ghi 5 ngày **không** bị đếm lại (chỉ lấy khối ctr mới).
6. Quay lại cắm qua laptop (ICS): làm lại bước 5 với `192.168.137.1`.

IP laptop trong mạng router có thể đổi sau vài ngày (DHCP của router). Muốn khỏi sửa lại: trong trang quản trị router đặt **DHCP Reservation** cho laptop (giữ cố định IP).

**Chỉ muốn nghe thử, không cần ghi file/Drive:** dừng dịch vụ rồi chạy trực tiếp (FreeRTOS chỉ nhận lệnh từ **một** chương trình – đang có dịch vụ ghi thì `pbl5_live.py` báo `FreeRTOS dang ghi am`):
```
systemctl stop pbl5-recorder; cd /root/pbl5 && python3 pbl5_live.py --to 192.168.2.134
```
Xong thì Ctrl+C và bật lại ghi: `systemctl start pbl5-recorder`.

### 11.6 Lấy dữ liệu từ Drive về laptop

**[PC]** Chạy và để mở (mỗi 60 s kéo file mới, tự giải mã ra WAV):
```powershell
powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\keo_drive.ps1
```
File về `D:\PBL5\CKi\captures\drive\<ngày>\rec_....chau` và `....wav` cạnh nó. Lệnh chỉ **chép** về, không xóa gì trên Drive.

| Muốn | Lệnh **[PC]** |
|---|---|
| Kéo 1 lần rồi thôi | `... keo_drive.ps1 -Once` |
| Kéo + báo cáo phổ bản mã / bản rõ ngày mới nhất | `... keo_drive.ps1 -Once -Report` |
| Chỉ lấy file mã hóa, không giải mã | `... keo_drive.ps1 -NoDecode` |
| So sánh một ngày bất kỳ | `python D:\PBL5\CKi\linux\compare_chau.py D:\PBL5\CKi\captures\drive\<ngày> --open` |

### 11.7 Theo dõi trong 5 ngày

| Xem | Lệnh **[BOARD]** |
|---|---|
| Còn bao lâu | `journalctl -u pbl5-recorder --no-pager \| grep "Dot ghi"` |
| Ghi có đều không | `journalctl -u pbl5-recorder -n 5 --no-pager` (khoảng 156 000 mẫu/10 s, `lapped=0 crc_bad=0`) |
| Upload có chạy không | `journalctl -u pbl5-upload -n 5 --no-pager` |
| File đang chờ đẩy | `ls /var/lib/pbl5/ready \| wc -l` (bình thường 0–1) |
| Thẻ SD | `df -h /` |
| FreeRTOS / FPGA | `python3 /opt/pbl5/pbl5_status.py` |
| Drive còn trống | **[PC]** `rclone about gdrive:` |

| Sự cố trong lúc chạy | Board tự xử lý |
|---|---|
| Mất mạng / Drive đầy | Giữ file trên thẻ (tối đa 8 GB), có mạng lại thì đẩy tiếp |
| Mất điện, reboot | Tự ghi tiếp, không đếm lại 5 ngày |
| Laptop tắt | Board vẫn ghi + đẩy Drive (nếu cắm router) |
| Dừng hẳn giữa chừng | **[BOARD]** `systemctl stop pbl5-recorder` (upload vẫn đẩy nốt) |

### 11.8 Kết thúc

- Đủ 5 ngày: `pbl5-recorder` tự dừng, log `Dot ghi da du thoi han -> KHONG ghi`; reboot cũng không ghi lại. `pbl5-upload` vẫn chạy cho đến khi đẩy hết – kiểm `ls /var/lib/pbl5/ready` rỗng.
- **[PC]** Kéo lần cuối + báo cáo: `powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\keo_drive.ps1 -Once -Report`.
- Đợt ghi mới: **[BOARD]** `rm -f /var/lib/pbl5/campaign.json; systemctl restart pbl5-recorder`.

Lỗi upload hay gặp:

| Log `pbl5-upload` | Cách xử lý |
|---|---|
| `x509: certificate signed by unknown authority` | Thiếu `cacert.pem` → làm lại 11.1.5 bước 2 + 11.3 |
| `certificate has expired or is not yet valid` | Giờ sai → `timedatectl`, chờ đồng bộ |
| `invalid_grant` / `token expired` | Token Testing hết hạn 7 ngày → **[PC, admin]** `lam_moi_token.ps1` (11.1.6) |
| `storageQuotaExceeded` | Drive đầy → xem 11.0 |
| `dial tcp ... no such host` | Mất mạng / DNS → `ping google.com` |
| `access_denied` (403) khi đăng nhập | Email chưa có trong *Test users* (11.1.3 bước 4) hoặc chọn nhầm tài khoản |
| `bind ... 53682 ... forbidden` khi đăng nhập | WinNAT giữ cổng → `net stop winnat`, đăng nhập, `net start winnat` (11.1.4) |

---

## 12. Xử lý sự cố

### Board / boot

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| COM36 báo `VERSION = 0x00000000 ... FAIL`, LED1 nháy rất nhanh | Board còn bitstream khác | Làm mục 3 |
| HSS báo lỗi payload (magic / CRC / version) | `hss-payload-generator` lệch đợt với HSS | Tạo lại payload bằng generator cùng đợt 2026.04 |
| `grep -c processor /proc/cpuinfo` ra 4, hệ treo | Chưa vá `boot.scr` | Mục 4.2 |
| COM36 im lặng | Mở nhầm cổng COM | Thử cổng COM còn lại; xem LED1 |
| Gõ lệnh ở COM34 ra `Unknown command` | Đang gõ vào HSS (`>>`) | Gõ ở COM35 hoặc qua `ssh board` |

### Thẻ SD / payload

| Hiện tượng | Cách xử lý |
|---|---|
| `write_payload_sd.py` báo "4 byte đầu khác" | Sai số ổ, hoặc thẻ chưa có ảnh Yocto → mục 4 |
| `PermissionError` khi ghi | Mở PowerShell bằng **Run as administrator** |
| Windows hỏi "Format disk?" | Luôn bấm **Cancel** |

### Mạng / SSH

| Hiện tượng | Cách xử lý |
|---|---|
| `Device "eth0" does not exist` | Card tên `end0` |
| `udhcpc` không nhận IP | Bật lại ICS (mục 7.1), chọn đúng **Ethernet**; hoặc IP tĩnh: `ip addr add 192.168.137.50/24 dev end0; ip route add default via 192.168.137.1; echo "nameserver 192.168.137.1" > /etc/resolv.conf` |
| `ping google.com` lỗi nhưng `ping 8.8.8.8` được | `echo "nameserver 8.8.8.8" >> /etc/resolv.conf` |
| `Corrupted MAC on input` | Dùng `-c aes256-gcm@openssh.com` hoặc thêm `Ciphers` vào `.ssh\config` (mục 1) |
| `no matching MAC found` | Đừng ép `-o MACs=hmac-sha2-256`; dùng AES-GCM |
| `ssh: connect to host board ... timed out` | IP đổi → sửa `HostName`; hoặc đang gõ `scp` trong board thay vì trên laptop |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | Ghi lại ảnh SD tạo khóa mới: `ssh-keygen -R 192.168.137.xx` |

### Thu âm

| Hiện tượng | Cách xử lý |
|---|---|
| `FreeRTOS khong tra loi lenh` | Board chưa chạy payload bước 4; COM36 phải có dòng `San sang. Cho lenh START` |
| `FreeRTOS tu choi START, rc=-21` | Ctr cũ; chạy lại, script tự lấy khối mới |
| `rc=-22` | Đang có chương trình khác ghi; `systemctl stop pbl5-recorder` |
| COM36 `I2S=0` khi đang ghi `--src mic` | Gửi log COM36 + COM35 |
| WAV im lặng, `analyze_chau.py` báo **100 % mẫu = 0** | Phần cứng micro, xem bảng dưới |
| WAV có tiếng nhưng rất nhỏ | `--shift 2`…`4` |
| WAV rè, `clip` tăng nhanh | Giảm `--shift` |
| `lapped` > 0 | Linux đọc không kịp vòng DDR; gửi log |

**Micro ra toàn 0:** đo bằng đồng hồ vạn năng **trên chân module micro**, trong lúc đang ghi:

| Đo giữa | Đúng | Sai thì |
|---|---|---|
| VDD – GND | khoảng 3,3 V | Dây nguồn/GND sai hoặc lỏng |
| L/R – GND | 0 V | Nối L/R xuống GND |
| SCK – GND (DC) | khoảng 1,6 V khi ghi, khoảng 0 V khi dừng | Dây SCK không ở chân 12 |
| WS – GND (DC) | khoảng 1,6 V khi ghi | Dây WS không ở chân 35 |
| SD – GND | dao động | 0 V trong khi trên đều đúng: SD sai chân 38 hoặc module hỏng |

---

## 13. Phụ lục

### 13.1 Bản đồ bộ nhớ dùng chung (vùng 8 MB dành cho FreeRTOS)

| Địa chỉ | Kích thước | Ghi bởi | Nội dung |
|---|---|---|---|
| `0x9180_0000` | 1 MB | — | Ảnh FreeRTOS |
| `0x91F0_0000` | 256 B | FreeRTOS | Bảng trạng thái (`pbl5_status.py` đọc) |
| `0x91F0_0800` | 128 B | Linux (0x00–0x3F) / FreeRTOS (0x40–0x7F) | Lệnh START/STOP và phản hồi |
| `0x91F0_1000` | 655 424 B | FreeRTOS | Bộ đệm vòng block `.chau` (4096 × 160 B) |
| `0x4000_0500` | 256 B | FreeRTOS | Thanh ghi khối mã hóa FPGA. **Không** đọc `0x4000_0540` từ Linux (mỗi lần đọc rút mất 1 mẫu) |

### 13.2 Thông số luồng

| Thông số | Giá trị |
|---|---|
| Tần số lấy mẫu | 15 625 Hz (SCK 1 MHz) |
| Mẫu | 16 bit, mono |
| Block | 64 mẫu = 142 byte, 244 block/s |
| Băng thông | 34,7 KB/s ≈ 2,08 MB/phút |
| Định dạng file | `.chau` v1.0 (header 32 B + block), xem `PBL5_FPGA_TAI_LIEU_DAY_DU.md` mục 9 |
| Tên file | `rec_YYYYMMDD_HHMMSS_<ctr đầu, hex>.chau`, giờ UTC |

### 13.3 Thứ tự làm nhanh khi đã dựng xong một lần

1. Sửa code FreeRTOS → **mục 5** (build, payload, ghi thẻ).
2. Cắm thẻ, bật board → **mục 6** (COM36 phải `San sang`).
3. `ip -4 addr show end0` → sửa `HostName` nếu IP đổi.
4. Sửa script Linux → `ssh board "rm -rf /root/pbl5"; scp -r D:\PBL5\CKi\linux board:/root/pbl5` (cài lại dịch vụ: `sh install.sh --now`).
5. Ghi → lấy file → giải mã → nghe (**mục 9, 10**).

### 13.4 Việc còn lại của dự án

| Việc | Ghi chú |
|---|---|
| Sửa phần cứng micro cho ra tiếng | Mục 12 |
| Chạy thật đợt 5 ngày + upload Google Drive | Mục 11 (đã viết, chưa chạy trên board) |
| Khóa thật `K_master` + `ctr` lưu trong sNVM | Mục 14 (firmware đã viết, chưa chạy trên board) |
| Ngắt PLIC thay cho polling 10 ms | Tối ưu |
| Đổi tên `dht11_amp.elf` thành tên audio | Đóng gói |

---

## 14. Thay khóa mã hóa thật (`K_master` trong sNVM)

Từ trước tới đây mọi bản ghi dùng **khóa thử** `00 01 … 1F` (`key_id 0`) – ai có file `.chau` cũng giải được. Mục này chuyển sang **khóa thật 256 bit** (`key_id 1`) mà phía FPGA đã nạp vào **sNVM** của chip (yêu cầu chi tiết: `D:\PBL5\CKi\key_svm\YEU_CAU_FIRMWARE_SNVM.md`).

### 14.0 Thay đổi gì, giữ bí mật gì

| | Trước (khóa thử) | Sau (khóa thật) |
|---|---|---|
| Khóa | `00..1F` nằm trong firmware | `K_master` nằm ở **sNVM trang 200**, nạp cùng job FPGA; FreeRTOS đọc, nạp vào FPGA rồi **xóa khỏi RAM** |
| `ctr` (chống dùng lại keystream) | Linux giữ trong `/var/lib/pbl5/ctr_reserved` (mất khi ghi lại thẻ SD) | FreeRTOS giữ ở **sNVM trang 201** – không nằm trên thẻ, nạp lại job cũng không mất |
| Giải mã trên laptop | khóa thử mặc định | **bắt buộc** `key.hex` |

Thư mục `D:\PBL5\CKi\key_svm\` chứa **khóa thật (`key.hex`) và job có khóa (`MPFS_DISCOVERY.job`)**: chỉ 2 thành viên được giữ. Không đưa lên repo, Drive, chat; **không chép `key.hex` lên board** (board không cần – khóa đã nằm trong sNVM; chỉ laptop cần để giải mã).

Đối chiếu khi chạy:

| | Giá trị phía FPGA báo |
|---|---|
| `key_id` | **1** |
| CRC32 trang khóa (COM36 in ra) | **`7177e85b`** |
| Dấu vân tay `sha256(K_master)[0:8]` (của `key.hex`) | **`9555c434a2558d6a`** |

Firmware mới chọn khối `ctr` đặt trước mỗi lần boot là **2²⁴** (~19 giờ âm thanh), không phải 2²⁰ như bản yêu cầu, để trong đợt ghi 5 ngày chỉ phải ghi sNVM khoảng 6 lần lúc Linux đang chạy (Linux cũng dùng bộ điều khiển hệ thống). Mỗi khóa dùng được 256 lần boot; hết thì đổi khóa (`key_id 2`). Muốn đổi: `SNVM_CTR_BLOCK` trong `src/application/inc/audio_snvm.h`.

### 14.1 Build firmware mới và ghi thẻ SD (laptop)

Firmware đã có sẵn trong project: module `audio_snvm.c`, sửa lỗi HAL `MSS_SYS_secure_nvm_write` (`||` → `&&`), và **bật biên dịch thư mục `mss_sys_services`** (trước bị loại trong `.cproject`).

1. **Đóng SoftConsole** nếu đang mở (vì `.cproject` đã sửa), mở lại workspace `D:\PBL5\CKi\RTOS`.
2. Chuột phải project → **Refresh** (F5) → **Clean Project** → **Build** cấu hình **Master-Default**. Không được có lỗi `undefined reference to MSS_SYS_...`.
3. Tạo payload + ghi thẻ như **mục 5.2 – 5.3**:
   ```powershell
   Copy-Item D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos\Master-Default\mpfs-rpmsg-master.elf D:\PBL5\CKi\amp_pack\dht11_amp.elf
   ```
   ```powershell
   cd D:\PBL5\CKi\amp_pack; & D:\PBL5\hss-payload-generator\binaries\hss-payload-generator.exe -c amp_config.yaml payload.bin
   ```
   PowerShell **Run as administrator**: `cd D:\PBL5\CKi\amp_pack; python write_payload_sd.py --disk 2 --write` (số ổ xem bằng `python write_payload_sd.py`).

### 14.2 Nạp job có khóa vào board (laptop, FlashPro Express)

Làm như **mục 3**, chỉ khác file job: **`D:\PBL5\CKi\key_svm\MPFS_DISCOVERY.job`**. Thẻ SD giữ nguyên. Mạch FPGA và HSS **không đổi** so với job cũ (chỉ khác sNVM), nên các bước khác không bị ảnh hưởng.

### 14.3 Boot và đọc COM36

Cắm thẻ, tắt hẳn nguồn rồi bật. COM36 phải có thêm 2 dòng `[KEY]` sau phần tự kiểm:
```
[KEY] sNVM trang 200: key_id=1, CRC32=7177e85b (doi chieu 7177e85b) -> KHOP
[KEY] sNVM trang 201: CHUA KHOI TAO (lan dau voi khoa nay), next_ctr=0x00000000 -> dat truoc 0x00000000..0x00ffffff (ghi+doc lai ... us)
```

| COM36 báo | Nghĩa | Làm |
|---|---|---|
| `KHOP` + `dat truoc ...` | Khóa và trang ctr OK | Sang 14.4 |
| `KHONG doc duoc khoa (rc=-31)` | Trang 200 không có khóa | Board đang chạy job khóa thử → làm lại 14.2 với job trong `key_svm` |
| `rc=-30` | Dịch vụ đọc sNVM lỗi | Firmware build thiếu `mss_sys_services` → làm lại 14.1 (Clean + Build) |
| `rc=-32` / `-33` | Trang khóa sai CRC / sai `key_id` | Báo phía FPGA (job hỏng hoặc khóa khác) |
| Trang 201 `LOI rc=-34` | Trang ctr hỏng | **Không** tự sửa; báo phía FPGA. Ghi với khóa thật bị từ chối (an toàn) |
| Trang 201 `LOI rc=-35/-36` | Ghi sNVM lỗi | Gửi log COM36; ghi với khóa thật bị từ chối |

Lỗi sNVM **không bao giờ** tự quay về khóa thử: FreeRTOS chỉ từ chối lệnh ghi với `key_id 1`; `key_id 0` (demo) vẫn dùng được.

### 14.4 Bật khóa thật cho dịch vụ ghi (board)

1. **[PC]** Chép script mới lên board (thư mục `linux`, **không** có khóa):
   ```powershell
   scp -r D:\PBL5\CKi\linux board:/root/pbl5
   ```
2. **[BOARD]** Cài lại và đổi sang `key_id 1`:
   ```
   systemctl stop pbl5-recorder; cd /root/pbl5 && sh install.sh
   ```
   ```
   sed -i 's/--key-id 0/--key-id 1/; /--key-id/!s/^PBL5_ARGS=/PBL5_ARGS=--key-id 1 /' /etc/pbl5/pbl5.conf; grep PBL5_ARGS /etc/pbl5/pbl5.conf
   ```
   Dòng in ra phải có `--key-id 1`.
3. **[BOARD]** Chạy lại và kiểm:
   ```
   systemctl restart pbl5-recorder; journalctl -u pbl5-recorder -n 10 --no-pager | grep -E "Khoa|Dang ghi|tu choi"
   ```
   Phải thấy `Khoa THAT trong sNVM (key_id 1)` và `Dang ghi`. COM36: `[REC] BAT DAU ... ctr=0x0000.... key_id=1`.
   `FreeRTOS tu choi START, rc=-24` → xem lại 14.3. `rc=-20` → board còn firmware cũ (làm lại 14.1).

### 14.5 Giải mã trên laptop bằng khóa thật

Mọi công cụ trên laptop phải chỉ thêm `key.hex` (thiếu → nghe/thấy **nhiễu**):

| Việc | Lệnh **[PC]** |
|---|---|
| Nghe trực tiếp | `python D:\PBL5\CKi\linux\live_player.py --key D:\PBL5\CKi\key_svm\key.hex` |
| Kéo Drive + giải mã | `powershell -ExecutionPolicy Bypass -File D:\PBL5\CKi\linux\keo_drive.ps1 -Key D:\PBL5\CKi\key_svm\key.hex` |
| Báo cáo phổ | `python D:\PBL5\CKi\linux\compare_chau.py <thư mục> --key D:\PBL5\CKi\key_svm\key.hex --open` |
| Giải 1 file ra WAV | `cd D:\PBL5\CKi\PBL5_DUT-fpga-rtl-v1; python tools\decode_chau.py <file.chau> --key D:\PBL5\CKi\key_svm\key.hex` |
| Kiểm file RAMP | `python D:\PBL5\CKi\linux\check_ramp.py <file.chau> D:\PBL5\CKi\key_svm\key.hex` |

Kiểm dấu vân tay của `key.hex` trên laptop (phải ra `9555c434a2558d6a`):
```powershell
python -c "import hashlib;print(hashlib.sha256(bytes.fromhex(open(r'D:\PBL5\CKi\key_svm\key.hex').read().split()[0])).hexdigest()[:16])"
```

### 14.6 Kiểm tra theo đúng thứ tự (bắt buộc trước khi chạy đợt dài)

| # | Làm | Phải thấy |
|---|---|---|
| 1 | Boot sau 14.1 + 14.2 | COM36: `key_id=1`, `CRC32=7177e85b ... KHOP`, trang 201 `CHUA KHOI TAO`, đặt trước `0x00000000..0x00ffffff` |
| 2 | **[BOARD]** `systemctl stop pbl5-recorder; cd /root/pbl5 && python3 pbl5_recorder.py --src ramp --seconds 11 --duration 10 --key-id 1 --dir /root/test_k1` → **[PC]** `scp board:/root/test_k1/ready/*.chau D:\PBL5\CKi\captures\k1\` → `check_ramp.py <file> D:\PBL5\CKi\key_svm\key.hex` | `KHOP` (0, 1, 2… liên tục) |
| 3 | Cùng file, **không** đưa `key.hex`: `check_ramp.py <file>` | `SAI` – nhiễu: bằng chứng khóa thật đã vào |
| 4 | `reboot` (không nạp lại gì) | COM36 trang 201: `next_ctr` = giá trị cuối lần trước (tăng thêm `0x01000000` mỗi lần boot), **không** `CHUA KHOI TAO` |
| 5 | **Nạp lại** `key_svm\MPFS_DISCOVERY.job` lần hai (14.2) rồi boot | `next_ctr` **vẫn tăng tiếp, không về 0** – quan trọng nhất (chứng minh Libero không ghi đè trang 201) |
| 6 | (tùy chọn) Tạm đặt `#define SNVM_CTR_BLOCK (1u << 12)` trong `audio_snvm.h`, build + ghi thẻ, ghi 60 s | COM36 in `[KEY] Dat truoc them ctr ...` khoảng 3 lần, `DROP_CNT=0`. **Xong trả về `(1u << 24)`** và build lại |
| 7 | Ghi micro (`systemctl start pbl5-recorder`), nghe bằng `live_player.py --key ...` | Nghe rõ |

Gửi lại phía FPGA: CRC32 ở bước 1, `next_ctr` ở bước 4 và 5, thời gian `ghi+doc lai ... us` và `DROP_CNT` ở bước 6.

### 14.7 Quay lại khóa thử (demo cho thầy, không cần `key.hex`)

- **[BOARD]** `sed -i 's/--key-id 1/--key-id 0/' /etc/pbl5/pbl5.conf; systemctl restart pbl5-recorder` – khóa thật vẫn nằm trong sNVM, chỉ không dùng.
- Hoặc nạp job khóa thử (`D:\PBL5\CKi\MPFS_DISCOVERY.job`): COM36 sẽ báo `KHONG doc duoc khoa (rc=-31)`, chỉ ghi được với `key_id 0`. Trang 201 vẫn được giữ nguyên trong sNVM cho lần dùng khóa thật sau.

**Giới hạn cần ghi trong báo cáo:** trang khóa sNVM là *plaintext* (Libero 2026.1 không cho loại có xác thực với dữ liệu thường), nên người cầm được board có thể chạy firmware riêng để đọc trang 200. Khóa thật bảo vệ file trên đường truyền và trên Google Drive, không thay được secure boot.
