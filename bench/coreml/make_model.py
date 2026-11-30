#!/usr/bin/env python3
"""不依赖 coremltools，手写 protobuf 生成一个 Core ML 神经网络模型（.mlmodel）。

模型是 8 层 3x3 卷积（64 通道）+ ReLU，输入 64x128x128，约 48 亿次乘加，权重随机。
字段编号来自 Core ML 的 Model.proto / NeuralNetwork.proto。
"""
import random
import struct
import sys

def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)

def key(field, wire): return varint((field << 3) | wire)
def f_varint(field, n): return key(field, 0) + varint(n)
def f_bytes(field, b): return key(field, 2) + varint(len(b)) + b
def f_str(field, s): return f_bytes(field, s.encode())
def f_packed_u64(field, xs): return f_bytes(field, b"".join(varint(x) for x in xs))
def f_packed_f32(field, xs): return f_bytes(field, struct.pack(f"<{len(xs)}f", *xs))

# 用法: make_model.py 输出文件 [通道数 边长 层数]
C = int(sys.argv[2]) if len(sys.argv) > 2 else 64
H = W = int(sys.argv[3]) if len(sys.argv) > 3 else 128
LAYERS = int(sys.argv[4]) if len(sys.argv) > 4 else 8
K = 3
FLOAT32 = 65568

def feature(name):
    array_type = f_packed_u64(1, [C, H, W]) + f_varint(2, FLOAT32)      # ArrayFeatureType{shape, dataType}
    return f_str(1, name) + f_bytes(3, f_bytes(5, array_type))          # FeatureDescription{name, type{multiArrayType}}

rnd = random.Random(1)
layers = b""
prev = "input"
for i in range(LAYERS):
    n = C * C * K * K
    scale = (2.0 / (C * K * K)) ** 0.5                                   # He 初始化，激活值不会爆掉或归零
    weights = [rnd.gauss(0, scale) for _ in range(n)]
    conv = (f_varint(1, C) + f_varint(2, C) + f_varint(10, 1)            # outputChannels, kernelChannels, nGroups
            + f_packed_u64(20, [K, K]) + f_packed_u64(30, [1, 1]) + f_packed_u64(40, [1, 1])
            + f_bytes(51, b"")                                           # same padding
            + f_varint(70, 0)                                            # hasBias = false
            + f_bytes(90, f_packed_f32(1, weights)))                     # weights{floatValue}
    mid = f"conv{i}"
    out = "output" if i == LAYERS - 1 else f"relu{i}"
    layers += f_bytes(1, f_str(1, mid) + f_str(2, prev) + f_str(3, mid) + f_bytes(100, conv))
    layers += f_bytes(1, f_str(1, out) + f_str(2, mid) + f_str(3, out) + f_bytes(130, f_bytes(10, b"")))   # activation{ReLU}
    prev = out

description = f_bytes(1, feature("input")) + f_bytes(10, feature("output"))
model = f_varint(1, 1) + f_bytes(2, description) + f_bytes(500, layers)   # specificationVersion, description, neuralNetwork
open(sys.argv[1] if len(sys.argv) > 1 else "convnet.mlmodel", "wb").write(model)
print(f"wrote {len(model) / 1e6:.1f} MB, {LAYERS} conv layers, {LAYERS * C * C * K * K * H * W / 1e9:.1f} G multiply-adds")
