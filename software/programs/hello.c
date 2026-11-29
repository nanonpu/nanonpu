/* hello.c — a small GCC-compiled C program for the integrated core.
 *
 * Built with startup.s + linker.ld + libgcc (RV32I has no mul/div, so GCC
 * calls libgcc's __mulsi3 / __udivsi3 / __umodsi3). It prints a greeting
 * and a few computed results over the UART; tb/core/test_core.py decodes
 * the UART pin and checks every line against Python. Ends with "DONE\n",
 * then returns to startup.s, which spins forever.
 */

#include <stdint.h>

#define UART_TXDATA (*(volatile uint32_t *)0x10000000u)
#define UART_STATUS (*(volatile uint32_t *)0x10000004u)
#define TX_BUSY     0x1u

static void putc_uart(char c)
{
    while (UART_STATUS & TX_BUSY)
        ;
    UART_TXDATA = (uint8_t)c;
}

static void puts_uart(const char *s)
{
    while (*s)
        putc_uart(*s++);
}

static void put_dec(uint32_t v)
{
    char buf[11];
    int i = 0;
    do {
        buf[i++] = (char)('0' + v % 10u);
        v /= 10u;
    } while (v);
    while (i)
        putc_uart(buf[--i]);
}

static void put_line(const char *label, int32_t v)
{
    puts_uart(label);
    putc_uart('=');
    if (v < 0) {
        putc_uart('-');
        put_dec((uint32_t)(-v));
    } else {
        put_dec((uint32_t)v);
    }
    putc_uart('\n');
}

static uint32_t fib(uint32_t n)
{
    uint32_t a = 0, b = 1;
    while (n--) {
        uint32_t t = a + b;
        a = b;
        b = t;
    }
    return a;
}

/* 4x4 int8 x int8 -> int32 matmul: the shape of work the NPU will take over. */
static const int8_t A[4][4] = {
    {  1,  -2,   3,  -4},
    {  5,   6,  -7,   8},
    { -9,  10,  11, -12},
    { 13, -14,  15,  16},
};
static const int8_t B[4][4] = {
    { 2,  0, -1,  3},
    {-3,  4,  5, -6},
    { 7, -8,  9, 10},
    {-11, 12, -13, 14},
};
static int32_t C[4][4];             /* .bss: must start zeroed by startup.s */

static int32_t matmul_trace_and_sum(int32_t *sum_out)
{
    int32_t sum = 0, trace = 0;
    for (int i = 0; i < 4; i++)
        for (int j = 0; j < 4; j++) {
            for (int k = 0; k < 4; k++)
                C[i][j] += A[i][k] * B[k][j];
            sum += C[i][j];
        }
    for (int i = 0; i < 4; i++)
        trace += C[i][i];
    *sum_out = sum;
    return trace;
}

static int32_t data[] = {42, -7, 19, 0, -100, 64, 3, 3, 88, -1};   /* .data */

static void insertion_sort(int32_t *v, int n)
{
    for (int i = 1; i < n; i++) {
        int32_t x = v[i];
        int j = i - 1;
        while (j >= 0 && v[j] > x) {
            v[j + 1] = v[j];
            j--;
        }
        v[j + 1] = x;
    }
}

int main(void)
{
    puts_uart("Hello from nanonpu\n");

    put_line("fib30", (int32_t)fib(30));

    int32_t sum;
    int32_t trace = matmul_trace_and_sum(&sum);
    put_line("mm_trace", trace);
    put_line("mm_sum", sum);

    int n = (int)(sizeof data / sizeof data[0]);
    insertion_sort(data, n);
    puts_uart("sorted");
    for (int i = 0; i < n; i++) {
        putc_uart(i ? ',' : '=');
        if (data[i] < 0) {
            putc_uart('-');
            put_dec((uint32_t)(-data[i]));
        } else {
            put_dec((uint32_t)data[i]);
        }
    }
    putc_uart('\n');

    put_line("div", (int32_t)(1000000007u / 97u));

    puts_uart("DONE\n");
    return 0;
}
