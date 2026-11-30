// NEON 与 SME 的乘加吞吐对比。x0 = 迭代次数。
.text
// NEON：8 条互不依赖的 4 路单精度乘法为一组（128 位寄存器，每条 4 次乘法）
.globl _neon_fmul
.p2align 6
_neon_fmul:
    movi v0.4s, #1
    scvtf v0.4s, v0.4s
0:
.rept 512
    fmul v1.4s, v0.4s, v0.4s
    fmul v2.4s, v0.4s, v0.4s
    fmul v3.4s, v0.4s, v0.4s
    fmul v4.4s, v0.4s, v0.4s
    fmul v5.4s, v0.4s, v0.4s
    fmul v6.4s, v0.4s, v0.4s
    fmul v7.4s, v0.4s, v0.4s
    fmul v16.4s, v0.4s, v0.4s
.endr
    subs x0, x0, #1
    b.ne 0b
    ret

// NEON 乘加：8 个互不相干的累加器，每条 4 次乘加
.globl _neon_fmla
.p2align 6
_neon_fmla:
    movi v0.4s, #1
    scvtf v0.4s, v0.4s
0:
.rept 512
    fmla v1.4s, v0.4s, v0.4s
    fmla v2.4s, v0.4s, v0.4s
    fmla v3.4s, v0.4s, v0.4s
    fmla v4.4s, v0.4s, v0.4s
    fmla v5.4s, v0.4s, v0.4s
    fmla v6.4s, v0.4s, v0.4s
    fmla v7.4s, v0.4s, v0.4s
    fmla v16.4s, v0.4s, v0.4s
.endr
    subs x0, x0, #1
    b.ne 0b
    ret

// SME：单精度外积累加 FMOPA，轮流打到 4 个 ZA 分块上。
// 向量长 512 位时，一条指令把 16 个数 × 16 个数的外积（256 次乘加）累加进一个 16×16 的分块。
.globl _sme_fmopa
.p2align 6
_sme_fmopa:
    stp d8, d9, [sp, #-64]!        // 进出流模式会清掉向量寄存器，先存下被调用者保存的那几个
    stp d10, d11, [sp, #16]
    stp d12, d13, [sp, #32]
    stp d14, d15, [sp, #48]
    smstart
    ptrue p0.s
    fmov z0.s, #1.0
    fmov z1.s, #1.0
0:
.rept 512
    fmopa za0.s, p0/m, p0/m, z0.s, z1.s
    fmopa za1.s, p0/m, p0/m, z0.s, z1.s
    fmopa za2.s, p0/m, p0/m, z0.s, z1.s
    fmopa za3.s, p0/m, p0/m, z0.s, z1.s
.endr
    subs x0, x0, #1
    b.ne 0b
    smstop
    ldp d10, d11, [sp, #16]
    ldp d12, d13, [sp, #32]
    ldp d14, d15, [sp, #48]
    ldp d8, d9, [sp], #64
    ret
