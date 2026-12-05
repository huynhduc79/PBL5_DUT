/*******************************************************************************
 * audio_snvm.c - Khoa that va next_ctr trong sNVM (xem audio_snvm.h)
 ******************************************************************************/
#include <string.h>
#include "mpfs_hal/mss_hal.h"
#include "drivers/mss/mss_sys_services/mss_sys_services.h"
#include "FreeRTOS.h"
#include "task.h"
#include "inc/audio_snvm.h"

#define SNVM_TRIES      3u
#define CPU_MHZ         625u            /* mcycle cua U54 (giong project DHT11) */

snvm_state_t g_snvm;

static uint8_t s_page[SNVM_PLAIN_LEN];  /* bo dem doc trang (co the chua khoa -> luon xoa) */
static uint8_t s_dummy_usk[12];         /* HAL doi p_user_key != NULL ca voi plaintext */

static uint32_t be32(const uint8_t *p)
{
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}

static void put_be32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);  p[3] = (uint8_t)v;
}

static void wipe(void *buf, uint32_t n)
{
    volatile uint8_t *p = (volatile uint8_t *)buf;
    while (n--) *p++ = 0u;
}

uint32_t snvm_crc32(const uint8_t *p, uint32_t n)
{
    uint32_t c = 0xFFFFFFFFu;
    while (n--) {
        c ^= *p++;
        for (int k = 0; k < 8; k++) {
            c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
        }
    }
    return ~c;
}

static void short_wait(void)
{
    if (xTaskGetSchedulerState() == taskSCHEDULER_RUNNING) {
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

static int read_page(uint8_t page)
{
    uint8_t admin[4];
    for (uint32_t t = 0; t < SNVM_TRIES; t++) {
        uint16_t st = MSS_SYS_secure_nvm_read(page, NULL, admin, s_page, SNVM_PLAIN_LEN, 0u);
        g_snvm.last_status = st;
        if (st == MSS_SYS_SUCCESS) {
            return SNVM_OK;
        }
        short_wait();
    }
    wipe(s_page, sizeof(s_page));
    return SNVM_E_READ;
}

/* Kiem trang khoa dang nam trong s_page. Khong xoa s_page. */
static int check_key_page(void)
{
    if (memcmp(s_page, "PBK1", 4) != 0) return SNVM_E_KEY_MAGIC;
    uint32_t crc = snvm_crc32(s_page, 40u);
    if (crc != be32(&s_page[40])) return SNVM_E_KEY_CRC;
    if (be32(&s_page[4]) != SNVM_KEY_ID) return SNVM_E_KEY_ID;
    g_snvm.key_id  = be32(&s_page[4]);
    g_snvm.key_crc = crc;
    return SNVM_OK;
}

/* Ghi trang 201 = next_ctr, roi doc lai so khop. */
static int write_ctr_page(uint32_t next_ctr)
{
    uint8_t pg[SNVM_PLAIN_LEN];
    memset(pg, 0, sizeof(pg));
    memcpy(pg, "PBC1", 4);
    put_be32(&pg[4], SNVM_KEY_ID);
    put_be32(&pg[8], next_ctr);
    put_be32(&pg[12], snvm_crc32(pg, 12u));

    for (uint32_t t = 0; t < SNVM_TRIES; t++) {
        uint64_t c0 = read_csr(mcycle);
        uint16_t st = MSS_SYS_secure_nvm_write(MSS_SYS_SNVM_NON_AUTHEN_TEXT_REQUEST_CMD,
                                               (uint8_t)SNVM_CTR_PAGE, pg, s_dummy_usk, 0u);
        g_snvm.last_status = st;
        if (st == MSS_SYS_SUCCESS) {
            int rc = read_page((uint8_t)SNVM_CTR_PAGE);
            g_snvm.last_write_us = (uint32_t)((read_csr(mcycle) - c0) / CPU_MHZ);
            if (rc == SNVM_OK && memcmp(s_page, pg, 16u) == 0) {
                g_snvm.writes++;
                return SNVM_OK;
            }
            if (rc == SNVM_OK) {
                return SNVM_E_VERIFY;
            }
        }
        short_wait();
    }
    return SNVM_E_WRITE;
}

int snvm_ready(void)
{
    return (g_snvm.key_rc == SNVM_OK) && (g_snvm.ctr_rc == SNVM_OK);
}

int snvm_boot(void)
{
    memset(&g_snvm, 0, sizeof(g_snvm));
    g_snvm.key_rc = SNVM_E_NOT_READY;
    g_snvm.ctr_rc = SNVM_E_NOT_READY;

    MSS_SYS_select_service_mode(MSS_SYS_SERVICE_POLLING_MODE, NULL);

    /* 1. Trang khoa */
    int rc = read_page((uint8_t)SNVM_KEY_PAGE);
    if (rc == SNVM_OK) {
        rc = check_key_page();
    }
    wipe(s_page, sizeof(s_page));
    g_snvm.key_rc = rc;
    if (rc != SNVM_OK) {
        return rc;
    }

    /* 2. Trang ctr */
    rc = read_page((uint8_t)SNVM_CTR_PAGE);
    if (rc != SNVM_OK) {
        g_snvm.ctr_rc = rc;
        return rc;
    }
    uint32_t next;
    if (memcmp(s_page, "PBC1", 4) != 0) {
        next = 0u;                                   /* lan boot dau voi khoa nay */
        g_snvm.ctr_fresh = 1;
    } else if (snvm_crc32(s_page, 12u) != be32(&s_page[12])) {
        g_snvm.ctr_rc = SNVM_E_CTR_BAD;              /* hong: KHONG tu ve 0 */
        return SNVM_E_CTR_BAD;
    } else {
        uint32_t kid = be32(&s_page[4]);
        if (kid == SNVM_KEY_ID) {
            next = be32(&s_page[8]);
        } else if (kid < SNVM_KEY_ID) {
            next = 0u;                               /* khoa moi -> khong gian ctr moi */
            g_snvm.ctr_fresh = 1;
        } else {
            g_snvm.ctr_rc = SNVM_E_CTR_BAD;
            return SNVM_E_CTR_BAD;
        }
    }
    g_snvm.prev_next_ctr = next;

    /* 3. Dat truoc khoi dau tien: ghi trang 201 TRUOC khi dung */
    if (next > 0xFFFFFFFFu - SNVM_CTR_BLOCK) {
        g_snvm.ctr_rc = SNVM_E_CTR_FULL;
        return SNVM_E_CTR_FULL;
    }
    rc = write_ctr_page(next + SNVM_CTR_BLOCK);
    if (rc != SNVM_OK) {
        g_snvm.ctr_rc = rc;
        return rc;
    }
    g_snvm.base = next;
    g_snvm.reserved_end = next + SNVM_CTR_BLOCK;
    g_snvm.ctr_rc = SNVM_OK;
    return SNVM_OK;
}

int snvm_load_key(uint32_t k[8])
{
    if (!snvm_ready()) return SNVM_E_NOT_READY;
    int rc = read_page((uint8_t)SNVM_KEY_PAGE);
    if (rc == SNVM_OK) {
        rc = check_key_page();
    }
    if (rc == SNVM_OK) {
        for (uint32_t i = 0; i < 8u; i++) {
            k[i] = be32(&s_page[8u + 4u * i]);
        }
    }
    wipe(s_page, sizeof(s_page));
    return rc;
}

int snvm_extend(uint32_t cur_ctr)
{
    if (!snvm_ready()) return SNVM_E_NOT_READY;
    if (cur_ctr + SNVM_CTR_MARGIN < g_snvm.reserved_end) return SNVM_OK;
    if (g_snvm.reserved_end > 0xFFFFFFFFu - SNVM_CTR_BLOCK) return SNVM_E_CTR_FULL;
    uint32_t new_end = g_snvm.reserved_end + SNVM_CTR_BLOCK;
    int rc = write_ctr_page(new_end);
    if (rc == SNVM_OK) {
        g_snvm.reserved_end = new_end;
    }
    return rc;
}
