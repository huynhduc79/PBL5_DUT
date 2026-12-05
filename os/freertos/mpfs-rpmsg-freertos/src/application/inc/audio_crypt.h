/*******************************************************************************
 * audio_crypt.h - Driver FreeRTOS cho khoi FPGA audio_crypt_top
 *
 * Nguon: PBL5_FPGA_TAI_LIEU_DAY_DU.md (muc 5-8, Phu luc B = hop dong v1.0)
 *   - APB3 tren FIC_3 @ 0x4000_0500, cua so 0x100, moi truy cap 32 bit
 *   - irq_o -> MSS_INT_F2M[16]
 *   - VERSION phai = 0x0002_0100
 *
 * Luu y: khoi nay thay cho dht11_amp_mailbox (cung dia chi 0x40000500)
 * trong bitstream moi. Doc OUT_DATA (0x40) co tac dung phu (pop FIFO):
 * khong de debugger doc dao vung nay.
 ******************************************************************************/
#ifndef AUDIO_CRYPT_H_
#define AUDIO_CRYPT_H_

#include <stdint.h>

#define ACORE_BASE        0x40000500UL
#define ACORE_PLIC_IRQ    134u            /* MSS_INT_F2M[16], theo MPFS HAL - kiem lai tren board */

/* ---- Offset thanh ghi ---------------------------------------------------- */
#define AC_CTRL           0x00u
#define AC_STATUS         0x04u
#define AC_KMASTER(i)     (0x08u + 4u * (i))   /* i = 0..7, KMASTER[0] = K[255:224] */
#define AC_CTR            0x28u
#define AC_DATA_IN        0x2Cu
#define AC_DATA_OUT       0x30u
#define AC_I2S_CFG        0x34u
#define AC_SRC_SEL        0x38u
#define AC_FIFO_LEVEL     0x3Cu
#define AC_OUT_DATA       0x40u
#define AC_IRQ_THRESH     0x44u
#define AC_IRQ_EN         0x48u
#define AC_IRQ_STATUS     0x4Cu
#define AC_DROP_CNT       0x50u
#define AC_SAMPLE_CNT     0x54u
#define AC_CYCLES_MAX     0x58u
#define AC_STARTUP_SKIP   0x5Cu
#define AC_VERSION        0x60u
#define AC_CLIP_CNT       0x64u
#define AC_DBG            0x68u

#define AC_VERSION_V1     0x00020100u

/* ---- CTRL (0x00) - thanh ghi du 32 bit, moi lan ghi phai kem bit muc ---- */
#define CTRL_ENABLE       (1u << 0)
#define CTRL_START        (1u << 1)
#define CTRL_RESEED_NOW   (1u << 2)
#define CTRL_FIFO_CLR     (1u << 3)
#define CTRL_KEY_CLEAR    (1u << 4)
#define CTRL_OP(x)        (((x) & 3u) << 6)   /* 0 ENC, 1 DEC, 2 SKIP */
#define CTRL_N_SEL        (1u << 8)
#define CTRL_SOFT_RESET   (1u << 31)

/* ---- STATUS (0x04) ------------------------------------------------------- */
#define ST_BUSY           (1u << 0)
#define ST_KEY_READY      (1u << 1)
#define ST_ERROR          (1u << 2)
#define ST_IN_OVF         (1u << 3)
#define ST_OUT_FULL       (1u << 4)
#define ST_OUT_GE_THRESH  (1u << 5)
#define ST_I2S_RUNNING    (1u << 6)
#define ST_CTR_REJECTED   (1u << 7)
#define ST_CMD_IGN        (1u << 8)

/* ---- IRQ_EN / IRQ_STATUS ------------------------------------------------- */
#define IRQ_THRESH_BIT    (1u << 0)
#define IRQ_IN_OVF_BIT    (1u << 1)
#define IRQ_ERROR_BIT     (1u << 2)

#define I2S_CFG(sck_div, ch, shift)  (((sck_div) & 0xFFFu) | (((ch) & 1u) << 12) | (((shift) & 0xFu) << 16))
#define SRC_MIC   0u
#define SRC_RAMP  1u
#define SRC_SINE  2u
#define SRC_REG   3u

/* ---- Giai ma tu 32 bit OUT_DATA ----------------------------------------- */
#define OD_CTR8(w)   (((w) >> 24) & 0xFFu)
#define OD_GAP(w)    (((w) >> 23) & 1u)
#define OD_VALID(w)  (((w) >> 22) & 1u)
#define OD_IDX(w)    (((w) >> 16) & 0x3Fu)
#define OD_C(w)      ((w) & 0xFFFFu)

/* ---- Truy cap thanh ghi -------------------------------------------------- */
static inline uint32_t ac_rd(uint32_t off)
{
    return *(volatile uint32_t *)(uintptr_t)(ACORE_BASE + off);
}

static inline void ac_wr(uint32_t off, uint32_t val)
{
    *(volatile uint32_t *)(uintptr_t)(ACORE_BASE + off) = val;
}

/* ---- Ma loi -------------------------------------------------------------- */
#define AC_OK              0
#define AC_E_VERSION      -1   /* sai bitstream / khong thay khoi */
#define AC_E_CTR_REJECT   -2   /* ctr khong tang -> KHONG duoc ghi am */
#define AC_E_KEY_TIMEOUT  -3   /* RESEED khong ra KEY_READY */
#define AC_E_CMD_IGN      -4   /* lenh bi bo qua */
#define AC_E_BUSY_TIMEOUT -5   /* loi khong ra khoi BUSY */
#define AC_E_MISMATCH     -6   /* ket qua tu kiem sai golden */

/* SOFT_RESET + kiem VERSION. Tra AC_OK hoac AC_E_VERSION. */
int ac_reset_and_check(uint32_t *version_out);

/* Nap K_master (8 tu, big-endian: k[0] = K[255:224]) + CTR, roi RESEED_NOW.
 * Tra AC_OK khi KEY_READY = 1. */
int ac_load_key(const uint32_t k[8], uint32_t ctr);

/* Che do REG: ma/giai 1 mau (lenh phai co KEY_READY, ENABLE = 0, SRC_SEL = 3). */
int ac_reg_process(uint16_t in, uint16_t *out);

/* Tu kiem bang khoa thu 00..1F, ctr 0x1000 (Phu luc C, phan B + C).
 * got[3] nhan 3 ket qua de in ra. Tra AC_OK neu khop b44a / 646d / f72c. */
int ac_selftest_reg(uint16_t got[3]);

/* Bat luong (muc 8 tai lieu): SOFT_RESET, nap khoa + ctr, cau hinh I2S/nguon,
 * roi ENABLE. src = SRC_MIC / SRC_RAMP / SRC_SINE. Buoc 2 chua bat ngat (IRQ_EN = 0). */
int ac_stream_start(const uint32_t k[8], uint32_t ctr, uint32_t src, uint32_t shift);

/* Dung luong: ENABLE = 0, cho FPGA ma not in_fifo (quy tac 8). Chua KEY_CLEAR. */
int ac_stream_stop(void);

/* Rut toi da max tu khoi out_fifo. Tra so tu da doc (doc dung FIFO_LEVEL, khong doc du). */
uint32_t ac_drain(uint32_t *buf, uint32_t max);

/* Doc DROP_CNT (dung cho chau_builder khi gap GAP). */
uint32_t ac_read_drop_cnt(void);

/* Khoa thu khi phat trien (key_id = 0). KHONG dung cho ban ghi that. */
extern const uint32_t g_ac_dev_key[8];

#endif /* AUDIO_CRYPT_H_ */
