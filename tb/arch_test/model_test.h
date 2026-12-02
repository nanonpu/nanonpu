// nanonpu target macros for the official RISC-V architectural tests
// (riscv-arch-test 2.7.4). Every test #includes this before arch_test.h.
//
// The core has no CSRs or traps (RV32I only, PRD §3), so the trap handler
// stays off (rvtest_mtrap_routine is never defined) and the interrupt hooks
// are empty. Tests start at address 0 (tb/arch_test/link.ld) and finish by
// spinning on a jump-to-self, which tb/arch_test detects. The signature is
// everything between begin_signature and end_signature.

#ifndef _NANONPU_MODEL_TEST_H
#define _NANONPU_MODEL_TEST_H

#define RVMODEL_BOOT

#define RVMODEL_HALT                \
    nanonpu_halt:                   \
        j nanonpu_halt;

#define RVMODEL_DATA_BEGIN          \
    .align 4;                       \
    .global begin_signature;        \
    begin_signature:

#define RVMODEL_DATA_END            \
    .align 4;                       \
    .global end_signature;          \
    end_signature:

#define RVMODEL_IO_INIT
#define RVMODEL_IO_WRITE_STR(_R, _STR)
#define RVMODEL_IO_CHECK()
#define RVMODEL_IO_ASSERT_GPR_EQ(_S, _R, _I)
#define RVMODEL_IO_ASSERT_SFPR_EQ(_F, _R, _I)
#define RVMODEL_IO_ASSERT_DFPR_EQ(_D, _R, _I)

#define RVMODEL_SET_MSW_INT
#define RVMODEL_CLEAR_MSW_INT
#define RVMODEL_CLEAR_MTIMER_INT
#define RVMODEL_CLEAR_MEXT_INT

#endif
