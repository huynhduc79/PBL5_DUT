/*******************************************************************************
 * audio_crypt.c - Driver FreeRTOS cho khoi FPGA audio_crypt_top (buoc 1)
 *
 * Buoc 1 chi lam: SOFT_RESET, kiem VERSION, nap khoa, tu kiem che do REG.
 * Luong FIFO / ngat / sNVM se them o cac buoc sau.
 ******************************************************************************/
#include "inc/audio_crypt.h"

/* So lan doc STATUS toi da khi cho. Moi lan doc APB ~ vai tram ns,
 * RESEED (HMAC) chi mat ~344 chu ky 50 MHz = 7 us -> 100000 lan la du du. */
#define AC_POLL_MAX   100000u

/* Khoa thu 00 01 02 ... 1F (Phu luc C). key_id = 0. */
const uint32_t g_ac_dev_key[8] = {
    0x00010203u, 0x04050607u, 0x08090a0bu, 0x0c0d0e0fu,
    0x10111213u, 0x14151617u, 0x18191a1bu, 0x1c1d1e1fu,
};

static int ac_wait_status(uint32_t mask, uint32_t want)
{
    for (uint32_t i = 0; i < AC_POLL_MAX; i++) {
        if ((ac_rd(AC_STATUS) & mask) == want) {
            return AC_OK;
        }
    }
    return -1;
}

int ac_reset_and_check(uint32_t *version_out)
{
    ac_wr(AC_CTRL, CTRL_SOFT_RESET);

    uint32_t v = ac_rd(AC_VERSION);
    if (version_out) {
        *version_out = v;
    }
    return (v == AC_VERSION_V1) ? AC_OK : AC_E_VERSION;
}

int ac_load_key(const uint32_t k[8], uint32_t ctr)
{
    for (uint32_t i = 0; i < 8u; i++) {
        ac_wr(AC_KMASTER(i), k[i]);
    }

    /* Xoa co W1C cu de lan kiem sau la cua lan ghi nay */
    ac_wr(AC_STATUS, ST_CTR_REJECTED | ST_CMD_IGN);

    ac_wr(AC_CTR, ctr);
    if (ac_rd(AC_STATUS) & ST_CTR_REJECTED) {
        return AC_E_CTR_REJECT;           /* ctr cu: dung lai, KHONG ghi am */
    }

    ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_RESEED_NOW);   /* 0x104 */
    if (ac_wait_status(ST_KEY_READY, ST_KEY_READY) != AC_OK) {
        return (ac_rd(AC_STATUS) & ST_CMD_IGN) ? AC_E_CMD_IGN : AC_E_KEY_TIMEOUT;
    }
    return AC_OK;
}

int ac_reg_process(uint16_t in, uint16_t *out)
{
    ac_wr(AC_DATA_IN, (uint32_t)in);      /* ghi DATA_IN = tu START 1 mau */
    if (ac_wait_status(ST_BUSY, 0u) != AC_OK) {
        return AC_E_BUSY_TIMEOUT;
    }
    if (ac_rd(AC_STATUS) & ST_CMD_IGN) {
        return AC_E_CMD_IGN;
    }
    *out = (uint16_t)(ac_rd(AC_DATA_OUT) & 0xFFFFu);
    return AC_OK;
}

int ac_selftest_reg(uint16_t got[3])
{
    static const uint16_t plain[3]  = { 0x0000u, 0x1234u, 0xbeefu };
    static const uint16_t expect[3] = { 0xb44au, 0x646du, 0xf72cu };
    int rc;

    rc = ac_reset_and_check(0);
    if (rc != AC_OK) return rc;

    rc = ac_load_key(g_ac_dev_key, 0x1000u);
    if (rc != AC_OK) return rc;

    ac_wr(AC_SRC_SEL, SRC_REG);
    ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_OP(0));        /* ENC, ENABLE = 0 */

    int result = AC_OK;
    for (int i = 0; i < 3; i++) {
        rc = ac_reg_process(plain[i], &got[i]);
        if (rc != AC_OK) return rc;
        if (got[i] != expect[i]) result = AC_E_MISMATCH;
    }

    /* Huy khoa sau khi thu (thu tu lenh: moi lan ghi CTRL mot lenh) */
    ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_KEY_CLEAR);     /* 0x110 */
    return result;
}

/* ------------------------------------------------------------------------- */
/* BUOC 2: luong qua FIFO (polling)                                          */
/* ------------------------------------------------------------------------- */

int ac_stream_start(const uint32_t k[8], uint32_t ctr, uint32_t src, uint32_t shift)
{
    int rc = ac_reset_and_check(0);
    if (rc != AC_OK) return rc;

    rc = ac_load_key(k, ctr);
    if (rc != AC_OK) return rc;

    ac_wr(AC_I2S_CFG, I2S_CFG(24u, 0u, shift));    /* SCK 1 MHz, kenh trai, fs 15 625 Hz */
    ac_wr(AC_SRC_SEL, src);
    ac_wr(AC_STARTUP_SKIP, 4096u);                 /* 262 ms cho micro on dinh (RAMP bo qua) */
    ac_wr(AC_IRQ_THRESH, 256u);
    ac_wr(AC_IRQ_EN, 0u);                          /* buoc 2: chua dung ngat */
    ac_wr(AC_IRQ_STATUS, IRQ_THRESH_BIT | IRQ_IN_OVF_BIT | IRQ_ERROR_BIT);

    ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_ENABLE);      /* 0x101 */
    return AC_OK;
}

int ac_stream_stop(void)
{
    ac_wr(AC_CTRL, CTRL_N_SEL);                    /* ENABLE = 0, FPGA ma not in_fifo */
    for (uint32_t i = 0; i < AC_POLL_MAX; i++) {
        if (((ac_rd(AC_FIFO_LEVEL) >> 16) == 0u) && !(ac_rd(AC_STATUS) & ST_BUSY)) {
            return AC_OK;
        }
    }
    return AC_E_BUSY_TIMEOUT;
}

uint32_t ac_drain(uint32_t *buf, uint32_t max)
{
    uint32_t n = ac_rd(AC_FIFO_LEVEL) & 0xFFFFu;
    if (n > max) n = max;
    for (uint32_t i = 0; i < n; i++) {
        buf[i] = ac_rd(AC_OUT_DATA);               /* moi lan doc = pop 1 tu */
    }
    return n;
}

uint32_t ac_read_drop_cnt(void)
{
    return ac_rd(AC_DROP_CNT);
}
