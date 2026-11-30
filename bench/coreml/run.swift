// 同一个 Core ML 模型，分别限定只用 CPU、CPU+GPU、CPU+Neural Engine 来跑，比较单次推理耗时和进程占用的 CPU 时间。
//   swiftc -O -o run run.swift && ./run convnet.mlmodelc
import CoreML
import Foundation

func cpuSeconds() -> Double {
    var u = rusage()
    getrusage(RUSAGE_SELF, &u)
    return Double(u.ru_utime.tv_sec + u.ru_stime.tv_sec) + Double(u.ru_utime.tv_usec + u.ru_stime.tv_usec) / 1e6
}

let url = URL(fileURLWithPath: CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "convnet.mlmodelc")
let units: [(String, MLComputeUnits)] = [("cpu", .cpuOnly), ("gpu", .cpuAndGPU), ("ane", .cpuAndNeuralEngine), ("all", .all)]
var results: [[String: Any]] = []

for (name, cu) in units {
    let cfg = MLModelConfiguration()
    cfg.computeUnits = cu
    let t0 = Date()
    let model = try MLModel(contentsOf: url, configuration: cfg)
    let loadS = Date().timeIntervalSince(t0)

    // 问 Core ML 每一层打算放在哪种硬件上（macOS 14.4 起提供）
    var placement: [String: Int] = [:]
    let sem = DispatchSemaphore(value: 0)
    Task {
        if let plan = try? await MLComputePlan.load(contentsOf: url, configuration: cfg),
           case .neuralNetwork(let nn) = plan.modelStructure {
            for layer in nn.layers {
                var dev = "unknown"
                if let usage = plan.deviceUsage(for: layer) {
                    switch usage.preferred {
                    case .cpu: dev = "cpu"
                    case .gpu: dev = "gpu"
                    case .neuralEngine: dev = "ane"
                    @unknown default: dev = "other"
                    }
                }
                placement[dev, default: 0] += 1
            }
        }
        sem.signal()
    }
    sem.wait()

    let desc = model.modelDescription.inputDescriptionsByName["input"]!.multiArrayConstraint!
    let input = try MLMultiArray(shape: desc.shape, dataType: .float32)
    let n = input.count
    input.withUnsafeMutableBytes { raw, _ in
        let p = raw.bindMemory(to: Float32.self)
        for i in 0..<n { p[i] = Float32((i &* 2654435761) % 1000) / 1000.0 }
    }
    let provider = try MLDictionaryFeatureProvider(dictionary: ["input": input])
    for _ in 0..<5 { _ = try model.prediction(from: provider) }           // 预热

    let iters = 60
    var times: [Double] = []
    var checksum: Float = 0
    let c0 = cpuSeconds(), w0 = Date()
    for _ in 0..<iters {
        let t = Date()
        let out = try model.prediction(from: provider)
        times.append(Date().timeIntervalSince(t) * 1000)
        if let arr = out.featureValue(for: "output")?.multiArrayValue { checksum = arr[0].floatValue + arr[arr.count / 2].floatValue }
    }
    let wall = Date().timeIntervalSince(w0), cpu = cpuSeconds() - c0
    times.sort()
    results.append(["units": name, "load_s": loadS, "median_ms": times[iters / 2], "min_ms": times[0],
                    "cpu_ms_per_inference": cpu / Double(iters) * 1000, "cpu_cores_used": cpu / wall,
                    "placement": placement, "checksum": checksum])
}
let data = try JSONSerialization.data(withJSONObject: results, options: [.prettyPrinted, .sortedKeys])
print(String(data: data, encoding: .utf8)!)
