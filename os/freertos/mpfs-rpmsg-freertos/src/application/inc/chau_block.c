/*******************************************************************************
 * chau_block.c - Dung block .chau (xem chau_block.h va hop dong v1.0)
 ******************************************************************************/
#include "inc/chau_block.h"

/* Giai ma tu OUT_DATA (giong OD_* trong audio_crypt.h, de file nay tu dung duoc) */
#define W_CTR8(w)   ((uint8_t)(((w) >> 24) & 0xFFu))
#define W_GAP(w)    (((w) >> 23) & 1u)
#define W_VALID(w)  (((w) >> 22) & 1u)
#define W_IDX(w)    ((uint8_t)(((w) >> 16) & 0x3Fu))
#define W_C(w)      ((uint16_t)((w) & 0xFFFFu))

uint16_t chau_crc16(const uint8_t *p, uint32_t n)
{
    uint16_t crc = 0xFFFFu;
    while (n--) {
        crc ^= (uint16_t)((uint16_t)*p++ << 8);
        for (int i = 0; i < 8; i++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

static void put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void put32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);  p[3] = (uint8_t)v;
}

/* Dong goi va gui block dang mo (neu co mau). */
static void close_block(chau_builder_t *b)
{
    if (!b->open || b->count == 0u) {
        b->open = 0u;
        return;
    }
    uint8_t buf[CHAU_MAX_BLOCK_LEN];
    uint32_t n = CHAU_HDR_LEN;

    put16(&buf[0], (uint16_t)CHAU_SYNC);
    put32(&buf[2], b->ctr32);
    buf[6] = b->idx0;
    buf[7] = b->count;
    buf[8] = b->flags;
    buf[9] = 0u;
    put16(&buf[10], b->drop_before);
    for (uint32_t i = 0; i < b->count; i++, n += 2u) {
        put16(&buf[n], b->c[i]);
    }
    put16(&buf[n], chau_crc16(&buf[2], n - 2u));
    n += 2u;

    b->open = 0u;
    b->n_blocks++;
    b->n_bytes += n;
    if (b->sink) {
        b->sink(buf, n, b->user);
    }
}

void chau_init(chau_builder_t *b, uint32_t ctr_start, uint8_t test_source,
               uint32_t drop_now, chau_read_drop_fn read_drop,
               chau_sink_fn sink, void *user)
{
    uint8_t *p = (uint8_t *)b;
    for (uint32_t i = 0; i < sizeof(*b); i++) p[i] = 0u;

    b->sink        = sink;
    b->user        = user;
    b->read_drop   = read_drop;
    b->test_source = test_source ? 1u : 0u;
    b->ctr32       = ctr_start;
    b->next_idx    = -1;
    b->last_drop   = drop_now;
}

void chau_push_word(chau_builder_t *b, uint32_t w)
{
    if (!W_VALID(w)) {
        b->n_invalid++;
        return;
    }
    uint8_t c8  = W_CTR8(w);
    uint8_t idx = W_IDX(w);
    b->n_words++;

    /* (1) Theo doi ctr: ctr8 doi = phien moi -> dong block, ctr32 tien them */
    if (!b->have_ctr) {
        b->have_ctr = 1u;
        if (c8 != (uint8_t)b->ctr32) {          /* tu dau phai thuoc ctr da ghi */
            b->n_seq_err++;
            b->ctr32 += (uint8_t)(c8 - (uint8_t)b->ctr32);
        }
        b->ctr8 = c8;
    } else if (c8 != b->ctr8) {
        close_block(b);
        uint8_t step = (uint8_t)(c8 - b->ctr8);
        if (step != 1u || idx != 0u || b->next_idx != (int32_t)CHAU_MAX_SAMPLES) {
            b->n_seq_err++;
        }
        b->ctr32 += step;
        b->ctr8 = c8;
    } else if (b->next_idx >= 0 && (int32_t)idx != b->next_idx) {
        b->n_seq_err++;                          /* idx nhay trong cung phien */
        close_block(b);
    }

    /* (2) GAP: mau bi bo TRUOC ma hoa. Keystream lien mach, chi danh dau lo thoi gian. */
    if (W_GAP(w)) {
        close_block(b);
        uint32_t d = b->read_drop ? b->read_drop() : b->last_drop;
        uint32_t diff = d - b->last_drop;
        b->last_drop = d;
        b->pend_flags = CHAU_FLAG_GAP_BEFORE;
        b->pend_drop  = (diff > 0xFFFFu) ? 0xFFFFu : (uint16_t)diff;
        b->n_gaps++;
    }

    /* (3) Mo block moi neu can */
    if (!b->open) {
        b->open        = 1u;
        b->idx0        = idx;
        b->count       = 0u;
        b->flags       = (uint8_t)(b->pend_flags | (b->test_source ? CHAU_FLAG_TEST_SOURCE : 0u));
        b->drop_before = b->pend_drop;
        b->pend_flags  = 0u;
        b->pend_drop   = 0u;
    }

    b->c[b->count++] = W_C(w);
    b->next_idx = (int32_t)idx + 1;

    /* (4) Du 64 mau -> dong */
    if (b->count >= CHAU_MAX_SAMPLES) {
        close_block(b);
    }
}

void chau_flush(chau_builder_t *b)
{
    close_block(b);
}
