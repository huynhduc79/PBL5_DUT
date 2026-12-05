/*******************************************************************************
 * Copyright 2019-2021 Microchip FPGA Embedded Systems Solutions.
 *
 * SPDX-License-Identifier: MIT
 *
 * Application code
 *
 * FreeRTOS example project suitable for Asymmetric Multiprocessing (AMP) configuration
 *
 */

/*******************************************************************************
 * Include files
 */

#include <stdio.h>
#include <string.h>
#include "inc/demo_main.h"
#include "drivers/mss/mss_gpio/mss_gpio.h"
#ifdef REMOTEPROC
#include "remoteproc.h"
#include "rsc_table.h"
#endif

/* FreeRTOS includes */
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "timers.h"
#include "semphr.h"

#include "inc/audio_crypt.h"
#include "inc/chau_block.h"
#include "inc/audio_shm.h"
#include "inc/audio_ring.h"
#include "inc/audio_snvm.h"

/* LED1 (chan T18) = OR(CoreGPIO bit0, MSS GPIO_2 chan 17) trong FPGA.
 * FreeRTOS dieu khien LED1 qua MSS GPIO_2[17] bang thanh ghi SET/CLR nguyen tu,
 * khong anh huong cac chan GPIO khac ma Linux dang dung.
 * KHONG goi MSS_GPIO_init() vi ham do reset toan bo GPIO2. */
#define LED1_GPIO           GPIO2_LO
#define LED1_PIN            17U

static void led1_init(void) {
    (void)mss_config_clk_rst(MSS_PERIPH_GPIO2, (uint8_t) MPFS_HAL_FIRST_HART, PERIPHERAL_ON);
    LED1_GPIO->GPIO_CLR_BITS = (1UL << LED1_PIN);
    LED1_GPIO->GPIO_CFG[LED1_PIN] = MSS_GPIO_OUTPUT_MODE;
}
static inline void led1_on(void)  { LED1_GPIO->GPIO_SET_BITS = (1UL << LED1_PIN); }
static inline void led1_off(void) { LED1_GPIO->GPIO_CLR_BITS = (1UL << LED1_PIN); }

/* Phan bo UART tren Discovery Kit (giong project DHT11):
 *   MMUART1 -> HSS console + Linux ttyS0, MMUART4 -> Linux ttyS1
 *   MMUART0 -> qua fabric ra FTDI UART_D, Linux KHONG dung
 * => FreeRTOS dung MMUART0. */
#define AUD_UART            (&g_mss_uart0_lo)
#define AUD_UART_PERIPH     MSS_PERIPH_MMUART0
#define LOG(...)            ee_printf_to(AUD_UART, __VA_ARGS__)

/* ========================================================================= */
/* BUOC 4: FreeRTOS cho lenh START/STOP tu Linux, ghi am MIC (hoac RAMP/SINE) */
/*   FPGA -> rut FIFO -> block .chau -> vong DDR -> Linux ghi file 60 s       */
/*   COM36 in luong du lieu tom tat moi giay (UART 115200 khong cho noi       */
/*   34,7 KB/s nen chi in thong ke + 8 tu ban ma dau moi giay).               */
/* ========================================================================= */

#define POLL_MS             10u      /* 10 ms ~ 156 mau; out_fifo 2048 tu = 131 ms */
#define DRAIN_MAX           512u
#define FS_MILLI_HZ         15625000u
#define PEEK_WORDS          8u

/* 16 tu OUT_DATA dau tien mong doi khi RAMP + khoa thu + ctr 0x1000 (Phu luc C, D) */
static const uint32_t k_golden_ramp[16] = {
    0x0040b44au, 0x00416ca0u, 0x004228b1u, 0x00435137u,
    0x00448f0au, 0x0045a093u, 0x004684beu, 0x004716bfu,
    0x00484db2u, 0x0049b5a9u, 0x004ac35eu, 0x004b0643u,
    0x004cf30eu, 0x004dade5u, 0x004e0fc2u, 0x004fb9dau,
};
static const char *const k_src_name[3] = { "MIC", "RAMP", "SINE" };

static uint32_t        s_words[DRAIN_MAX];
static chau_builder_t  s_cb;
static uint8_t         s_first_blk[CHAU_MAX_BLOCK_LEN];
static uint32_t        s_first_len;
static uint32_t        s_crc_bad;       /* tu kiem lai CRC moi block */

/* Noi nhan block: tu kiem CRC roi day vao bo dem vong DDR cho Linux. */
static void block_sink(const uint8_t *blk, uint32_t len, void *user)
{
    (void)user;
    uint16_t crc = (uint16_t)((blk[len - 2u] << 8) | blk[len - 1u]);
    if (blk[0] != 0xA5u || blk[1] != 0x5Au || chau_crc16(&blk[2], len - 4u) != crc) {
        s_crc_bad++;
    }
    ring_push((void *)(uintptr_t)RING_ADDR, blk, len);
    if (s_first_len == 0u) {
        for (uint32_t i = 0; i < len; i++) s_first_blk[i] = blk[i];
        s_first_len = len;
    }
}

/* Kiem CRC-16/CCITT-FALSE bang vector chuan "123456789" -> 0x29B1 */
static int crc_selftest(void)
{
    static const uint8_t v[9] = { '1','2','3','4','5','6','7','8','9' };
    return chau_crc16(v, 9u) == 0x29B1u;
}

/* ---- Trang thai mot phien ghi am ---------------------------------------- */
typedef struct {
    uint32_t src, shift, ctr_start, key_id;
    uint32_t golden_seen, golden_bad, max_level;
    uint32_t last_words, last_blocks, seconds, ms;
    uint32_t peek[PEEK_WORDS], n_peek;
} rec_t;

static rec_t    s_rec;
static uint32_t s_state = CTRL_ST_IDLE;
static uint32_t s_last_ctr_used;          /* khoa thu (key_id 0): ctr lon nhat da dung tu luc boot */
static int      s_any_ctr_used;
static uint32_t s_last_ctr_k1;            /* khoa that (key_id 1): ctr lon nhat da dung tu luc boot */
static int      s_any_ctr_k1;

static void publish_status(volatile shm_status_t *sh, int ok)
{
    rec_t *r = &s_rec;
    sh->golden_bad   = r->golden_bad;
    sh->seconds      = r->seconds;
    sh->words_per_s  = s_cb.n_words - r->last_words;
    sh->blocks_per_s = s_cb.n_blocks - r->last_blocks;
    sh->n_words      = s_cb.n_words;
    sh->n_blocks     = s_cb.n_blocks;
    sh->n_bytes      = s_cb.n_bytes;
    sh->n_gaps       = s_cb.n_gaps;
    sh->n_seq_err    = s_cb.n_seq_err;
    sh->n_crc_bad    = s_crc_bad;
    sh->n_invalid    = s_cb.n_invalid;
    sh->ctr32        = s_cb.ctr32;
    sh->fifo_max     = r->max_level;
    sh->drop_cnt     = ac_rd(AC_DROP_CNT);
    sh->sample_cnt   = ac_rd(AC_SAMPLE_CNT);
    sh->cycles_max   = ac_rd(AC_CYCLES_MAX);
    sh->fpga_status  = ac_rd(AC_STATUS);
    if (sh->first_len == 0u && s_first_len) {
        for (uint32_t i = 0; i < s_first_len; i++) sh->first_blk[i] = s_first_blk[i];
        sh->first_len = s_first_len;
    }
    SHM_EXT->clip_cnt = ac_rd(AC_CLIP_CNT);
    SHM_EXT->src      = r->src;
    SHM_EXT->state    = s_state;
    SHM_EXT->key_id   = r->key_id;
    SHM_EXT->snvm_reserved_end = g_snvm.reserved_end;
    (void)ok;
    __asm volatile ("fence rw, rw" ::: "memory");
    sh->seq++;
}

/* Rut het out_fifo vao bo dung block. Tra muc FIFO luc bat dau. */
static uint32_t drain_all(void)
{
    rec_t *r = &s_rec;
    uint32_t lvl = ac_rd(AC_FIFO_LEVEL) & 0xFFFFu;
    uint32_t n;
    do {
        n = ac_drain(s_words, DRAIN_MAX);
        for (uint32_t i = 0; i < n; i++) {
            uint32_t w = s_words[i];
            if (r->src == SRC_RAMP && r->ctr_start == 0x1000u && r->golden_seen < 16u) {
                if (w != k_golden_ramp[r->golden_seen]) r->golden_bad++;
                r->golden_seen++;
            }
            if (r->n_peek < PEEK_WORDS && OD_VALID(w)) {
                r->peek[r->n_peek++] = w;
            }
            chau_push_word(&s_cb, w);
        }
    } while (n == DRAIN_MAX);
    return lvl;
}

static int rec_start(const volatile shm_ctrl_t *c, volatile shm_status_t *sh)
{
    uint32_t src = c->src, shift = c->shift, ctr = c->ctr_start, key_id = c->key_id;
    uint32_t key[8];

    if (s_state == CTRL_ST_REC)                          return CMD_E_BUSY;
    if (src > SRC_SINE || shift > 8u || key_id > 1u)     return CMD_E_BAD_ARG;
    if (key_id == 0u) {
        /* Khoa thu (demo): ctr do Linux dat truoc */
        if (s_any_ctr_used && ctr <= s_last_ctr_used)    return CMD_E_CTR_OLD;
        for (uint32_t i = 0; i < 8u; i++) key[i] = g_ac_dev_key[i];
    } else {
        /* Khoa that trong sNVM: FreeRTOS tu chon ctr trong khoi da dat truoc, bo qua ctr Linux gui */
        if (!snvm_ready())                               return CMD_E_NO_KEY;
        ctr = g_snvm.base;
        if (s_any_ctr_k1 && s_last_ctr_k1 + 1u > ctr) ctr = s_last_ctr_k1 + 1u;
        int erc = snvm_extend(ctr);                      /* gan het khoi -> dat truoc them */
        if (erc != SNVM_OK)                              return erc;
        if (ctr >= g_snvm.reserved_end)                  return SNVM_E_CTR_FULL;
        int krc = snvm_load_key(key);
        if (krc != SNVM_OK)                              return krc;
    }

    rec_t *r = &s_rec;
    uint8_t *p = (uint8_t *)r;
    for (uint32_t i = 0; i < sizeof(*r); i++) p[i] = 0u;
    r->src = src; r->shift = shift; r->ctr_start = ctr; r->key_id = key_id;
    s_first_len = 0u;
    s_crc_bad = 0u;
    sh->first_len = 0u;

    uint32_t boot_id = (uint32_t)read_csr(mcycle);
    ring_init((void *)(uintptr_t)RING_ADDR, boot_id, src, shift, key_id, ctr, FS_MILLI_HZ);
    chau_init(&s_cb, ctr, (uint8_t)(src != SRC_MIC), 0u, ac_read_drop_cnt, block_sink, NULL);

    int rc = ac_stream_start(key, ctr, src, shift);
    { volatile uint32_t *vk = key; for (uint32_t i = 0; i < 8u; i++) vk[i] = 0u; }   /* xoa khoa khoi RAM */
    /* Tu luc nap ctr vao FPGA (du thanh cong hay khong) coi nhu ctr da bi dung */
    if (key_id == 0u) {
        if (!s_any_ctr_used || ctr > s_last_ctr_used) s_last_ctr_used = ctr;
        s_any_ctr_used = 1;
    } else {
        if (!s_any_ctr_k1 || ctr > s_last_ctr_k1) s_last_ctr_k1 = ctr;
        s_any_ctr_k1 = 1;
    }
    if (rc != AC_OK) {
        ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_KEY_CLEAR);
        return rc;
    }
    SHM_CTRL->boot_id = boot_id;
    s_state = CTRL_ST_REC;
    LOG("\r\n[REC] BAT DAU nguon=%s shift=%u ctr=0x%08x key_id=%u (fs 15625 Hz)\r\n",
        k_src_name[src], (unsigned)shift, (unsigned)ctr, (unsigned)key_id);
    if (src == SRC_MIC) {
        LOG("[REC] Bo 4096 mau dau (262 ms) cho micro on dinh (STARTUP_SKIP)\r\n");
    }
    return AC_OK;
}

static int rec_stop(volatile shm_status_t *sh)
{
    if (s_state != CTRL_ST_REC) return AC_OK;
    int rc = ac_stream_stop();                /* ENABLE = 0, cho FPGA ma not in_fifo */
    (void)drain_all();                        /* rut not out_fifo */
    chau_flush(&s_cb);                        /* dong block do */
    if (s_cb.have_ctr) {
        if (s_rec.key_id == 0u) {
            if (s_cb.ctr32 > s_last_ctr_used) s_last_ctr_used = s_cb.ctr32;
        } else {
            if (s_cb.ctr32 > s_last_ctr_k1) s_last_ctr_k1 = s_cb.ctr32;
        }
    }
    ac_wr(AC_CTRL, CTRL_N_SEL | CTRL_KEY_CLEAR);   /* 0x110: huy khoa */
    s_state = CTRL_ST_IDLE;
    publish_status(sh, 1);
    LOG("[REC] DUNG: %u mau, %u block, ctr cuoi 0x%08x, gap=%u seq_err=%u crc_bad=%u (rc=%d)\r\n",
        (unsigned)s_cb.n_words, (unsigned)s_cb.n_blocks, (unsigned)s_cb.ctr32,
        (unsigned)s_cb.n_gaps, (unsigned)s_cb.n_seq_err, (unsigned)s_crc_bad, rc);
    return rc;
}

void audio_amp_task(void *pvParameters) {
    (void)pvParameters;
    uint32_t ver = 0;
    uint16_t got[3] = {0, 0, 0};

    (void)mss_config_clk_rst(AUD_UART_PERIPH, (uint8_t) MPFS_HAL_FIRST_HART, PERIPHERAL_ON);
    MSS_UART_init(AUD_UART, MSS_UART_115200_BAUD,
                  MSS_UART_DATA_8_BITS | MSS_UART_NO_PARITY | MSS_UART_ONE_STOP_BIT);
    led1_init();

    LOG("\r\n[FreeRTOS - U54_1] PBL5 audio_crypt - BUOC 4 @ 0x%08x\r\n", (unsigned)ACORE_BASE);

    /* ---- Tu kiem (buoc 1): VERSION + che do REG + CRC ---- */
    int rc = ac_reset_and_check(&ver);
    LOG("[A] VERSION = 0x%08x (mong doi 0x%08x) -> %s\r\n",
        (unsigned)ver, (unsigned)AC_VERSION_V1, rc == AC_OK ? "PASS" : "FAIL");
    if (rc == AC_OK) {
        rc = ac_selftest_reg(got);
        LOG("[C] REG ENC: %04x %04x %04x (mong doi b44a 646d f72c) -> %s (rc=%d)\r\n",
            got[0], got[1], got[2], rc == AC_OK ? "PASS" : "FAIL", rc);
    }
    int crc_ok = crc_selftest();
    LOG("[2] CRC16 -> %s\r\n", crc_ok ? "PASS" : "FAIL");
    /* Tu kiem REG da dung ctr 0x1000 voi khoa thu */
    s_last_ctr_used = 0x1000u;
    s_any_ctr_used = 1;

    /* ---- Khoa that trong sNVM (key_id 1): doc trang 200, dat truoc khoi ctr o trang 201 ---- */
    int src_snvm = snvm_boot();
    if (g_snvm.key_rc == SNVM_OK) {
        LOG("[KEY] sNVM trang %u: key_id=%u, CRC32=%08x (doi chieu %08x) -> %s\r\n",
            (unsigned)SNVM_KEY_PAGE, (unsigned)g_snvm.key_id, (unsigned)g_snvm.key_crc,
            (unsigned)SNVM_KEY_CRC_REF, g_snvm.key_crc == SNVM_KEY_CRC_REF ? "KHOP" : "KHAC");
    } else {
        LOG("[KEY] sNVM trang %u: KHONG doc duoc khoa (rc=%d, status=0x%x) -> chi ghi duoc voi khoa thu key_id 0\r\n",
            (unsigned)SNVM_KEY_PAGE, g_snvm.key_rc, (unsigned)g_snvm.last_status);
    }
    if (g_snvm.key_rc == SNVM_OK) {
        if (g_snvm.ctr_rc == SNVM_OK) {
            LOG("[KEY] sNVM trang %u: %s next_ctr=0x%08x -> dat truoc 0x%08x..0x%08x (ghi+doc lai %u us)\r\n",
                (unsigned)SNVM_CTR_PAGE, g_snvm.ctr_fresh ? "CHUA KHOI TAO (lan dau voi khoa nay)," : "",
                (unsigned)g_snvm.prev_next_ctr, (unsigned)g_snvm.base,
                (unsigned)(g_snvm.reserved_end - 1u), (unsigned)g_snvm.last_write_us);
        } else {
            LOG("[KEY] sNVM trang %u: LOI rc=%d status=0x%x -> TU CHOI ghi am key_id 1\r\n",
                (unsigned)SNVM_CTR_PAGE, g_snvm.ctr_rc, (unsigned)g_snvm.last_status);
        }
    }
    (void)src_snvm;

    /* ---- Bang trang thai + vung lenh ---- */
    volatile shm_status_t *sh = SHM_STATUS;
    {
        volatile uint8_t *p = (volatile uint8_t *)sh;
        for (uint32_t i = 0; i < sizeof(shm_status_t) + sizeof(shm_ext_t); i++) p[i] = 0u;
    }
    sh->step        = 5u;
    sh->version     = ver;
    sh->selftest_rc = (rc != AC_OK) ? rc : (crc_ok ? 0 : -100);
    sh->reg_out01   = ((uint32_t)got[0] << 16) | got[1];
    sh->reg_out2    = got[2];

    volatile shm_ctrl_t *c = SHM_CTRL;
    s_state = (rc == AC_OK && crc_ok) ? CTRL_ST_IDLE : CTRL_ST_FAIL;
    c->ack_seq  = c->cmd_seq;         /* bo qua lenh cu con sot trong DDR */
    c->ack_rc   = 0;
    c->last_ctr = s_last_ctr_used;
    c->boot_id  = 0u;
    c->state    = s_state;
    SHM_EXT->state = s_state;
    SHM_EXT->snvm_key_rc       = g_snvm.key_rc;
    SHM_EXT->snvm_ctr_rc       = g_snvm.ctr_rc;
    SHM_EXT->snvm_key_crc      = g_snvm.key_crc;
    SHM_EXT->snvm_reserved_end = g_snvm.reserved_end;
    __asm volatile ("fence rw, rw" ::: "memory");
    sh->magic       = SHM_MAGIC;
    sh->seq         = 1u;

    if (s_state == CTRL_ST_FAIL) {
        LOG("[FreeRTOS] Tu kiem FAIL - khong nhan lenh ghi am. LED1 nhay rat nhanh.\r\n");
    } else {
        LOG("[FreeRTOS] San sang. Cho lenh START tu Linux (pbl5_recorder.py) @ 0x%08x\r\n",
            (unsigned)SHM_CTRL_ADDR);
    }

    int led = 0;
    uint32_t led_ms = 0, idle_ms = 0;
    TickType_t last_wake = xTaskGetTickCount();

    for (;;) {
        vTaskDelayUntil(&last_wake, pdMS_TO_TICKS(POLL_MS));

        /* ---- Lenh tu Linux ---- */
        if (c->magic == SHM_CTRL_MAGIC && c->cmd_seq != c->ack_seq) {
            uint32_t seq = c->cmd_seq;
            __asm volatile ("fence rw, rw" ::: "memory");
            int crc;
            if (s_state == CTRL_ST_FAIL)      crc = CMD_E_FAIL;
            else if (c->cmd == CMD_START)     crc = rec_start(c, sh);
            else if (c->cmd == CMD_STOP)      crc = rec_stop(sh);
            else                              crc = CMD_E_BAD_ARG;
            if (crc != AC_OK) {
                LOG("[CMD] lenh %u (seq %u) bi tu choi, rc=%d\r\n", (unsigned)c->cmd, (unsigned)seq, crc);
            }
            c->ack_rc   = crc;
            c->state    = s_state;
            c->last_ctr = s_last_ctr_used;
            __asm volatile ("fence rw, rw" ::: "memory");
            c->ack_seq  = seq;
        }

        /* ---- Dang ghi: rut FIFO ---- */
        int ok = 1;
        if (s_state == CTRL_ST_REC) {
            rec_t *r = &s_rec;
            uint32_t lvl = drain_all();
            if (lvl > r->max_level) r->max_level = lvl;
            if (r->key_id == 1u && s_cb.have_ctr && s_cb.ctr32 + SNVM_CTR_MARGIN >= g_snvm.reserved_end) {
                uint32_t old_end = g_snvm.reserved_end;
                int erc = snvm_extend(s_cb.ctr32);
                if (erc == SNVM_OK) {
                    LOG("[KEY] Dat truoc them ctr: 0x%08x -> 0x%08x (ghi+doc lai sNVM %u us, DROP_CNT=%u)\r\n",
                        (unsigned)old_end, (unsigned)g_snvm.reserved_end,
                        (unsigned)g_snvm.last_write_us, (unsigned)ac_rd(AC_DROP_CNT));
                } else {
                    LOG("[KEY] LOI ghi sNVM khi dat truoc ctr (rc=%d) -> DUNG GHI AM\r\n", erc);
                    (void)rec_stop(sh);
                    continue;
                }
            }
            ok = (r->golden_bad == 0u) && (s_cb.n_seq_err == 0u) && (s_cb.n_gaps == 0u) && (s_crc_bad == 0u);

            r->ms += POLL_MS;
            if (r->ms >= 1000u) {
                r->ms = 0u;
                r->seconds++;
                uint32_t st = ac_rd(AC_STATUS);
                LOG("[REC %s] t=%us mau/s=%u block/s=%u ctr=0x%08x | gap=%u drop=%u clip=%u seq_err=%u crc_bad=%u I2S=%u fifo_max=%u -> %s\r\n",
                    k_src_name[r->src], (unsigned)r->seconds,
                    (unsigned)(s_cb.n_words - r->last_words), (unsigned)(s_cb.n_blocks - r->last_blocks),
                    (unsigned)s_cb.ctr32, (unsigned)s_cb.n_gaps, (unsigned)ac_rd(AC_DROP_CNT),
                    (unsigned)ac_rd(AC_CLIP_CNT), (unsigned)s_cb.n_seq_err, (unsigned)s_crc_bad,
                    (unsigned)((st & ST_I2S_RUNNING) ? 1u : 0u), (unsigned)r->max_level, ok ? "OK" : "LOI");
                if (r->n_peek == PEEK_WORDS) {
                    LOG("[REC %s]   OUT_DATA: %08x %08x %08x %08x %08x %08x %08x %08x\r\n",
                        k_src_name[r->src],
                        (unsigned)r->peek[0], (unsigned)r->peek[1], (unsigned)r->peek[2], (unsigned)r->peek[3],
                        (unsigned)r->peek[4], (unsigned)r->peek[5], (unsigned)r->peek[6], (unsigned)r->peek[7]);
                }
                publish_status(sh, ok);
                r->last_words  = s_cb.n_words;
                r->last_blocks = s_cb.n_blocks;
                r->max_level   = 0u;
                r->n_peek      = 0u;
            }
        } else if (s_state == CTRL_ST_IDLE) {
            idle_ms += POLL_MS;
            if (idle_ms >= 10000u) {       /* nhac moi 10 s khi dang cho */
                idle_ms = 0u;
                LOG("[FreeRTOS] Dang cho lenh START (ctr cuoi da dung 0x%08x)\r\n", (unsigned)s_last_ctr_used);
            }
        }

        /* ---- LED1: cho = nhay 1 s; ghi am OK = 0,25 s; loi = sang; FAIL = 150 ms ---- */
        led_ms += POLL_MS;
        uint32_t period = (s_state == CTRL_ST_FAIL) ? 150u : (s_state == CTRL_ST_REC ? 250u : 1000u);
        if (s_state == CTRL_ST_REC && !ok) {
            led1_on();
        } else if (led_ms >= period) {
            led_ms = 0u;
            led = !led;
            if (led) led1_on(); else led1_off();
        }
    }
}

#define RPMSG_RX_MAX_BUFF_SIZE    256U

/*******************************************************************************
 * Macros
 */
#define RPMSG_SHARED_MEMORY_BASE  ((void*)0x91D00000)
#define RPMSG_SHARED_MEMORY_SIZE (0x50000)

/*******************************************************************************
 * Instance definition
 */
static void* rpmsg_lite_base = RPMSG_SHARED_MEMORY_BASE;

/*******************************************************************************
 * Function prototypes
 */
static void freertos_task_one( void *pvParameters );
static void rpmsg_setup(rpmsg_comm_stack_handle_t handle);
void clear_rpmsg_buffer(rpmsg_comm_stack_handle_t handle);

#ifdef RPMSG_MASTER
static void app_nameservice_isr_cb(uint32_t new_ept, const char *new_ept_name, uint32_t flags, void *user_data);
#endif

/*******************************************************************************
 * Functions
 *******************************************************************************/

void start_demo()
{
	BaseType_t rtos_result;

#if (IMAGE_LOADED_BY_BOOTLOADER == 0)

    /*Put this hart into WFI.*/

    do
    {
        __asm("wfi");
    }while(0 == (read_csr(mip) & MIP_MSIP));

    /* The hart is out of WFI, clear the SW interrupt. Hear onwards Application
     * can enable and use any interrupts as required */
    clear_soft_interrupt();
#endif

    /* KHONG khoi tao MMUART1 (UART_APP) o day: MMUART1 la console cua Linux.
     * Reset/khoi tao lai no tu U54_1 se lam hong console Linux.
     * Task audio tu khoi tao MMUART0 cua rieng no. */

    PLIC_init();

    /* Tam khoa task demo RPMsg de giu sach cong MMUART1 cho Linux
        rtos_result = xTaskCreate( freertos_task_one, "task1", configMINIMAL_STACK_SIZE, NULL, PRIMARY_PRIORITY, NULL );
        if(1 != rtos_result)
        {
            int ix;
            for(;;)
                ix++;
        }
        */

        xTaskCreate(audio_amp_task, "AUDIO", 1024, NULL, 2, NULL);
        /* Start the kernel.  From here on, only tasks and interrupts will run. */
        vTaskStartScheduler();

}

void clear_rpmsg_buffer(rpmsg_comm_stack_handle_t handle)
{
    uint32_t remote_addr;
    uint32_t len;
    char buff[RPMSG_RX_MAX_BUFF_SIZE];

    rpmsg_comm_stack_t *rpmsgHandle;
    rpmsgHandle = (rpmsg_comm_stack_t *)handle;

    while(rpmsg_queue_get_current_size(rpmsgHandle->ctrl_q) > 0)
    {
        /* free the rpmsg buffer */
        rpmsg_queue_recv(rpmsgHandle->my_rpmsg, rpmsgHandle->ctrl_q, 
                (uint32_t *)&remote_addr, (char *)&buff, sizeof(buff), &len, RL_BLOCK);
    }
}

void freertos_task_one( void *pvParameters )
{
    uint8_t rx_buff[1];
    uint8_t rx_size = 0;

    rpmsg_comm_stack_t my_rpmsg_instance;

#ifdef RPMSG_MASTER
    const uint8_t g_message[] =
    "\r\n\r\n\r\n **** PolarFire SoC Icicle Kit AMP RPMsg Master FreeRTOS example ****\r\n\r\n\r\n";
#else
    const uint8_t g_message[] =
    "\r\n\r\n\r\n **** PolarFire SoC Icicle Kit AMP RPMsg Remote FreeRTOS example ****\r\n\r\n\r\n";
#endif

    const uint8_t g_menu[] =
    "\r\n\
    Press 0 to show this menu\r\n\
    Press 1 to run ping pong demo\r\n\
    Press 2 to run console demo\r\n\
    Press 3 to run sample echo demo\r\n";

    vPortSetupTimer();

    MSS_UART_polled_tx(UART_APP, g_message, sizeof(g_message));

    /* 
    If remoteproc is enabled, configure the IHC so that we can receive control
    messages. This function is useful for scenarios where we would
    like to start/stop a bare metal/RTOS application from Linux
    */
#ifdef REMOTEPROC
#ifdef RPMSG_MASTER
    rproc_setup(RL_PLATFORM_MIV_IHC_CH8_LINK_ID);
#else
    rproc_setup(RL_PLATFORM_MIV_IHC_CH21_LINK_ID);
#endif
#endif

    rpmsg_setup(&my_rpmsg_instance);

    MSS_UART_polled_tx(UART_APP, g_menu, sizeof(g_menu));

    while(1)
    {
        rx_size = MSS_UART_get_rx(UART_APP, rx_buff, sizeof(rx_buff));
        if (rx_size > 0)
        {
#ifndef RPMSG_MASTER
            clear_rpmsg_buffer(&my_rpmsg_instance);
#endif
            switch(rx_buff[0])
            {
                case '0':
                    MSS_UART_polled_tx(UART_APP, g_menu, sizeof(g_menu));
                    break;
                case '1':
                    rpmsg_pingpong_demo(&my_rpmsg_instance);
                    break;
                case '2':
                    rpmsg_console_demo(&my_rpmsg_instance);
                    break;
                case '3':
                    rpmsg_echo_demo(&my_rpmsg_instance);
                    break;
                default:
                    break;
            }
        }
    }

    rpmsg_lite_destroy_ept(my_rpmsg_instance.my_rpmsg, my_rpmsg_instance.ctrl_ept);
    rpmsg_queue_destroy(my_rpmsg_instance.my_rpmsg, my_rpmsg_instance.ctrl_q);
    rpmsg_lite_deinit(my_rpmsg_instance.my_rpmsg);
}

void rpmsg_setup(rpmsg_comm_stack_handle_t handle)
{
    rpmsg_comm_stack_t *rpmsgHandle;
    rpmsgHandle = (rpmsg_comm_stack_t *)handle;

    rpmsgHandle->remote_addr = 0xFFFFFFFF;

#ifdef RPMSG_MASTER

    /* RPMsg Master Mode */
    rpmsgHandle->my_rpmsg = rpmsg_lite_master_init(rpmsg_lite_base, RPMSG_SHARED_MEMORY_SIZE, RL_PLATFORM_MIV_IHC_CH8_LINK_ID, RL_NO_FLAGS);
    rpmsgHandle->ctrl_q = rpmsg_queue_create(rpmsgHandle->my_rpmsg);
    rpmsgHandle->ns_handle = rpmsg_ns_bind(rpmsgHandle->my_rpmsg, app_nameservice_isr_cb, (void *)&(rpmsgHandle->remote_addr));
    MSS_UART_polled_tx_string(UART_APP, "\r\nWaiting for remote to send name service announcement..\r\n");

    /* Wait until the second context issues the nameservice isr and the remote endpoint address is known. */
    while (0xFFFFFFFF == rpmsgHandle->remote_addr);
#else
    /* RPMsg Remote Mode */

    rpmsgHandle->my_rpmsg = rpmsg_lite_remote_init(rpmsg_lite_base, RL_PLATFORM_MIV_IHC_CH21_LINK_ID, RL_NO_FLAGS);
    rpmsgHandle->ctrl_q = rpmsg_queue_create(rpmsgHandle->my_rpmsg);

#ifdef REMOTEPROC
    copyResourceTable();
    /* Notify master context fw has booted up and is ready for rpmsg communication */
    platform_ready(RL_PLATFORM_MIV_IHC_CH21_LINK_ID);
#endif

    MSS_UART_polled_tx_string(UART_APP, "\r\nWaiting for master to get ready...\r\n");

    while(!rpmsg_lite_is_link_up(rpmsgHandle->my_rpmsg))
    {
        MSS_UART_polled_tx_string(UART_APP,".");
        vTaskDelay(300);
    }

    MSS_UART_polled_tx_string(UART_APP, "\r\nMaster is ready\r\n");
#endif
}

#ifdef RPMSG_MASTER
static void app_nameservice_isr_cb(uint32_t new_ept, const char *new_ept_name, uint32_t flags, void *user_data)
{
    uint32_t *data = (uint32_t *)user_data;
    *data = new_ept;
}
#endif

volatile uint64_t* mtime = (volatile uint64_t*)0x0200bff8;
volatile uint64_t* timecmp = ((volatile uint64_t*)0x02004000) + MPFS_HAL_FIRST_HART;
uint8_t __attribute__ ((section (".FreeRTOSheap"))) ucHeap[configTOTAL_HEAP_SIZE];

void vApplicationMallocFailedHook( void )
{
    /* vApplicationMallocFailedHook() will only be called if
    configUSE_MALLOC_FAILED_HOOK is set to 1 in FreeRTOSConfig.h.  It is a hook
    function that will get called if a call to pvPortMalloc() fails.
    pvPortMalloc() is called internally by the kernel whenever a task, queue,
    timer or semaphore is created.  It is also called by various parts of the
    demo application.  If heap_1.c or heap_2.c are used, then the size of the
    heap available to pvPortMalloc() is defined by configTOTAL_HEAP_SIZE in
    FreeRTOSConfig.h, and the xPortGetFreeHeapSize() API function can be used
    to query the size of free heap space that remains (although it does not
    provide information on how the remaining heap might be fragmented). */
    taskDISABLE_INTERRUPTS();
    for( ;; );
}
/*-----------------------------------------------------------*/

void vApplicationIdleHook( void )
{
    /* vApplicationIdleHook() will only be called if configUSE_IDLE_HOOK is set
    to 1 in FreeRTOSConfig.h.  It will be called on each iteration of the idle
    task.  It is essential that code added to this hook function never attempts
    to block in any way (for example, call xQueueReceive() with a block time
    specified, or call vTaskDelay()).  If the application makes use of the
    vTaskDelete() API function (as this demo application does) then it is also
    important that vApplicationIdleHook() is permitted to return to its calling
    function, because it is the responsibility of the idle task to clean up
    memory allocated by the kernel to any task that has since been deleted. */
}
/*-----------------------------------------------------------*/

void vApplicationStackOverflowHook( TaskHandle_t pxTask, char *pcTaskName )
{
    ( void ) pcTaskName;
    ( void ) pxTask;

    /* Run time stack overflow checking is performed if
    configCHECK_FOR_STACK_OVERFLOW is defined to 1 or 2.  This hook
    function is called if a stack overflow is detected. */
    taskDISABLE_INTERRUPTS();
    for( ;; );
}
