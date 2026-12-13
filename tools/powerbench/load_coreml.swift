// Core ML 持续推理负载：同一个模型，限定在 GPU 或 Neural Engine 上反复推理。
//   load_coreml <gpu|ane|cpu> <模型 .mlmodelc> <秒数> <工作量文件> [总次数]
// 每 0.25 秒把累计推理次数写进工作量文件；给了总次数时做完就停（秒数是上限）。
// 启动时打印 Core ML 打算把每一层放在哪种硬件上，用来确认负载真的落在预期的硬件上。
import CoreML
import Foundation

let args = CommandLine.arguments
guard args.count >= 5 else { FileHandle.standardError.write("用法: load_coreml gpu|ane|cpu 模型 秒数 工作量文件 [总次数]\n".data(using: .utf8)!); exit(2) }
let unit = args[1], url = URL(fileURLWithPath: args[2]), secs = Double(args[3])!, out = args[4]
let target = args.count > 5 ? Int(args[5])! : 0
let cfg = MLModelConfiguration()
cfg.computeUnits = ["gpu": .cpuAndGPU, "ane": .cpuAndNeuralEngine, "cpu": .cpuOnly][unit] ?? .cpuAndGPU

var placement: [String: Int] = [:]
let sem = DispatchSemaphore(value: 0)
Task {
    if let plan = try? await MLComputePlan.load(contentsOf: url, configuration: cfg), case .neuralNetwork(let nn) = plan.modelStructure {
        for layer in nn.layers {
            var dev = "unknown"
            if let u = plan.deviceUsage(for: layer) {
                switch u.preferred { case .cpu: dev = "cpu"; case .gpu: dev = "gpu"; case .neuralEngine: dev = "ane"; @unknown default: dev = "other" }
            }
            placement[dev, default: 0] += 1
        }
    }
    sem.signal()
}
sem.wait()

let model = try MLModel(contentsOf: url, configuration: cfg)
let desc = model.modelDescription.inputDescriptionsByName["input"]!.multiArrayConstraint!
let input = try MLMultiArray(shape: desc.shape, dataType: .float32)
// 输入按固定公式填（和 bench/coreml/run.swift 一样），两台机器算的是同一组数
let count = input.count
input.withUnsafeMutableBytes { raw, _ in
    let p = raw.bindMemory(to: Float32.self)
    for i in 0..<count { p[i] = Float32((i &* 2654435761) % 1000) / 1000.0 }
}
let provider = try MLDictionaryFeatureProvider(dictionary: ["input": input])
for _ in 0..<3 { _ = try model.prediction(from: provider) }      // 预热，不计数

func dump(_ n: Int) { try? "\(n)\n".write(toFile: out, atomically: true, encoding: .utf8) }
let t0 = Date(); var n = 0; var last = t0
while Date().timeIntervalSince(t0) < secs && (target == 0 || n < target) {
    _ = try model.prediction(from: provider); n += 1
    if Date().timeIntervalSince(last) > 0.25 { dump(n); last = Date() }
}
dump(n)
let placed = placement.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }.joined(separator: ",")
var ru = rusage(); getrusage(RUSAGE_SELF, &ru)
let cpuS = Double(ru.ru_utime.tv_sec + ru.ru_stime.tv_sec) + Double(ru.ru_utime.tv_usec + ru.ru_stime.tv_usec) / 1e6
// cpu_s 是本进程（提交 GPU 命令、等结果）一共用掉的 CPU 时间，含加载模型和预热
print("coreml unit=\(unit) inferences=\(n) seconds=\(String(format: "%.3f", Date().timeIntervalSince(t0))) cpu_s=\(String(format: "%.2f", cpuS)) layers=\(placed)")
