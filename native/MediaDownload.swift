import Foundation
import Darwin

// Only the packaged host handles the network. The filename is never supplied by a page.
final class MediaDownload {
    private var child: Process?
    private var file: URL?
    private var progressive: ProgressiveMovie?
    var pending: Bool { child != nil && progressive == nil }

    func cancel() {
        let task = child
        child = nil
        progressive = nil
        if let task, task.isRunning { task.terminate() }
        if let file { try? FileManager.default.removeItem(at:file) }
        file = nil
    }

    func start(page: String, control: MediaTarget?, source: BufferedVideo?, mode: Policy, resources: URL,
               completion: @escaping (URL?, ProgressiveMovie?) -> Void) {
        cancel()
        let url = control?.url ?? page
        let buffered: Data?
        if url.hasPrefix("blob:") {
            guard let control, let source, let site = Workspaces.site(page), source.matches(control,site:site)
                else { completion(nil,nil); return }
            buffered = source.data
        } else {
            guard url.lowercased().hasPrefix("https://") else { completion(nil,nil); return }
            buffered = nil
        }
        var path = FileManager.default.temporaryDirectory.appendingPathComponent("QueensHive-XXXXXXXX.mp4").path.utf8CString
        let fd = path.withUnsafeMutableBufferPointer { mkstemps($0.baseAddress!,4) }
        guard fd >= 0 else { completion(nil,nil); return }
        let output = FileHandle(fileDescriptor:fd,closeOnDealloc:true)
        defer { try? output.close() }
        let target = URL(fileURLWithPath:path.withUnsafeBufferPointer { String(cString:$0.baseAddress!) })
        file = target
        // A completed MediaSource is local. Never pass its identifier to the downloader.
        if let buffered {
            do {
                try output.write(contentsOf:buffered)
                try output.close()
                file = nil
                completion(target,nil)
            } catch {
                cancel()
                completion(nil,nil)
            }
            return
        }
        var job: [String:Any] = ["page":page,"url":url,"mode":mode.rawValue,"progressive":true]
        if control?.audioOnly == true { job["audio"] = true }
        guard let data = try? JSONSerialization.data(withJSONObject:job),
              data.count < 65536 else { cancel(); completion(nil,nil); return }
        let process = Process(), pipe = Pipe(), progress = Pipe()
        process.executableURL = resources.appendingPathComponent("python/bin/python3.15")
        process.arguments = ["-E","-s","-B",resources.appendingPathComponent("host/media.py").path]
        process.standardOutput = output
        process.standardError = progress
        process.standardInput = pipe
        _ = fcntl(pipe.fileHandleForWriting.fileDescriptor,F_SETNOSIGPIPE,1)
        process.terminationHandler = { [weak self] task in
            DispatchQueue.main.async {
                guard let self, self.child === task else { return }
                self.child = nil
                if let movie = self.progressive {
                    self.progressive = nil
                    movie.finish(success:task.terminationStatus == 0)
                } else if task.terminationStatus == 0 {
                    self.file = nil
                    completion(target,nil)
                } else {
                    self.cancel()
                    completion(nil,nil)
                }
            }
        }
        child = process
        do {
            try process.run()
        } catch {
            cancel()
            completion(nil,nil)
            return
        }
        DispatchQueue.global(qos:.userInitiated).async {
            try? pipe.fileHandleForWriting.write(contentsOf:data)
            try? pipe.fileHandleForWriting.close()
            // A record carries the declared length and the flushed prefix, in network order.
            let reader = progress.fileHandleForReading
            while true {
                let record = reader.readData(ofLength:8)
                guard record.count == 8 else { break }
                let length = record.prefix(4).reduce(0) { ($0 << 8) | Int($1) }
                let count = record.suffix(4).reduce(0) { ($0 << 8) | Int($1) }
                guard count >= 65536, count < length, length <= 32*1024*1024 else { continue }
                DispatchQueue.main.async { [weak self,weak process] in
                    guard let self, let process, self.child === process else { return }
                    if let movie = self.progressive {
                        movie.advance(to:count)
                    } else if let movie = ProgressiveMovie(file:target,length:length) {
                        self.file = nil
                        self.progressive = movie
                        movie.onCancel = { [weak self,weak process] in
                            if let process, self?.child === process { self?.cancel() }
                        }
                        movie.advance(to:count)
                        completion(target,movie)
                    }
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline:.now()+40) { [weak self,weak process] in
            guard let self, let process, self.child === process else { return }
            let movie = self.progressive
            self.cancel()
            if let movie { movie.finish(success:false) }
            else { completion(nil,nil) }
        }
    }
}
