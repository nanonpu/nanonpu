/* bus_stress.S — a memory-heavy CPU program for the CPU/NPU arbitration
 * test (NAN-69, tb/arbitration). It keeps main memory's data port as busy
 * as it can while the NPU runs a matrix multiply elsewhere in memory, so
 * the NPU is forced to wait (the CPU always wins, interface_spec.md §12).
 *
 * Memory it touches (the NPU's buffers sit at 0x8000 and above):
 *   BUF_A  0x6000..0x67FF   512 words, filled with a pattern
 *   BUF_B  0x6800..0x6FFF   copy of BUF_A, 4 loads then 4 stores at a time
 *   RESULT 0x5FF0           checksum of BUF_B, then 0x600D600D
 * Then it parks on a jump-to-self. tb/arbitration diffs its register trace
 * against pyref.py, so any load the arbiter corrupted would show up there.
 */

#define BUF_A  0x6000
#define BUF_B  0x6800
#define RESULT 0x5FF0
#define WORDS  512

    .section .text.start
    .global _start
_start:
    /* Fill: BUF_A[i] = (i << 16) ^ (i * 0x9E37), back-to-back stores. */
    li   s0, BUF_A
    li   s2, WORDS
    li   t1, 0              /* i */
    li   t3, 0x9E37
    li   t4, 0              /* i * 0x9E37, built by addition */
1:  slli t0, t1, 16
    xor  t0, t0, t4
    sw   t0, 0(s0)
    addi s0, s0, 4
    addi t1, t1, 1
    add  t4, t4, t3
    bne  t1, s2, 1b

    /* Copy BUF_A -> BUF_B: 4 loads then 4 stores, the densest pattern. */
    li   s0, BUF_A
    li   s1, BUF_B
    li   s3, BUF_B
2:  lw   t0, 0(s0)
    lw   t1, 4(s0)
    lw   t2, 8(s0)
    lw   t3, 12(s0)
    sw   t0, 0(s1)
    sw   t1, 4(s1)
    sw   t2, 8(s1)
    sw   t3, 12(s1)
    addi s0, s0, 16
    addi s1, s1, 16
    bne  s0, s3, 2b         /* BUF_A ends where BUF_B starts */

    /* Checksum BUF_B with byte and half loads mixed in. */
    li   s1, BUF_B
    li   s3, BUF_B + 4 * WORDS
    li   a0, 0
3:  lw   t0, 0(s1)
    lbu  t1, 1(s1)
    lh   t2, 2(s1)
    add  a0, a0, t0
    xor  a0, a0, t1
    add  a0, a0, t2
    addi s1, s1, 4
    bne  s1, s3, 3b

    li   t0, RESULT
    sw   a0, 0(t0)
    li   t1, 0x600D600D
    sw   t1, 4(t0)

done:
    j    done
