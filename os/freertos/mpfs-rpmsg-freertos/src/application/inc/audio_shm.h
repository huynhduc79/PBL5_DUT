/*******************************************************************************
 * audio_shm.h - Vung nho chung FreeRTOS (U54_1) -> Linux (U54_2..4)
 *
 * Vung 0x9180_0000 .. 0x9200_0000 (8 MB) da duoc patch_bootscr.py dat
 * "no-map" trong device tree, nen Linux khong dung toi; Linux doc no qua
 * /dev/mem (mmap). Anh FreeRTOS chi chiem 1 MB dau (0x9180_0000, xem linker).
 *
 *   0x91F0_0000  4 KB  bang trang thai (struct duoi day)      <- buoc 2
 *   0x91F0_1000  ...   bo dem vong block .chau                <- buoc 3
 *
 * L2 cua PolarFire SoC dong bo (coherent) giua cac hart, nen chi can ghi
 * bang con tro volatile va fence truoc khi tang 'seq'.
 * Moi truong 32 bit, little-endian (Linux doc bang struct '<I').
 ******************************************************************************/
#ifndef AUDIO_SHM_H_
#define AUDIO_SHM_H_

#include <stdint.h>

#define SHM_STATUS_ADDR    0x91F00000UL
#define SHM_MAGIC          0x35424C50u      /* "PBL5" khi doc little-endian */

typedef struct {
    uint32_t magic;         /* 0x00 SHM_MAGIC                                   */
    uint32_t step;          /* 0x04 buoc dang chay (2)                         */
    uint32_t seq;           /* 0x08 tang moi lan cap nhat (~1 lan/giay)        */
    uint32_t version;       /* 0x0C VERSION doc tu FPGA                        */
    int32_t  selftest_rc;   /* 0x10 0 = PASS (VERSION + REG + CRC)             */
    uint32_t reg_out01;     /* 0x14 2 ket qua REG dau: (got0 << 16) | got1     */
    uint32_t reg_out2;      /* 0x18 ket qua REG thu 3                          */
    uint32_t golden_bad;    /* 0x1C so tu sai trong 16 tu dau (RAMP)           */
    uint32_t seconds;       /* 0x20                                            */
    uint32_t words_per_s;   /* 0x24                                            */
    uint32_t blocks_per_s;  /* 0x28                                            */
    uint32_t n_words;       /* 0x2C                                            */
    uint32_t n_blocks;      /* 0x30                                            */
    uint32_t n_bytes;       /* 0x34                                            */
    uint32_t n_gaps;        /* 0x38                                            */
    uint32_t n_seq_err;     /* 0x3C                                            */
    uint32_t n_crc_bad;     /* 0x40                                            */
    uint32_t n_invalid;     /* 0x44                                            */
    uint32_t ctr32;         /* 0x48 ctr phien hien tai                         */
    uint32_t fifo_max;      /* 0x4C muc out_fifo lon nhat trong giay vua qua   */
    uint32_t drop_cnt;      /* 0x50                                            */
    uint32_t sample_cnt;    /* 0x54                                            */
    uint32_t cycles_max;    /* 0x58                                            */
    uint32_t fpga_status;   /* 0x5C                                            */
    uint32_t first_len;     /* 0x60 do dai block dau                           */
    uint8_t  first_blk[144];/* 0x64 noi dung block dau (142 byte)              */
} shm_status_t;

#define SHM_STATUS   ((volatile shm_status_t *)(uintptr_t)SHM_STATUS_ADDR)

/* Truong them o buoc 4, nam ngay sau first_blk (0x64 + 144 = 0xF4) */
#define SHM_EXT_ADDR      (SHM_STATUS_ADDR + 0xF4u)
typedef struct {
    uint32_t clip_cnt;      /* 0xF4 so mau bi bao hoa (SHIFT qua cao)          */
    uint32_t src;           /* 0xF8 nguon dang ghi                             */
    uint32_t state;         /* 0xFC trang thai (CTRL_ST_*)                      */
    uint32_t key_id;        /* 0x100 khoa cua phien ghi hien tai (0 thu, 1 that) */
    int32_t  snvm_key_rc;   /* 0x104 0 = doc + kiem trang khoa sNVM OK           */
    int32_t  snvm_ctr_rc;   /* 0x108 0 = trang next_ctr OK, da dat truoc         */
    uint32_t snvm_key_crc;  /* 0x10C CRC32 trang khoa (doi chieu 7177e85b)      */
    uint32_t snvm_reserved_end; /* 0x110 ctr < gia tri nay da dat truoc trong sNVM */
} shm_ext_t;
#define SHM_EXT      ((volatile shm_ext_t *)(uintptr_t)SHM_EXT_ADDR)

/* ---------------------------------------------------------------------------
 * Vung lenh Linux -> FreeRTOS (buoc 4) @ 0x91F0_0800
 * Linux ghi phan "lenh" roi tang cmd_seq; FreeRTOS xu ly va dat ack_seq = cmd_seq.
 * Khi khoi dong, FreeRTOS dat ack_seq = cmd_seq hien co: lenh cu con sot trong
 * DDR (sau reset nong) bi bo qua, khong bao gio tu dong ghi am lai voi ctr cu.
 * ------------------------------------------------------------------------- */
#define SHM_CTRL_ADDR     0x91F00800UL
#define SHM_CTRL_MAGIC    0x4C525443u      /* "CTRL" little-endian */

#define CMD_NONE          0u
#define CMD_START         1u
#define CMD_STOP          2u

#define CTRL_ST_IDLE      0u               /* cho lenh                     */
#define CTRL_ST_REC       1u               /* dang ghi am                  */
#define CTRL_ST_FAIL      2u               /* tu kiem hong, khong nhan lenh */

#define CMD_E_BAD_ARG     -20              /* src / shift / key_id sai      */
#define CMD_E_CTR_OLD     -21              /* ctr <= ctr da dung tu luc boot */
#define CMD_E_BUSY        -22              /* START khi dang ghi            */
#define CMD_E_FAIL        -23              /* FreeRTOS dang o trang thai FAIL */
#define CMD_E_NO_KEY      -24              /* key_id 1 nhung khoa / trang ctr sNVM chua san sang */

typedef struct {
    /* --- Linux ghi --- */
    uint32_t magic;         /* 0x00 SHM_CTRL_MAGIC                              */
    uint32_t cmd_seq;       /* 0x04 tang 1 moi lenh moi                         */
    uint32_t cmd;           /* 0x08 CMD_START / CMD_STOP                        */
    uint32_t src;           /* 0x0C 0 MIC / 1 RAMP / 2 SINE                     */
    uint32_t shift;         /* 0x10 0..8                                        */
    uint32_t ctr_start;     /* 0x14 ctr dau (Linux dat truoc khoi 2^20)        */
    uint32_t key_id;        /* 0x18 hien chi ho tro 0 = khoa thu               */
    uint32_t rsv[9];        /* 0x1C..0x3F                                       */
    /* --- FreeRTOS ghi --- */
    uint32_t ack_seq;       /* 0x40 cmd_seq cua lenh da xu ly                   */
    int32_t  ack_rc;        /* 0x44 0 = OK, <0 = ma loi                         */
    uint32_t state;         /* 0x48 CTRL_ST_*                                   */
    uint32_t last_ctr;      /* 0x4C ctr cuoi da dung (sau STOP)                 */
    uint32_t boot_id;       /* 0x50 boot_id cua vong dang dung                  */
    uint32_t rsv2[11];      /* 0x54..0x7F                                       */
} shm_ctrl_t;
#define SHM_CTRL     ((volatile shm_ctrl_t *)(uintptr_t)SHM_CTRL_ADDR)

#endif /* AUDIO_SHM_H_ */
