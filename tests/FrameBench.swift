import Foundation

// Replay the same message in equal-sized pipe chunks, without JSON decoding.
// Build with swiftc -O native/Model.swift tests/FrameBench.swift -o .build/frames.
@main struct FrameBench {
    static func main() throws {
        let args = CommandLine.arguments
        var line = try Data(contentsOf:URL(fileURLWithPath:args[1]))
        if line.last == 10 { line.removeLast() }
        precondition(!line.contains(10) && line.count <= 32*1024*1024)
        let chunk = args.count > 2 ? Int(args[2])! : 4096
        let repetitions = args.count > 3 ? Int(args[3])! : 3
        precondition(chunk > 0 && repetitions > 0)
        let wire = line + Data([10])
        let pieces = stride(from:0,to:wire.count,by:chunk).map { Data(wire[$0..<min($0+chunk,wire.count)]) }
        print("bytes,chunk,round,reader,seconds")
        for round in 0..<repetitions {
            for legacy in [round%2 == 0,round%2 != 0] {
                var old = Data(), stream = PageFrames()
                var frames = [Data]()
                let start = ProcessInfo.processInfo.systemUptime
                for piece in pieces {
                    if legacy {
                        old.append(piece)
                        while let end = old.firstIndex(of:10) {
                            frames.append(Data(old[..<end]))
                            old.removeSubrange(...end)
                        }
                    } else {
                        frames += stream.append(piece)!
                    }
                }
                let seconds = ProcessInfo.processInfo.systemUptime - start
                precondition(frames == [line])
                print("\(line.count),\(chunk),\(round),\(legacy ? "legacy" : "incremental"),\(seconds)")
            }
        }
    }
}
