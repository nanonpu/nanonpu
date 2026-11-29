/* rv32i_selftest.S — runs every RV32I instruction once (more for the
 * tricky ones) and stores each result as one word in a signature area at
 * SIG_BASE, in order. It does not grade itself: tb/core/test_core.py
 * recomputes every entry in Python and compares the whole signature, so a
 * broken branch can't make the program report its own pass.
 *
 * Fixed addresses (inside the 64 KiB RAM, well above the code):
 *   SIG_BASE  = 0x8000  signature, one word per check, ends with END_MARK
 *   SCRATCH   = 0x9000  load/store scratch word
 * After the signature it prints "OK\n" on the UART and spins at `done`.
 *
 * Build: software/programs/Makefile (no startup.s, this is bare metal).
 */

#define SIG(r)   sw r, 0(s0); addi s0, s0, 4
#define END_MARK 0x600D600D

/* Record 1 if the branch was taken, 0 if it fell through. */
#define BR(op, x, y)  li t0, 1; op x, y, 1f; li t0, 0; 1: SIG(t0)

#define UART_TXDATA 0x10000000
#define UART_STATUS 0x10000004
#define CYCLE_LO    0x10001000

    .section .text.start
    .global _start
_start:
    li   s0, 0x8000                 /* signature pointer          */
    li   s1, 0x9000                 /* scratch base               */
    li   a0, 0x12345678
    li   a1, -128                   /* 0xFFFFFF80                 */
    li   a2, 5
    li   a3, 37                     /* shifts use only [4:0] = 5  */

    /* ---- R-type ------------------------------------------------- */
    add  t1, a0, a1;  SIG(t1)       /* 1  */
    sub  t1, a0, a1;  SIG(t1)       /* 2  */
    sll  t1, a0, a2;  SIG(t1)       /* 3  */
    slt  t1, a1, a0;  SIG(t1)       /* 4  */
    slt  t1, a0, a1;  SIG(t1)       /* 5  */
    sltu t1, a1, a0;  SIG(t1)       /* 6  */
    sltu t1, a0, a1;  SIG(t1)       /* 7  */
    xor  t1, a0, a1;  SIG(t1)       /* 8  */
    srl  t1, a1, a2;  SIG(t1)       /* 9  */
    sra  t1, a1, a2;  SIG(t1)       /* 10 */
    or   t1, a0, a1;  SIG(t1)       /* 11 */
    and  t1, a0, a1;  SIG(t1)       /* 12 */
    sll  t1, a0, a3;  SIG(t1)       /* 13 */

    /* ---- I-type ALU --------------------------------------------- */
    addi  t1, a0, -1;     SIG(t1)   /* 14 */
    slti  t1, a1, -127;   SIG(t1)   /* 15 */
    sltiu t1, a1, -1;     SIG(t1)   /* 16 */
    sltiu t1, a0, 5;      SIG(t1)   /* 17 */
    xori  t1, a0, -1;     SIG(t1)   /* 18 */
    ori   t1, a0, 0x0F0;  SIG(t1)   /* 19 */
    andi  t1, a0, 0x7F0;  SIG(t1)   /* 20 */
    slli  t1, a0, 4;      SIG(t1)   /* 21 */
    srli  t1, a1, 4;      SIG(t1)   /* 22 */
    srai  t1, a1, 4;      SIG(t1)   /* 23 */

    /* ---- U-type -------------------------------------------------- */
    lui   t1, 0xABCDE;    SIG(t1)   /* 24 */
    auipc t1, 0x1                   /* t1 = P + 0x1000            */
    auipc t2, 0                     /* t2 = P + 4                 */
    sub   t1, t1, t2;     SIG(t1)   /* 25: 0xFFC                  */

    /* ---- Loads / stores ------------------------------------------ */
    li   t0, 0xF1E2D3C4
    sw   t0, 0(s1)
    lw   t1, 0(s1);   SIG(t1)       /* 26 */
    lb   t1, 0(s1);   SIG(t1)       /* 27 */
    lbu  t1, 0(s1);   SIG(t1)       /* 28 */
    lb   t1, 1(s1);   SIG(t1)       /* 29 */
    lbu  t1, 3(s1);   SIG(t1)       /* 30 */
    lh   t1, 0(s1);   SIG(t1)       /* 31 */
    lhu  t1, 2(s1);   SIG(t1)       /* 32 */
    lh   t1, 2(s1);   SIG(t1)       /* 33 */
    sb   a0, 1(s1)                  /* byte 1 <- 0x78             */
    lw   t1, 0(s1);   SIG(t1)       /* 34 */
    sh   a1, 2(s1)                  /* half 1 <- 0xFF80           */
    lw   t1, 0(s1);   SIG(t1)       /* 35 */
    addi t2, s1, 8
    sw   a0, -4(t2)                 /* negative offset            */
    lw   t1, 4(s1);   SIG(t1)       /* 36 */

    /* ---- Branches: 1 = taken, 0 = fell through ------------------- */
    BR(beq,  a0, a0)                /* 37 */
    BR(beq,  a0, a1)                /* 38 */
    BR(bne,  a0, a1)                /* 39 */
    BR(bne,  a0, a0)                /* 40 */
    BR(blt,  a1, a0)                /* 41 */
    BR(blt,  a0, a1)                /* 42 */
    BR(bge,  a0, a1)                /* 43 */
    BR(bge,  a1, a0)                /* 44 */
    BR(bge,  a2, a2)                /* 45 */
    BR(bltu, a0, a1)                /* 46 */
    BR(bltu, a1, a0)                /* 47 */
    BR(bgeu, a1, a0)                /* 48 */
    BR(bgeu, a0, a1)                /* 49 */

    li   t0, 5                      /* backward branch loop       */
    li   t1, 0
2:  addi t1, t1, 3
    addi t0, t0, -1
    bnez t0, 2b
    SIG(t1)                         /* 50: 15                     */

    /* ---- Jumps --------------------------------------------------- */
    li    t3, 0
    auipc t2, 0                     /* P                          */
    jal   t1, 3f                    /* P+4, link = P+8            */
    li    t3, 1                     /* skipped                    */
3:  sub   t1, t1, t2;  SIG(t1)      /* 51: 8                      */
    SIG(t3)                         /* 52: 0                      */

    li    t3, 0
    auipc t2, 0                     /* P                          */
    jalr  t1, 13(t2)                /* P+4: target (P+13)&~1=P+12 */
    li    t3, 1                     /* P+8: skipped               */
    sub   t1, t1, t2;  SIG(t1)      /* P+12 -> 53: 8              */
    SIG(t3)                         /* 54: 0                      */

    li   a4, 21
    call double_a4                  /* jal ra / ret = jalr        */
    SIG(a4)                         /* 55: 42                     */

    /* ---- x0, fence, MMIO ----------------------------------------- */
    addi x0, x0, 5
    lui  x0, 0x12345
    SIG(x0)                         /* 56: 0                      */
    fence                           /* no-op in this core         */

    li   t2, CYCLE_LO
    lw   t0, 0(t2)
    nop
    nop
    lw   t1, 0(t2)
    sub  t1, t1, t0;   SIG(t1)      /* 57: 3 cycles between loads */

    li   t0, END_MARK
    SIG(t0)                         /* 58 */

    /* ---- "OK\n" over the UART, polling tx_busy before each byte -- */
    li   t2, UART_TXDATA
    li   t4, UART_STATUS
    la   t5, msg
4:  lbu  t0, 0(t5)
    beqz t0, done
5:  lw   t1, 0(t4)
    andi t1, t1, 1
    bnez t1, 5b
    sw   t0, 0(t2)
    addi t5, t5, 1
    j    4b

done:
    j    done

double_a4:
    add  a4, a4, a4
    ret

    .section .rodata
msg:
    .asciz "OK\n"
