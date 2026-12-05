/*******************************************************************************
 * audio_snvm.h - Khoa that K_master va next_ctr trong sNVM (FreeRTOS, U54_1)
 *
 * Theo YEU_CAU_FIRMWARE_SNVM.md (phia FPGA, 05/12/2026):
 *   trang 200: khoa PBL5_KEY, plaintext 252 byte, Libero nap luc lap trinh (ROM)
 *     [0]"PBK1" [4]key_id BE [8]K_master 32 byte (K[255:248] truoc) [40]crc32(0..39) BE [44..]0
 *   trang 201: next_ctr, CO Y KHONG khai trong Libero (nap lai job khong ghi de)
 *     [0]"PBC1" [4]key_id BE [8]next_ctr BE [12]crc32(0..11) BE [16..]0
 *     moi ctr < next_ctr coi nhu da dung hoac da dat truoc.
 *
 * Moi lan boot dat truoc mot khoi SNVM_CTR_BLOCK ctr: ghi trang 201 TRUOC khi dung.
 * Khong bao gio in khoa; bo dem chua khoa duoc ghi de 0 ngay sau khi dung.
 * Doc/ghi sNVM loi -> tu choi ghi am voi key_id 1, KHONG tu quay ve khoa thu.
 ******************************************************************************/
#ifndef AUDIO_SNVM_H_
#define AUDIO_SNVM_H_

#include <stdint.h>

#define SNVM_KEY_PAGE      200u
#define SNVM_CTR_PAGE      201u
#define SNVM_PLAIN_LEN     252u
#define SNVM_KEY_ID        1u
#define SNVM_KEY_CRC_REF   0x7177e85bu    /* CRC32 trang khoa phia FPGA bao (doi chieu) */

/* Khoi ctr dat truoc moi lan. 2^24 = ~19 gio am thanh -> trong dot ghi 5 ngay chi ghi sNVM
 * ~6 lan luc Linux dang chay (Linux cung dung mailbox he thong). 2^32 / 2^24 = 256 lan
 * boot cho moi khoa. Phia FPGA de xuat 2^20; doi lai neu can. Thu nghiem dat truoc
 * (buoc 6 cua yeu cau): tam dat (1u << 12) (~16,8 s), xong tra lai. */
#define SNVM_CTR_BLOCK     (1u << 24)
#define SNVM_CTR_MARGIN    4096u          /* con ~16,8 s thi dat truoc khoi ke tiep */

#define SNVM_OK            0
#define SNVM_E_READ       -30             /* dich vu doc sNVM loi (3 lan) */
#define SNVM_E_KEY_MAGIC  -31             /* trang 200 khong co "PBK1" (job chua co khoa?) */
#define SNVM_E_KEY_CRC    -32
#define SNVM_E_KEY_ID     -33
#define SNVM_E_CTR_BAD    -34             /* trang 201 hong / key_id lon hon -> khong tu ve 0 */
#define SNVM_E_WRITE      -35
#define SNVM_E_VERIFY     -36             /* ghi xong doc lai khong khop */
#define SNVM_E_CTR_FULL   -37             /* het khong gian ctr -> doi khoa, tang key_id */
#define SNVM_E_NOT_READY  -38

typedef struct {
    int      key_rc;            /* ket qua kiem trang khoa luc boot */
    int      ctr_rc;            /* ket qua doc + dat truoc trang ctr */
    uint32_t key_id;
    uint32_t key_crc;           /* CRC32 byte 0..39 trang khoa - doi chieu 7177e85b */
    uint32_t prev_next_ctr;     /* next_ctr doc duoc luc boot */
    int      ctr_fresh;         /* 1 = trang 201 chua khoi tao voi khoa nay */
    uint32_t base;              /* ctr dau cua khoi dat truoc lan boot nay */
    uint32_t reserved_end;      /* duoc dung ctr < reserved_end */
    uint32_t writes;            /* so lan ghi trang 201 */
    uint32_t last_write_us;     /* thoi gian lan ghi + doc lai gan nhat */
    uint16_t last_status;       /* ma tra ve cua dich vu he thong gan nhat */
} snvm_state_t;

extern snvm_state_t g_snvm;

/* CRC-32 zlib. Kiem: "123456789" -> 0xCBF43926 */
uint32_t snvm_crc32(const uint8_t *p, uint32_t n);

/* Goi 1 lan luc boot (truoc khi Linux chay): kiem trang khoa, doc trang ctr,
 * dat truoc khoi ctr dau tien. Ket qua o g_snvm. */
int snvm_boot(void);

/* 1 = da san sang ghi am voi key_id 1 */
int snvm_ready(void);

/* Doc lai trang khoa vao k[8] (KMASTER[0] = K[255:224]). Nguoi goi PHAI xoa k sau khi dung. */
int snvm_load_key(uint32_t k[8]);

/* Trong luc ghi: neu cur_ctr gan het khoi -> dat truoc them 1 khoi (ghi + doc lai trang 201). */
int snvm_extend(uint32_t cur_ctr);

#endif /* AUDIO_SNVM_H_ */
