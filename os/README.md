# os/ – Phần hệ điều hành (HSS + FreeRTOS U54_1 + Linux U54_2..4)

Hướng dẫn chạy toàn hệ thống từng bước: [`docs/HUONG_DAN_CHAY_HE_THONG.md`](../docs/HUONG_DAN_CHAY_HE_THONG.md).

| Thư mục repo | Trên máy phát triển (đường dẫn trong hướng dẫn) | Nội dung |
|---|---|---|
| `os/freertos/mpfs-rpmsg-freertos/` | `D:\PBL5\CKi\RTOS\mpfs-rpmsg-freertos\` | Project SoftConsole (cấu hình **Master-Default**). Mã ứng dụng ở `src/application/inc/`: `audio_crypt` (driver khối FPGA `0x40000500`), `chau_block` (block `.chau` + CRC16), `audio_ring` (vòng DDR `0x91F01000`), `audio_shm` (bảng trạng thái + lệnh START/STOP), `audio_snvm` (khóa thật + `next_ctr` trong sNVM), `demo_main.c` (task chính) |
| `os/linux/` | `D:\PBL5\CKi\linux\` | Script board (`pbl5_recorder.py`, `pbl5_upload.sh`, `install*.sh`, dịch vụ systemd, `10-pbl5-end0.network`) và laptop (`live_player.py`, `keo_drive.ps1`, `compare_chau.py`, `check_ramp.py`, `build_rclone_riscv64.ps1`) |
| `os/hss/` | `D:\PBL5\CKi\amp_pack\` | `amp_config.yaml` (payload HSS: FreeRTOS U54_1 @ `0x91800000`, U-Boot U54_2..4), `patch_bootscr.py` (chừa vùng FreeRTOS trong device tree), `write_payload_sd.py` |

**Không có trong repo (cố ý):** khóa thật `key.hex`/USK, job FlashPro có khóa sNVM (`*.job`), `rclone.conf` (token Google Drive), binary `rclone` riscv64 (build bằng `os/linux/build_rclone_riscv64.ps1`), `payload.bin`/`u-boot.bin`, file ghi âm. `os/linux/dev_key_00_1f.hex` là **khóa thử công khai** (`key_id 0`), không phải khóa thật.

Sửa lỗi trong HAL Microchip có đánh dấu `PBL5:` – `src/platform/drivers/mss/mss_sys_services/mss_sys_services.c` (`MSS_SYS_secure_nvm_write`: `||` → `&&`).
