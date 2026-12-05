/*******************************************************************************
 * audio_ring.c - Bo dem vong block .chau (xem audio_ring.h)
 * Khong phu thuoc FreeRTOS: bien dich va thu duoc tren PC.
 ******************************************************************************/
#include "inc/audio_ring.h"

#if defined(__riscv)
#define RING_FENCE()  __asm volatile ("fence rw, rw" ::: "memory")
#else
#define RING_FENCE()  __sync_synchronize()
#endif

typedef char ring_hdr_size_check[(sizeof(ring_hdr_t) == RING_HDR_SIZE) ? 1 : -1];
typedef char ring_slot_size_check[(sizeof(ring_slot_t) == RING_SLOT_SIZE) ? 1 : -1];

static volatile ring_hdr_t *hdr_of(void *base)
{
    return (volatile ring_hdr_t *)base;
}

static volatile ring_slot_t *slot_of(void *base, uint32_t i)
{
    return (volatile ring_slot_t *)((volatile uint8_t *)base + RING_HDR_SIZE)
           + (i & (RING_SLOTS - 1u));
}

void ring_init(void *base, uint32_t boot_id, uint32_t source, uint32_t shift,
               uint32_t key_id, uint32_t ctr_start, uint32_t fs_milli_hz)
{
    volatile ring_hdr_t *h = hdr_of(base);

    h->magic = 0u;                          /* Linux: "chua san sang" */
    RING_FENCE();
    for (uint32_t i = 0; i < RING_SLOTS; i++) {
        volatile ring_slot_t *s = slot_of(base, i);
        s->seq = 0u;
        s->len = 0u;
        s->rsv = 0u;
    }
    h->version     = RING_VERSION;
    h->n_slots     = RING_SLOTS;
    h->slot_size   = RING_SLOT_SIZE;
    h->write_idx   = 0u;
    h->boot_id     = boot_id;
    h->source      = source;
    h->shift       = shift;
    h->key_id      = key_id;
    h->ctr_start   = ctr_start;
    h->fs_milli_hz = fs_milli_hz;
    h->too_long    = 0u;
    for (uint32_t i = 0; i < 4u; i++) h->rsv[i] = 0u;
    RING_FENCE();
    h->magic = RING_MAGIC;
    RING_FENCE();
}

void ring_push(void *base, const uint8_t *blk, uint32_t len)
{
    volatile ring_hdr_t *h = hdr_of(base);
    if (len > RING_DATA_MAX) {
        h->too_long++;
        return;
    }
    uint32_t i = h->write_idx;
    volatile ring_slot_t *s = slot_of(base, i);

    s->seq = 0u;                            /* dang ghi */
    RING_FENCE();
    for (uint32_t k = 0; k < len; k++) {
        s->data[k] = blk[k];
    }
    s->len = (uint16_t)len;
    RING_FENCE();
    s->seq = i + 1u;                        /* ghi xong */
    RING_FENCE();
    h->write_idx = i + 1u;
}
