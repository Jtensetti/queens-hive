import Foundation
import Darwin

// Only the packaged host handles the network. The filename is never supplied by a page.
final class MediaDownload {
    private var child: Process?
    private var file: URL?
    var pending: Bool { child != nil }

    func cancel() {
        let task = child
        child = nil
        if let task, task.isRunning { task.terminate() }
        if let file { try? FileManager.default.removeItem(at:file) }
        file = nil
    }

    func start(page: String, url: String, mode: Policy, resources: URL,
               completion: @escaping (URL?) -> Void) {
        cancel()
        guard let data = try? JSONSerialization.data(withJSONObject:["page":page,"url":url,"mode":mode.rawValue]),
              data.count < 65536 else { completion(nil); return }
        var path = FileManager.default.temporaryDirectory.appendingPathComponent("QueensHive-XXXXXXXX.mp4").path.utf8CString
        let fd = path.withUnsafeMutableBufferPointer { mkstemps($0.baseAddress!,4) }
        guard fd >= 0 else { completion(nil); return }
        let output = FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        defer { try? output.close() }
        let target = URL(fileURLWithPath:path.withUnsafeBufferPointer { String(cString:$0.baseAddress!) })
        file = target
        let process = Process(), pipe = Pipe()
        process.executableURL = resources.appendingPathComponent("python/bin/python3.15")
        process.arguments = ["-E","-s","-B",resources.appendingPathComponent("host/media.py").path]
        process.standardOutput = output
        process.standardInput = pipe
        _ = fcntl(pipe.fileHandleForWriting.fileDescriptor,F_SETNOSIGPIPE,1)
        process.terminationHandler = { [weak self] task in
            DispatchQueue.main.async {
                guard let self, self.child === task else { return }
                self.child = nil
                if task.terminationStatus == 0 {
                    self.file = nil
                    completion(target)
                } else {
                    self.cancel()
                    completion(nil)
                }
            }
        }
        child = process
        do {
            try process.run()
        } catch {
            cancel()
            completion(nil)
            return
        }
        DispatchQueue.global(qos:.userInitiated).async {
            try? pipe.fileHandleForWriting.write(contentsOf:data)
            try? pipe.fileHandleForWriting.close()
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+40) { [weak self,weak process] in
            guard let self, let process, self.child === process else { return }
            self.cancel()
            completion(nil)
        }
    }
}
