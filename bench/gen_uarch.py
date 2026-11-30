#!/usr/bin/env python3
"""生成 uarch_asm.S：每个测试都是一段手写的 arm64 循环，编译器碰不到，测的就是这些指令本身。"""
REGS = [9, 10, 11, 12, 13, 14, 15, 16]          # 调用者保存的临时寄存器，随便写
TP = {   # 吞吐测试：8 条互不依赖的同类指令为一组，重复 512 组。稳定后的 IPC 就是这类指令每周期能过几条
    "nop":   ["nop"] * 8,
    "add":   [f"add x{r}, x0, #1" for r in REGS],
    "mul":   [f"mul x{r}, x0, x0" for r in REGS],
    "load":  [f"ldr x{r}, [x0, #{8 * i}]" for i, r in enumerate(REGS)],
    "store": [f"str x0, [x0, #{8 * i}]" for i in range(8)],
    "fadd":  [f"fadd d{r}, d0, d0" for r in (1, 2, 3, 4, 5, 6, 7, 16)],
    "br_nt": ["cbz x0, 1f\n1:"] * 8,            # x0 是缓冲区地址，非零，永远不跳
    "br_t":  ["b 1f\n1:"] * 8,                  # 永远跳到下一条
}
WIN_N = list(range(8, 97, 8)) + list(range(112, 769, 16)) + [896, 1024, 1280, 1536, 2048, 2560, 3072, 4096]
FILL = {"nop": ["nop"] * 8, "add": TP["add"]}

out = ["// 由 gen_uarch.py 生成，不要手改", ".text"]
for name, group in TP.items():
    out += [f".globl _tp_{name}", ".p2align 6", f"_tp_{name}:    // x0=缓冲区, x1=迭代次数",
            "0:", ".rept 512", *group, ".endr", "subs x1, x1, #1", "b.ne 0b", "ret"]
# 乱序窗口测试：两条互不相干的追指针链，中间隔 N 条填充指令。
# 窗口装得下 N 条时两次 miss 重叠着等，一轮约等于一次 miss 的时间；装不下就得一前一后，变成两次。
for fname, group in FILL.items():
    for n in WIN_N:
        # 起点由调用方传入、终点传回去，这样每次调用都接着往前走，不会重复踩已经进了 cache 的节点
        out += [f".globl _win_{fname}_{n}", ".p2align 6",
                f"_win_{fname}_{n}:    // x0=链A, x1=链B, x2=迭代次数, x3=A 的起点, x4=B 的起点；返回 x0/x1=两条链的终点",
                "0:",
                "ldr x3, [x0, x3, lsl #3]", f".rept {n // 8}", *group, ".endr",
                "ldr x4, [x1, x4, lsl #3]", f".rept {n // 8}", *group, ".endr",
                "subs x2, x2, #1", "b.ne 0b", "mov x0, x3", "mov x1, x4", "ret"]
open("uarch_asm.S", "w").write("\n".join(out) + "\n")

decl = ["// 由 gen_uarch.py 生成"]
decl += [f"void tp_{n}(void *, uint64_t);" for n in TP]
decl += ["typedef struct { uint64_t a, b; } pos_t;"]
decl += [f"pos_t win_{f}_{n}(uint64_t *, uint64_t *, uint64_t, uint64_t, uint64_t);" for f in FILL for n in WIN_N]
decl += ["static const struct { const char *name; void (*fn)(void *, uint64_t); } TPS[] = {"
         + ", ".join(f'{{"{n}", tp_{n}}}' for n in TP) + "};"]
for f in FILL:
    decl += [f"static const struct {{ int n; pos_t (*fn)(uint64_t *, uint64_t *, uint64_t, uint64_t, uint64_t); }} WIN_{f.upper()}[] = {{"
             + ", ".join(f"{{{n}, win_{f}_{n}}}" for n in WIN_N) + "};"]
open("uarch_gen.h", "w").write("\n".join(decl) + "\n")
