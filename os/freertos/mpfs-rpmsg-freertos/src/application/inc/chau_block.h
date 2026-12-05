/*******************************************************************************
 * chau_block.h - Dung block .chau tu cac tu OUT_DATA (hop dong FPGA <-> RTOS v1.0)
 *
 * Block (moi so nhieu byte la big-endian):
 *   off 0  2 B  sync        0xA55A
 *   off 2  4 B  ctr         ctr 32 bit cua phien
 *   off 6  1 B  idx0        idx cua mau dau trong block
 *   off 7  1 B  count       1..64
 *   off 8  1 B  flags       [0] GAP_BEFORE  [1] TEST_SOURCE
 *   off 9  1 B  reserved    0
 *   off 10 2 B  drop_before so mau bi bo ngay truoc block (bao hoa 0xFFFF)
 *   off 12 2*count C[]      ban ma
 *   cuoi   2 B  crc16       CRC-16/CCITT-FALSE tren byte 2 .. het C[]
 * Block day = 142 byte. Mot block = mot phien (khong vat qua 2 ctr).
 *
 * File nay KHONG phu thuoc FreeRTOS hay phan cung: bien dich va thu duoc tren PC.
 ******************************************************************************/
#ifndef CHAU_BLOCK_H_
#define CHAU_BLOCK_H_

#include <stdint.h>

#define CHAU_SYNC              0xA55Au
#define CHAU_HDR_LEN           12u
#define CHAU_MAX_SAMPLES       64u
#define CHAU_MAX_BLOCK_LEN     (CHAU_HDR_LEN + 2u * CHAU_MAX_SAMPLES + 2u)   /* 142 */

#define CHAU_FLAG_GAP_BEFORE   0x01u
#define CHAU_FLAG_TEST_SOURCE  0x02u

/* Nhan 1 block da dong goi xong (con tro chi song trong luc goi). */
typedef void (*chau_sink_fn)(const uint8_t *blk, uint32_t len, void *user);

/* Doc DROP_CNT cua FPGA (chi goi khi gap tu co GAP = 1). */
typedef uint32_t (*chau_read_drop_fn)(void);

typedef struct {
    /* Cau hinh */
    chau_sink_fn      sink;
    void             *user;
    chau_read_drop_fn read_drop;
    uint8_t           test_source;

    /* Theo doi ctr / idx */
    uint32_t ctr32;          /* ctr day du cua phien hien tai */
    uint8_t  ctr8;           /* 8 bit thap thay trong OUT_DATA */
    uint8_t  have_ctr;
    int32_t  next_idx;       /* idx mong doi cho tu ke tiep, -1 = chua biet */
    uint32_t last_drop;

    /* Block dang mo */
    uint8_t  open;
    uint8_t  idx0;
    uint8_t  count;
    uint8_t  flags;
    uint16_t drop_before;
    uint8_t  pend_flags;     /* co GAP cho block ke tiep */
    uint16_t pend_drop;
    uint16_t c[CHAU_MAX_SAMPLES];

    /* Thong ke */
    uint32_t n_words;        /* tu VALID da nhan */
    uint32_t n_invalid;      /* tu VALID = 0 (bo) */
    uint32_t n_blocks;
    uint32_t n_bytes;
    uint32_t n_gaps;
    uint32_t n_seq_err;      /* ctr/idx khong noi tiep (khong duoc xay ra) */
} chau_builder_t;

/* CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF, khong dao bit, xorout 0.
 * Kiem: "123456789" -> 0x29B1. */
uint16_t chau_crc16(const uint8_t *p, uint32_t n);

/* ctr_start = gia tri da ghi vao thanh ghi CTR. drop_now = DROP_CNT luc bat dau. */
void chau_init(chau_builder_t *b, uint32_t ctr_start, uint8_t test_source,
               uint32_t drop_now, chau_read_drop_fn read_drop,
               chau_sink_fn sink, void *user);

/* Day 1 tu 32 bit doc tu OUT_DATA. */
void chau_push_word(chau_builder_t *b, uint32_t w);

/* Dong block dang do (khi dung ghi am). */
void chau_flush(chau_builder_t *b);

#endif /* CHAU_BLOCK_H_ */
