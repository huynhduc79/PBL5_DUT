/*******************************************************************************
 * audio_ring.h - Bo dem vong block .chau trong DDR: FreeRTOS (ghi) -> Linux (doc)
 *
 * Dat o 0x91F0_1000, trong vung 8 MB "no-map" danh cho FreeRTOS (xem audio_shm.h).
 * Mot nguoi ghi (U54_1), mot nguoi doc (Linux, mmap /dev/mem, CHI DOC).
 * Linux khong ghi gi vao day, nen FreeRTOS khong bao gio phai cho: neu Linux
 * cham qua 4096 block (~16,8 s) thi block cu bi ghi de; Linux tu phat hien
 * qua 'seq' va bo giai ma se advance() keystream nhu "mat block sau ma hoa".
 *
 * Bo cuc (little-endian, moi truong 32 bit tru khi ghi khac):
 *   0x000  ring_hdr_t  (64 B)
 *   0x040  ring_slot_t[RING_SLOTS]  (moi o 160 B)
 * Tong: 64 + 4096 * 160 = 655 424 B (0x91F0_1000 .. 0x91F9_1040).
 *
 * Giao thuc ghi 1 block vao o (i mod RING_SLOTS):
 *   seq = 0 -> fence -> chep data, len -> fence -> seq = i + 1 -> write_idx = i + 1
 * Linux doc o e khi write_idx > e va seq == e + 1; doc lai seq sau khi chep,
 * khac thi coi nhu mat. CRC16 cua block la lop kiem tra cuoi cung.
 ******************************************************************************/
#ifndef AUDIO_RING_H_
#define AUDIO_RING_H_

#include <stdint.h>

#define RING_ADDR         0x91F01000UL
#define RING_MAGIC        0x474E4952u     /* "RING" khi doc little-endian */
#define RING_VERSION      1u
#define RING_HDR_SIZE     64u
#define RING_SLOTS        4096u           /* luy thua cua 2 */
#define RING_SLOT_SIZE    160u
#define RING_DATA_MAX     152u            /* block day = 142 B */
#define RING_TOTAL_SIZE   (RING_HDR_SIZE + RING_SLOTS * RING_SLOT_SIZE)

typedef struct {
    uint32_t magic;        /* 0x00 RING_MAGIC (ghi cuoi cung khi khoi tao)        */
    uint32_t version;      /* 0x04                                                 */
    uint32_t n_slots;      /* 0x08                                                 */
    uint32_t slot_size;    /* 0x0C                                                 */
    uint32_t write_idx;    /* 0x10 tong so block da ghi (tang dan, quay vong 2^32) */
    uint32_t boot_id;      /* 0x14 doi moi lan FreeRTOS khoi dong lai luong       */
    uint32_t source;       /* 0x18 0 MIC / 1 RAMP / 2 SINE (cho header .chau)      */
    uint32_t shift;        /* 0x1C SHIFT dang dung                                 */
    uint32_t key_id;       /* 0x20 so thu tu khoa (0 = khoa thu)                   */
    uint32_t ctr_start;    /* 0x24 ctr da ghi vao FPGA khi bat luong               */
    uint32_t fs_milli_hz;  /* 0x28 15 625 000                                      */
    uint32_t too_long;     /* 0x2C so block bi bo vi dai qua RING_DATA_MAX (= 0)  */
    uint32_t rsv[4];       /* 0x30                                                 */
} ring_hdr_t;

typedef struct {
    uint32_t seq;                    /* chi so block + 1; 0 = dang ghi / trong */
    uint16_t len;                    /* do dai block (<= 142)                  */
    uint16_t rsv;
    uint8_t  data[RING_DATA_MAX];
} ring_slot_t;

/* Khoi tao (xoa seq moi o, dien header, ghi magic sau cung). */
void ring_init(void *base, uint32_t boot_id, uint32_t source, uint32_t shift,
               uint32_t key_id, uint32_t ctr_start, uint32_t fs_milli_hz);

/* Day 1 block .chau vao vong. Khong bao gio cho. */
void ring_push(void *base, const uint8_t *blk, uint32_t len);

#endif /* AUDIO_RING_H_ */
