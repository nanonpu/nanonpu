// NAN-68 known-answer matrix multiply. See docs/interface_spec.md ?8.
    .equ NPU_BASE, 0x10002000
    .equ NPU_CTRL, 0x00
    .equ NPU_STATUS, 0x04
    .equ NPU_SRC_A, 0x08
    .equ NPU_SRC_B, 0x0c
    .equ NPU_DST, 0x10
    .equ NPU_M, 0x14
    .equ NPU_K, 0x18
    .equ NPU_N, 0x1c
    .equ NPU_DONE, 1
    .equ NPU_ERROR, 4
    .equ UART_BASE, 0x10000000

    .section .text.start
    .globl _start
    .option norvc
    .option norelax
_start:
    li s0, NPU_BASE
    la t0, matrix_a
    sw t0, NPU_SRC_A(s0)
    la t0, matrix_b
    sw t0, NPU_SRC_B(s0)
    la s1, matrix_c
    sw s1, NPU_DST(s0)
    li t0, 2
    sw t0, NPU_M(s0)
    sw t0, NPU_N(s0)
    li t0, 3
    sw t0, NPU_K(s0)
    li t0, 1
    sw t0, NPU_CTRL(s0)

    li s2, UART_BASE
    li t1, 10000
poll:
    lw t0, NPU_STATUS(s0)
    andi t2, t0, NPU_ERROR
    bnez t2, npu_error
    andi t2, t0, NPU_DONE
    bnez t2, success
    addi t1, t1, -1
    bnez t1, poll

    li a0, 2                      // NPU timed out
    j report_failure
npu_error:
    li a0, 1                      // NPU rejected the request
report_failure:
    jal ra, uart_putbyte
    j halt

success:
    li a0, 0
    jal ra, uart_putbyte
    addi s3, s1, 16
send_result:
    lbu a0, 0(s1)
    jal ra, uart_putbyte
    addi s1, s1, 1
    bne s1, s3, send_result
halt:
    j halt

uart_putbyte:
    lw t0, 4(s2)                  // UART_STATUS
    andi t0, t0, 1                // TX_BUSY
    bnez t0, uart_putbyte
    sw a0, 0(s2)                  // UART_TXDATA uses the low byte
    ret

    .section .rodata
matrix_a:
    .byte -128, 7, 3, 127, -3, 5
matrix_b:
    .byte 2, -4, -8, 6, 7, -9

    .section .bss
    .balign 4
matrix_c:
    .space 16
