// 由 gen_uarch.py 生成，不要手改
.text
.globl _tp_nop
.p2align 6
_tp_nop:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_add
.p2align 6
_tp_add:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_mul
.p2align 6
_tp_mul:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
mul x9, x0, x0
mul x10, x0, x0
mul x11, x0, x0
mul x12, x0, x0
mul x13, x0, x0
mul x14, x0, x0
mul x15, x0, x0
mul x16, x0, x0
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_load
.p2align 6
_tp_load:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
ldr x9, [x0, #0]
ldr x10, [x0, #8]
ldr x11, [x0, #16]
ldr x12, [x0, #24]
ldr x13, [x0, #32]
ldr x14, [x0, #40]
ldr x15, [x0, #48]
ldr x16, [x0, #56]
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_store
.p2align 6
_tp_store:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
str x0, [x0, #0]
str x0, [x0, #8]
str x0, [x0, #16]
str x0, [x0, #24]
str x0, [x0, #32]
str x0, [x0, #40]
str x0, [x0, #48]
str x0, [x0, #56]
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_fadd
.p2align 6
_tp_fadd:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
fadd d1, d0, d0
fadd d2, d0, d0
fadd d3, d0, d0
fadd d4, d0, d0
fadd d5, d0, d0
fadd d6, d0, d0
fadd d7, d0, d0
fadd d16, d0, d0
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_br_nt
.p2align 6
_tp_br_nt:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
cbz x0, 1f
1:
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _tp_br_t
.p2align 6
_tp_br_t:    // x0=缓冲区, x1=迭代次数
0:
.rept 512
b 1f
1:
b 1f
1:
b 1f
1:
b 1f
1:
b 1f
1:
b 1f
1:
b 1f
1:
b 1f
1:
.endr
subs x1, x1, #1
b.ne 0b
ret
.globl _win_nop_8
.p2align 6
_win_nop_8:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 1
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 1
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_16
.p2align 6
_win_nop_16:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 2
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 2
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_24
.p2align 6
_win_nop_24:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 3
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 3
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_32
.p2align 6
_win_nop_32:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 4
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 4
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_40
.p2align 6
_win_nop_40:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 5
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 5
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_48
.p2align 6
_win_nop_48:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 6
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 6
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_56
.p2align 6
_win_nop_56:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 7
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 7
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_64
.p2align 6
_win_nop_64:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 8
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 8
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_72
.p2align 6
_win_nop_72:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 9
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 9
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_80
.p2align 6
_win_nop_80:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 10
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 10
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_88
.p2align 6
_win_nop_88:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 11
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 11
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_96
.p2align 6
_win_nop_96:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 12
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 12
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_112
.p2align 6
_win_nop_112:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 14
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 14
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_128
.p2align 6
_win_nop_128:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 16
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 16
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_144
.p2align 6
_win_nop_144:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 18
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 18
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_160
.p2align 6
_win_nop_160:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 20
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 20
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_176
.p2align 6
_win_nop_176:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 22
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 22
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_192
.p2align 6
_win_nop_192:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 24
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 24
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_208
.p2align 6
_win_nop_208:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 26
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 26
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_224
.p2align 6
_win_nop_224:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 28
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 28
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_240
.p2align 6
_win_nop_240:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 30
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 30
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_256
.p2align 6
_win_nop_256:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 32
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 32
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_272
.p2align 6
_win_nop_272:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 34
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 34
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_288
.p2align 6
_win_nop_288:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 36
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 36
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_304
.p2align 6
_win_nop_304:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 38
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 38
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_320
.p2align 6
_win_nop_320:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 40
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 40
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_336
.p2align 6
_win_nop_336:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 42
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 42
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_352
.p2align 6
_win_nop_352:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 44
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 44
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_368
.p2align 6
_win_nop_368:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 46
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 46
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_384
.p2align 6
_win_nop_384:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 48
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 48
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_400
.p2align 6
_win_nop_400:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 50
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 50
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_416
.p2align 6
_win_nop_416:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 52
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 52
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_432
.p2align 6
_win_nop_432:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 54
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 54
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_448
.p2align 6
_win_nop_448:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 56
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 56
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_464
.p2align 6
_win_nop_464:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 58
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 58
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_480
.p2align 6
_win_nop_480:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 60
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 60
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_496
.p2align 6
_win_nop_496:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 62
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 62
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_512
.p2align 6
_win_nop_512:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 64
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 64
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_528
.p2align 6
_win_nop_528:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 66
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 66
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_544
.p2align 6
_win_nop_544:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 68
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 68
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_560
.p2align 6
_win_nop_560:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 70
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 70
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_576
.p2align 6
_win_nop_576:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 72
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 72
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_592
.p2align 6
_win_nop_592:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 74
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 74
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_608
.p2align 6
_win_nop_608:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 76
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 76
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_624
.p2align 6
_win_nop_624:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 78
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 78
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_640
.p2align 6
_win_nop_640:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 80
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 80
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_656
.p2align 6
_win_nop_656:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 82
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 82
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_672
.p2align 6
_win_nop_672:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 84
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 84
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_688
.p2align 6
_win_nop_688:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 86
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 86
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_704
.p2align 6
_win_nop_704:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 88
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 88
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_720
.p2align 6
_win_nop_720:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 90
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 90
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_736
.p2align 6
_win_nop_736:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 92
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 92
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_752
.p2align 6
_win_nop_752:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 94
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 94
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_768
.p2align 6
_win_nop_768:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 96
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 96
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_896
.p2align 6
_win_nop_896:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 112
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 112
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_1024
.p2align 6
_win_nop_1024:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 128
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 128
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_1280
.p2align 6
_win_nop_1280:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 160
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 160
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_1536
.p2align 6
_win_nop_1536:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 192
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 192
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_2048
.p2align 6
_win_nop_2048:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 256
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 256
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_2560
.p2align 6
_win_nop_2560:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 320
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 320
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_3072
.p2align 6
_win_nop_3072:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 384
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 384
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_nop_4096
.p2align 6
_win_nop_4096:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 512
nop
nop
nop
nop
nop
nop
nop
nop
.endr
ldr x4, [x1, x4, lsl #3]
.rept 512
nop
nop
nop
nop
nop
nop
nop
nop
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_8
.p2align 6
_win_add_8:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 1
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 1
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_16
.p2align 6
_win_add_16:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 2
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 2
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_24
.p2align 6
_win_add_24:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 3
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 3
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_32
.p2align 6
_win_add_32:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 4
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 4
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_40
.p2align 6
_win_add_40:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 5
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 5
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_48
.p2align 6
_win_add_48:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 6
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 6
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_56
.p2align 6
_win_add_56:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 7
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 7
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_64
.p2align 6
_win_add_64:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 8
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 8
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_72
.p2align 6
_win_add_72:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 9
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 9
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_80
.p2align 6
_win_add_80:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 10
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 10
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_88
.p2align 6
_win_add_88:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 11
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 11
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_96
.p2align 6
_win_add_96:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 12
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 12
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_112
.p2align 6
_win_add_112:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 14
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 14
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_128
.p2align 6
_win_add_128:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 16
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 16
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_144
.p2align 6
_win_add_144:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 18
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 18
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_160
.p2align 6
_win_add_160:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 20
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 20
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_176
.p2align 6
_win_add_176:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 22
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 22
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_192
.p2align 6
_win_add_192:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 24
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 24
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_208
.p2align 6
_win_add_208:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 26
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 26
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_224
.p2align 6
_win_add_224:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 28
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 28
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_240
.p2align 6
_win_add_240:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 30
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 30
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_256
.p2align 6
_win_add_256:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 32
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 32
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_272
.p2align 6
_win_add_272:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 34
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 34
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_288
.p2align 6
_win_add_288:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 36
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 36
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_304
.p2align 6
_win_add_304:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 38
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 38
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_320
.p2align 6
_win_add_320:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 40
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 40
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_336
.p2align 6
_win_add_336:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 42
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 42
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_352
.p2align 6
_win_add_352:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 44
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 44
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_368
.p2align 6
_win_add_368:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 46
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 46
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_384
.p2align 6
_win_add_384:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 48
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 48
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_400
.p2align 6
_win_add_400:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 50
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 50
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_416
.p2align 6
_win_add_416:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 52
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 52
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_432
.p2align 6
_win_add_432:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 54
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 54
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_448
.p2align 6
_win_add_448:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 56
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 56
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_464
.p2align 6
_win_add_464:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 58
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 58
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_480
.p2align 6
_win_add_480:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 60
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 60
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_496
.p2align 6
_win_add_496:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 62
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 62
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_512
.p2align 6
_win_add_512:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 64
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 64
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_528
.p2align 6
_win_add_528:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 66
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 66
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_544
.p2align 6
_win_add_544:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 68
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 68
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_560
.p2align 6
_win_add_560:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 70
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 70
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_576
.p2align 6
_win_add_576:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 72
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 72
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_592
.p2align 6
_win_add_592:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 74
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 74
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_608
.p2align 6
_win_add_608:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 76
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 76
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_624
.p2align 6
_win_add_624:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 78
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 78
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_640
.p2align 6
_win_add_640:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 80
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 80
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_656
.p2align 6
_win_add_656:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 82
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 82
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_672
.p2align 6
_win_add_672:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 84
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 84
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_688
.p2align 6
_win_add_688:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 86
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 86
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_704
.p2align 6
_win_add_704:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 88
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 88
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_720
.p2align 6
_win_add_720:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 90
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 90
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_736
.p2align 6
_win_add_736:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 92
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 92
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_752
.p2align 6
_win_add_752:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 94
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 94
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_768
.p2align 6
_win_add_768:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 96
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 96
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_896
.p2align 6
_win_add_896:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 112
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 112
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_1024
.p2align 6
_win_add_1024:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 128
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 128
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_1280
.p2align 6
_win_add_1280:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 160
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 160
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_1536
.p2align 6
_win_add_1536:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 192
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 192
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_2048
.p2align 6
_win_add_2048:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 256
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 256
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_2560
.p2align 6
_win_add_2560:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 320
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 320
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_3072
.p2align 6
_win_add_3072:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 384
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 384
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
.globl _win_add_4096
.p2align 6
_win_add_4096:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点
0:
ldr x3, [x0, x3, lsl #3]
.rept 512
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
ldr x4, [x1, x4, lsl #3]
.rept 512
add x9, x0, #1
add x10, x0, #1
add x11, x0, #1
add x12, x0, #1
add x13, x0, #1
add x14, x0, #1
add x15, x0, #1
add x16, x0, #1
.endr
subs x2, x2, #1
b.ne 0b
mov x0, x3
mov x1, x4
ret
