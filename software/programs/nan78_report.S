/* Report the compiled demo export's return value and final int32 logits. */
    .section .text
    .globl main
    .option norvc
    .option norelax
main:
    la t0, validation_input
    la t1, g_input
    li t2, 784
copy_input:
    lbu t3, 0(t0)
    sb t3, 0(t1)
    addi t0, t0, 1
    addi t1, t1, 1
    addi t2, t2, -1
    bnez t2, copy_input

    call infer
    mv s0, a0
    lui s1, 0x10000
    lui t0, 0x10002
    lw a0, 4(t0)                 /* Last NPU status. */
    jal ra, uart_putbyte

    li s2, 4
send_prediction:
    mv a0, s0
    jal ra, uart_putbyte
    srli s0, s0, 8
    addi s2, s2, -1
    bnez s2, send_prediction

    la s0, g_fc2_acc
    addi s2, s0, 40
send_logits:
    lbu a0, 0(s0)
    jal ra, uart_putbyte
    addi s0, s0, 1
    bne s0, s2, send_logits
halt:
    j halt

uart_putbyte:
    lw t0, 4(s1)
    andi t0, t0, 1
    bnez t0, uart_putbyte
    sw a0, 0(s1)
    ret
