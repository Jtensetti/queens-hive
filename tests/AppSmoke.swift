import AppKit
import AVFoundation
import CryptoKit
import ScreenCaptureKit

// Review the exact neutral MP4 bytes independently, never a link or a title.
private enum MediaProof {
    static func approved(_ data: Data, by list: String) -> Bool {
        let digest = SHA256.hash(data:data).map { String(format:"%02x",$0) }.joined()
        return list.split(separator:",").contains { $0 == digest }
    }

    @MainActor static func reviewed(_ item: AVPlayerItem) -> Bool {
        guard let list = ProcessInfo.processInfo.environment["QH_REVIEWED_MEDIA_SHA256"], !list.isEmpty,
              let asset = item.asset as? AVURLAsset,
              let url = asset.url.isFileURL ? asset.url : (NSApp.delegate as? Browser)?.completedMovie(for:item),
              LocalMovie.temporaryFile(url),
              let data = try? Data(contentsOf:url,options:.mappedIfSafe) else { return false }
        return approved(data,by:list)
    }

    // Sample the middle of the picture, well away from the controls and clock.
    static func samples(_ frame: CGImage) -> [UInt8]? {
        let w = CGFloat(frame.width), h = CGFloat(frame.height)
        guard w >= 440, h >= 440,
              let crop = frame.cropping(to:CGRect(x:w/4,y:h/4,width:w/2,height:h/2)) else { return nil }
        var pixels = [UInt8](repeating:0,count:16*12)
        pixels.withUnsafeMutableBytes { bytes in
            let context = CGContext(data:bytes.baseAddress, width:16, height:12, bitsPerComponent:8,
                                    bytesPerRow:16, space:CGColorSpaceCreateDeviceGray(), bitmapInfo:0)
            context?.draw(crop,in:CGRect(x:0,y:0,width:16,height:12))
        }
        guard Int(pixels.max()!) - Int(pixels.min()!) > 8 else { return nil }
        return pixels
    }

    static func moved(_ a: [UInt8], _ b: [UInt8]) -> Bool {
        zip(a,b).filter { abs(Int($0.0)-Int($0.1)) >= 3 }.count > 2
    }
}

// Drive the real application run loop. Rendering and navigation complete asynchronously.
final class Probe {
    private var step = ProcessInfo.processInfo.environment["QH_SMOKE_LIVE"] == "1" ? -6 : 0
    private var entered = false
    private var savedResults = ""
    private var savedResultsY: CGFloat = 0
    private var expectedHit = ""
    private var scrollRequests = [Double]()
    private var deadline = Date().addingTimeInterval(30)
    private enum MovieStep { case playing, capturing, paused, done }
    private var movieStep = MovieStep.playing
    private let firstCard = ProcessInfo.processInfo.environment["QH_MEDIA_FIRST"] == "1"
    private let watch = ProcessInfo.processInfo.environment["QH_MEDIA_WATCH"] == "1"
    private var watchAddress = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
    private var watchTime: Double?
    private weak var watchItem: AVPlayerItem?
    private var watchViaCard = false
    private var missingPlayer = false
    private var watchProof = false
    private var watchAudio = false
    private lazy var localTransport = VideoPlayerController()

    init() {
        if firstCard { step = 200 }
        else if watch { step = 99 }
    }

    // The borderless fullscreen child contains only QH's video and transport.
    // Never capture the parent and attempt to crop the page out afterwards.
    @MainActor private func watchPNG(_ panel: NSWindow, surface: NSView, layer: AVPlayerLayer,
                                     item: AVPlayerItem, canvas: Canvas) async throws -> Data? {
        guard #available(macOS 14.4, *), MediaProof.reviewed(item) else { return nil }
        return try await movingPNG(panel,surface:surface,layer:layer,item:item) {
            guard let browser = NSApp.delegate as? Browser, browser.isGuest,
                  let page = browser.settledPage, page.address == self.watchAddress, page.refusal == nil,
                  !self.hasAccessPrompt(canvas.accessibilityValue() as? String ?? "") else { return false }
            return panel.parent === canvas.window
        }
    }

    @available(macOS 14.4, *)
    @MainActor private func movingPNG(_ panel: NSWindow, surface: NSView, layer: AVPlayerLayer,
                                      item: AVPlayerItem, authorized: @MainActor () -> Bool) async throws -> Data? {
        @MainActor func valid() -> Bool {
            guard authorized(), panel.isVisible, !panel.styleMask.contains(.titled),
                  panel.contentView === surface, surface.window === panel, surface.frame.size == panel.frame.size,
                  surface.subviews.contains(where: { $0.layer === layer && !$0.isHiddenOrHasHiddenAncestor }),
                  layer.player?.currentItem === item, layer.isReadyForDisplay, layer.player?.timeControlStatus == .playing
                  else { return false }
            return descendants(surface).contains { $0.toolTip == "Pausa" && !$0.isHiddenOrHasHiddenAncestor }
        }
        let content = try await SCShareableContent.currentProcess
        guard valid(), let window = content.windows.first(where: { $0.windowID == CGWindowID(panel.windowNumber) })
              else { return nil }
        let filter = SCContentFilter(desktopIndependentWindow:window)
        let config = SCStreamConfiguration()
        config.width = Int(window.frame.width)
        config.height = Int(window.frame.height)
        config.showsCursor = false
        let a = try await SCScreenshotManager.captureImage(contentFilter:filter, configuration:config)
        let start = item.currentTime().seconds
        guard valid(), let first = MediaProof.samples(a) else { return nil }
        try await Task.sleep(nanoseconds:220_000_000)
        guard valid(), item.currentTime().seconds > start else { return nil }
        let b = try await SCScreenshotManager.captureImage(contentFilter:filter, configuration:config)
        guard valid(), item.currentTime().seconds > start, let last = MediaProof.samples(b),
              MediaProof.moved(first,last) else { return nil }
        return NSBitmapImageRep(cgImage:b).representation(using:.png,properties:[:])
    }

    // Use the packaged realm's actual six appends, validated by the host.
    private func bufferedFixture() throws -> URL {
        let page = filterFrames[26]
        guard page.title == "custom-controls/ended",
              let source = page.mediaSource, let target = page.mediaAction?.target,
              page.mediaAction?.operation == "play", page.runs.contains(where:target.matches),
              let site = Workspaces.site(page.address), source.matches(target,site:site)
            else { fail("Missing completed MediaSource") }
        let node = target.node, url = target.url
        let oversized = BufferedVideo(node:node,videoURL:url,data:Data(count:512*1024+1))
        guard !source.matches(target,site:site+":8443"),
              !source.matches(MediaTarget(node:node+1,url:url,audioOnly:false),site:site),
              !source.matches(MediaTarget(node:node,url:url+"0",audioOnly:false),site:site),
              !source.matches(MediaTarget(node:node,url:url,audioOnly:true),site:site),
              !oversized.matches(target,site:site) else { fail("Accepted an unbound buffered movie") }
        let download = MediaDownload()
        var delivered: URL?
        download.start(page:page.address,control:target,source:source,mode:.strict,
                       resources:FileManager.default.temporaryDirectory) { file,stream in
            precondition(stream == nil)
            delivered = file
        }
        guard !download.pending, let file = delivered, LocalMovie.temporaryFile(file),
              try Data(contentsOf:file) == source.data else { fail("Buffered movie bytes changed") }
        print("PASS local MediaSource binding and private file handoff")
        return file
    }

    @MainActor private func checkSelectedMovie(in window: NSWindow) async throws {
        guard !watch, !firstCard else { fail("Unexpected local fixture") }
        let before = filterFrames[19], after = filterFrames[20]
        let scroll = NSScrollView(frame:NSRect(x:0,y:0,width:390,height:480))
        let preview = Canvas()
        scroll.documentView = preview
        window.contentView?.addSubview(scroll)
        defer { localTransport.close(); scroll.removeFromSuperview() }
        preview.show(before.runs,images:[:],scale:1)
        guard let oldAction = preview.accessibilityCustomActions()?.last?.handler,
              let target = after.mediaAction?.target, after.mediaAction?.operation == "play",
              let oldURL = before.runs.first(where:{ $0.videoURL != nil && $0.node == target.node })?.videoURL,
              preview.videoFrame(node:target.node,url:oldURL) != nil,
              preview.mediaControl(target,on:after) == nil else { fail("New source matched old layout") }
        preview.show(after.runs,images:[:],scale:1)
        let clips = after.runs.filter { $0.videoURL == target.url }
        guard !oldAction(), preview.mediaControl(target,on:before) == nil,
              clips.count == 2, target.matches(clips[1]),
              let control = preview.mediaControl(target,on:after), control.muted else {
            fail("Source selection reused a stale or unmuted control")
        }
        guard localTransport.canStartInline(control.frame,in:preview) else { fail("Hidden selection") }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp4")
        try transportFixture.write(to:file,options:.withoutOverwriting)
        var started = false
        localTransport.present(file:file,from:window,inlineIn:preview,frame:control.frame,muted:control.muted) {
            ok,active,paused,time in
            guard ok, active, !paused, time > 0 else { self.fail("Invalid inline playback acknowledgment") }
            started = true
        }
        guard !started else { fail("Inline playback acknowledged before decoding") }
        let opening = Date().addingTimeInterval(10)
        while !started && Date() < opening { try await Task.sleep(nanoseconds:50_000_000) }
        guard started, localTransport.isInline,
              let surface = preview.subviews.first(where:{ $0.identifier?.rawValue == "QueenHiveMovieSurface" }),
              surface.frame == control.frame,
              let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              layer.isReadyForDisplay, layer.player?.isMuted == true else { fail("Wrong inline player") }
        capture(surface,"local-selected-inline-controls")
        print("PASS local one-click source selection, stale action rejected, muted inline picture and time")
    }

    @MainActor private func checkGrowingMovie(in window: NSWindow) async throws {
        guard !watch, !firstCard else { fail("Unexpected local fixture") }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp4")
        defer { localTransport.close(); try? FileManager.default.removeItem(at:file) }
        let movie = try await movingFixture()
        guard let moov = movie.range(of:Data("moov".utf8))?.lowerBound,
              let mdat = movie.range(of:Data("mdat".utf8))?.lowerBound, moov < mdat else {
            fail("Fixture is not fast-start MP4")
        }
        let count = (movie.count / 2 / 65536) * 65536
        guard count > 0 else { fail("Fixture is too short for progressive transport") }
        try Data(movie.prefix(count)).write(to:file,options:.withoutOverwriting)
        try FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:file.path)
        guard let stream = ProgressiveMovie(file:file,length:movie.count) else { fail("Rejected local clip") }
        stream.advance(to:count)
        var started = false
        localTransport.present(file:file,from:window,muted:true,progressive:stream) { ok,active,paused,time in
            guard ok, active, !paused, time > 0, stream.completedFile == nil else {
                self.fail("Premature or failed progressive play acknowledgment")
            }
            started = true
        }
        guard !started, let panel = localTransport.window, let surface = panel.contentView,
              let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              let item = layer.player?.currentItem else { fail("Missing local player") }
        let opening = Date().addingTimeInterval(20)
        while Date() < opening {
            if started && layer.isReadyForDisplay && item.currentTime().seconds > 0.25 { break }
            try await Task.sleep(nanoseconds:50_000_000)
        }
        guard started, layer.isReadyForDisplay, item.currentTime().seconds > 0.25,
              stream.completedFile == nil else {
            fail("No progressive picture, bytes \(count)/\(movie.count), item \(item.status.rawValue), time \(item.currentTime().seconds), waiting \(layer.player?.reasonForWaitingToPlay?.rawValue ?? "none")")
        }
        @MainActor func verifyMotion(_ name: String) async throws {
            guard #available(macOS 14.4, *) else { return }
            guard let png = try await movingPNG(panel,surface:surface,layer:layer,item:item,authorized:{
                panel.parent === window && self.localTransport.window === panel && stream.completedFile == nil
            }) else { fail("No visible motion with the tail withheld") }
            savePNG(png,name)
        }
        try await verifyMotion("local-progressive-player")
        let output = try FileHandle(forWritingTo:file)
        let offset = try output.seekToEnd()
        guard offset == UInt64(count) else { fail("Unexpected file growth") }
        let next = movie.count * 7 / 8
        let firstTime = item.currentTime().seconds
        try output.write(contentsOf:movie[count..<next])
        stream.advance(to:next)
        // The local fixture runs for eight seconds. Leave the last eighth on hold.
        let deadline = Date().addingTimeInterval(10)
        while Date() < deadline && item.currentTime().seconds < 5 {
            try await Task.sleep(nanoseconds:50_000_000)
        }
        guard stream.completedFile == nil, item.currentTime().seconds >= 5,
              item.currentTime().seconds > firstTime, layer.isReadyForDisplay,
              layer.player?.currentItem === item, layer.player?.timeControlStatus == .playing else {
            fail("No continued playback after the second write at \(next)/\(movie.count) bytes")
        }
        // The five-second checkpoint is past the player's 2.8 s idle timeout.
        guard let move = NSEvent.mouseEvent(with:.mouseMoved,
              location:NSPoint(x:surface.bounds.midX,y:surface.bounds.midY),modifierFlags:[],
              timestamp:ProcessInfo.processInfo.systemUptime,windowNumber:panel.windowNumber,
              context:nil,eventNumber:0,clickCount:0,pressure:0) else { fail("Missing local pointer event") }
        panel.sendEvent(move)
        guard descendants(surface).contains(where:{ $0.toolTip == "Pausa" && !$0.isHiddenOrHasHiddenAncestor })
            else { fail("Local controls did not reappear after pointer movement") }
        try await verifyMotion("local-progressive-next")
        print("PASS local progressive second write, \(next)/\(movie.count) bytes at \(item.currentTime().seconds)s")
        try output.write(contentsOf:movie.dropFirst(next))
        try output.close()
        stream.finish(success:true)
        guard localTransport.completedFile(for:item) == file else { fail("Incomplete local movie") }
        print("PASS local progressive playback before completion, \(count)/\(movie.count) bytes")
    }

    @MainActor private func checkTransport(_ panel: NSWindow, layer: AVPlayerLayer,
                                            item: AVPlayerItem, canvas: Canvas) async {
        func stop(_ code: Int32, _ reason: String) -> Never {
            if firstCard { exit(code) }
            fail(reason)
        }
        guard let surface = panel.contentView, let player = layer.player,
              let play = descendants(surface).compactMap({ $0 as? NSButton }).first(where: {
                  $0.toolTip == "Pausa" && !$0.isHiddenOrHasHiddenAncestor
              }), let slider = descendants(surface).compactMap({ $0 as? NSSlider }).first(where: {
                  $0.identifier?.rawValue == "QueenHiveTimeline" && !$0.isHiddenOrHasHiddenAncestor
              }), let scrub = slider.action else { stop(32,"Missing transport controls") }
        if !firstCard && !watch {
            guard let volume = descendants(surface).compactMap({ $0 as? NSSlider }).first(where: {
                $0.identifier?.rawValue == "QueenHiveVolume"
            }), let change = volume.action else { fail("Missing local volume control") }
            volume.doubleValue = 37
            guard volume.sendAction(change,to:volume.target), abs(player.volume - 0.37) < 0.001,
                  player.isMuted else { fail("Local gain changed mute") }
        }
        let muted = player.isMuted, gain = player.volume, rate = player.rate
        @MainActor func check() {
            if firstCard || watch {
                guard let browser = NSApp.delegate as? Browser, browser.isGuest,
                      let page = browser.settledPage, page.address == watchAddress, page.refusal == nil,
                      !hasAccessPrompt(canvas.accessibilityValue() as? String ?? "") else {
                    if firstCard { exit(21) }
                    print("MEDIA watch access-stop")
                    exit(0)
                }
            }
            guard panel.isVisible, panel.contentView === surface, layer.player === player,
                  player.currentItem === item, player.isMuted == muted, player.volume == gain else {
                stop(35,"Player or audio settings changed")
            }
        }
        check()
        let duration = item.duration.seconds
        guard duration.isFinite, duration >= 1, rate > 0 else { stop(32,"Missing playable timeline") }
        play.performClick(nil)
        for _ in 0..<20 {
            if player.timeControlStatus == .paused { break }
            try? await Task.sleep(nanoseconds:50_000_000)
            check()
        }
        let paused = item.currentTime().seconds
        try? await Task.sleep(nanoseconds:220_000_000)
        check()
        guard player.rate == 0, player.timeControlStatus == .paused, play.toolTip == "Spela",
              abs(item.currentTime().seconds - paused) < 0.05 else { stop(32,"Pause failed") }

        let target = duration * (paused < duration * 0.4 ? 0.6 : 0.1)
        slider.doubleValue = target
        guard slider.sendAction(scrub,to:slider.target) else { stop(33,"Seek unavailable") }
        for _ in 0..<60 {
            try? await Task.sleep(nanoseconds:50_000_000)
            check()
            guard player.rate == 0, player.timeControlStatus == .paused else { stop(33,"Seek resumed playback") }
            if abs(item.currentTime().seconds - target) < 0.08 { break }
        }
        let landed = item.currentTime().seconds
        guard abs(landed - target) < 0.08, abs(landed - paused) > 0.1 else { stop(33,"Seek did not land") }
        let start = ProcessInfo.processInfo.systemUptime
        play.performClick(nil)
        for _ in 0..<60 {
            try? await Task.sleep(nanoseconds:50_000_000)
            check()
            let delta = item.currentTime().seconds - landed
            let elapsed = ProcessInfo.processInfo.systemUptime - start
            guard delta >= -0.08, delta <= elapsed * Double(rate) + 0.1 else { stop(34,"Resume jumped") }
            if player.rate == rate, player.timeControlStatus == .playing, layer.isReadyForDisplay,
               play.toolTip == "Pausa", delta >= 0.2 { return }
        }
        stop(34,"No advancement after resume")
    }

    private func fail(_ message: String) -> Never {
        FileHandle.standardError.write(Data(("UI step \(step): \(message)\n").utf8))
        exit(1)
    }

    private func descendants(_ view: NSView) -> [NSView] {
        [view] + view.subviews.flatMap(descendants)
    }

    // Only the app's content view, never the desktop or other windows.
    private func capture(_ view: NSView?, _ name: String) {
        if firstCard || watch { exit(27) }
        guard let view else { fail("No content view for \(name)") }
        view.layoutSubtreeIfNeeded()
        guard let bitmap = view.bitmapImageRepForCachingDisplay(in:view.bounds) else {
            fail("Cannot capture \(name)")
        }
        view.cacheDisplay(in:view.bounds,to:bitmap)
        guard let png = bitmap.representation(using:.png,properties:[:]) else {
            fail("Cannot encode \(name)")
        }
        savePNG(png, name)
    }

    private func savePNG(_ png: Data, _ name: String) {
        if (firstCard || watch) && name != (firstCard ? "first-card-player" : "youtube-player") { exit(27) }
        let dir = URL(fileURLWithPath:".build/screens",isDirectory:true)
        do {
            try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
            try png.write(to:dir.appendingPathComponent(name+".png"),options:.atomic)
        } catch { fail("Cannot save \(name) screenshot") }
    }

    // AppKit's cached view may omit AVPlayerLayer. Keep its controls and the
    // decoded source frame separate from the window captured by the compositor.
    private func captureMovie(_ panel: NSWindow, layer: AVPlayerLayer, playing: Bool, embedded: Bool = false) {
        if firstCard || watch { exit(27) }
        movieStep = .capturing
        let name = embedded ? "mdn-inline-playing" : (playing ? "video-playing" : "video-paused")
        capture(panel.contentView, name + "-controls")
        Task { @MainActor in
            if #available(macOS 14.4, *) {
                do {
                    let content = try await SCShareableContent.currentProcess
                    if let window = content.windows.first(where: { $0.windowID == CGWindowID(panel.windowNumber) }) {
                        let config = SCStreamConfiguration()
                        config.width = Int(window.frame.width)
                        config.height = Int(window.frame.height)
                        config.showsCursor = false
                        let filter = SCContentFilter(desktopIndependentWindow: window)
                        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
                        if let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]) {
                            self.savePNG(png, name + "-window")
                        }
                    }
                } catch {
                    print("Movie window capture unavailable", (error as NSError).code)
                }
            }
            if embedded {
                self.movieStep = .done
            } else if playing {
                panel.sendEvent(NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags: [],
                    timestamp:0, windowNumber:panel.windowNumber, context:nil, characters:" ",
                    charactersIgnoringModifiers:" ", isARepeat:false, keyCode:49)!)
                self.movieStep = .paused
            } else {
                if let item = layer.player?.currentItem {
                    let generator = AVAssetImageGenerator(asset: item.asset)
                    generator.appliesPreferredTrackTransform = true
                    if let result = try? await generator.image(at: item.currentTime()),
                       let png = NSBitmapImageRep(cgImage: result.image).representation(using: .png, properties: [:]) {
                        self.savePNG(png, "video-decoded-frame")
                    }
                }
                self.movieStep = .done
            }
        }
    }

    private func checkSiteStop(_ root: NSView) -> NSButton {
        root.layoutSubtreeIfNeeded()
        let visible = descendants(root).filter { !$0.isHiddenOrHasHiddenAncestor }
        let labels = visible.compactMap { ($0 as? NSTextField)?.stringValue }
        guard labels.contains("Sökningen skickades"),
              labels.contains(where: { $0.contains("kunde inte visa sökresultatet") }),
              !visible.contains(where: { $0.identifier?.rawValue == "QueenHiveSiteSearch" }),
              let back = visible.compactMap({$0 as? NSButton}).first(where: { $0.title == "Gå tillbaka" }),
              back.isEnabled else { fail("Missing site search outcome or Back action") }
        return back
    }

    private func testSearchRecovery(_ browser: Browser, _ views: [NSView], _ palette: NSTextField, _ navigate: (String) -> Void) {
        let query = "bibliotek i Trelleborg"
        guard let address = SearchProvider.mojeek.address(for:query),
              let button = views.compactMap({$0 as? NSButton}).first(where: {
                  $0.identifier?.rawValue == "QueenHiveChangeSearch"
              }), button.isHidden,
              let picker = palette.superview?.subviews.compactMap({$0 as? NSPopUpButton}).first,
              let original = picker.titleOfSelectedItem else { fail("Unexpected initial search controls") }
        let verification: [String:Any] = ["kind":"text","data":"Please verify you are human",
            "target":-1,"tracks":[],"href":"","color":"inherit","size":"normal","anchor":"",
            "align":"start","family":"","image":"","indent":0,"bold":false,"italic":false,
            "mono":false,"pre":false]
        func checkSwitch(_ action: NSButton, sample: Tab) {
            let displayed = sample.address
            action.performClick(nil)
            guard !palette.isHidden, palette.stringValue == query,
                  let select = picker.action else { fail("Search query not restored") }
            for name in [SearchProvider.qwant.rawValue, original] {
                picker.selectItem(withTitle:name)
                guard NSApp.sendAction(select,to:picker.target,from:picker), sample.address == displayed,
                      sample.requestAddress == address,
                      sample.task == nil, !sample.loading, palette.stringValue == query else {
                    fail("Switching providers sent a request or lost the question")
                }
            }
        }
        let challenge = "https://verify.test/path?token=private"
        for (status,finalURL) in [(403,address),(429,address),(202,address),(200,address),
                                  (403,challenge),(202,challenge),(200,challenge)] {
            let frame: [String:Any] = ["address":finalURL,"httpStatus":status,
                "title":status == 200 ? "CAPTCHA – Human verification" : "Denied",
                "interactive":false,"javascript":"blocked-http","scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":status < 400 ? [verification] : []]
            guard let data = try? JSONSerialization.data(withJSONObject:frame),
                  let page = try? JSONDecoder().decode(Page.self,from:data),
                  (status < 400 ? page.verificationPrompt : page.accessNotice != nil) else { fail("Missing access notice") }
            if finalURL != address {
                browser.withTestPage(page,requested:address) { sample in
                    guard !button.isHidden, sample.address == finalURL, sample.page?.address == finalURL,
                          sample.history == ["hive:home",address] else { fail("Incorrect redirect or search origin") }
                    checkSwitch(button,sample:sample)
                }
            }
            browser.withTestPage(page,requested:address) { sample in
                guard !button.isHidden else { fail("Missing provider action") }
                sample.visit("hive:home")
                navigate("Bakåt")
                guard !button.isHidden, sample.address == address, sample.error != nil,
                      sample.page == nil, !sample.loading, sample.task == nil else {
                    fail("History resubmitted a refused request")
                }
                checkSwitch(button,sample:sample)
            }
            guard button.isHidden, palette.isHidden else { fail("Recovery UI leaked to another tab") }
        }
        print("PASS 403, 429 and 202 verification, edit query and switch provider without sending a request")
        guard let root = palette.window?.contentView as? ChromeRoot else { fail("Missing search window") }
        guard let back = descendants(root).compactMap({ $0 as? NSButton }).first(where: {
            $0.toolTip == "Bakåt (⌘[)"
        }) else { fail("Missing back control") }
        let empty: [String:Any] = ["address":"https://media.test/","httpStatus":200,"title":"Media",
            "interactive":false,"javascript":"blocked-csp","scriptErrors":0,"security":"TLS",
            "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[]]
        guard let bytes = try? JSONSerialization.data(withJSONObject:empty),
              let blocked = try? JSONDecoder().decode(Page.self,from:bytes) else { fail("Invalid empty page") }
        guard let panel = descendants(root).first(where: { $0.identifier?.rawValue == "QueenHiveEmptyPage" }),
              let undo = descendants(panel).compactMap({ $0 as? NSButton }).first(where: { $0.title == "Gå tillbaka" }),
              let edit = descendants(panel).compactMap({ $0 as? NSButton }).first(where: { $0.title == "Ändra adress" })
            else { fail("Missing empty document actions") }
        root.move(nil)
        browser.withTestPage(blocked) { sample in
            guard !back.isHiddenOrHasHiddenAncestor, back.isEnabled, button.isHidden, !panel.isHidden,
                  descendants(root).contains(where: { !$0.isHiddenOrHasHiddenAncestor &&
                      ($0 as? NSTextField)?.stringValue.contains("sidans säkerhetsregler") == true })
                else { fail("Missing empty document recovery") }
            capture(root,"empty-script-policy")
            back.performClick(nil)
            guard sample.address == "hive:home", back.isHiddenOrHasHiddenAncestor, panel.isHidden else {
                fail("Back did not clear the recovery controls")
            }
        }
        var limited = empty
        limited["javascript"] = "active"
        limited["scriptSizeLimit"] = "both"
        guard let limitData = try? JSONSerialization.data(withJSONObject:limited),
              let capped = try? JSONDecoder().decode(Page.self,from:limitData) else { fail("Invalid size limit") }
        browser.withTestPage(capped) { sample in
            guard !panel.isHidden, root.bounds.contains(panel.frame), undo.isEnabled, edit.isEnabled,
                  descendants(panel).contains(where: { ($0 as? NSTextField)?.stringValue.contains("tillsammans") == true })
                else { fail("Missing script size limit") }
            capture(root,"empty-script-size")
            undo.performClick(nil)
            guard sample.address == "hive:home", panel.isHidden else { fail("Size notice survived Back") }
        }
        limited["siteSearchTemplate"] = "https://media.test/find?q={searchTerms}"
        guard let searchData = try? JSONSerialization.data(withJSONObject:limited),
              let searchable = try? JSONDecoder().decode(Page.self,from:searchData) else { fail("Invalid search frame") }
        browser.withTestPage(searchable) { sample in
            var destinations: [String] = []
            browser.interceptSiteSearch = { destinations.append($0) }
            defer { browser.interceptSiteSearch = nil }
            root.layoutSubtreeIfNeeded()
            let controls = descendants(panel)
            guard let field = controls.compactMap({$0 as? NSTextField}).first(where:{
                $0.identifier?.rawValue == "QueenHiveSiteSearch"
            }), !field.isHiddenOrHasHiddenAncestor, root.bounds.contains(panel.frame),
                field.accessibilityLabel()?.contains("media.test") == true, let submit = field.action,
                let search = controls.compactMap({$0 as? NSButton}).first(where:{ $0.title == "Sök" })
                else { fail("Missing site search") }
            capture(root,"empty-site-search")
            field.stringValue = "hav + skog"
            _ = NSApp.sendAction(submit,to:field.target,from:field)
            field.stringValue = ":flik"
            search.performClick(nil)
            guard destinations == ["https://media.test/find?q=hav%20%2B%20skog","https://media.test/find?q=%3Aflik"],
                  field.stringValue.isEmpty, palette.isHidden, picker.titleOfSelectedItem == original,
                  sample.task == nil, !sample.loading else { fail("Incorrect site search destination") }
            field.stringValue = "draft"
            browser.withTestPage(capped) { _ in
                guard field.stringValue.isEmpty, field.isHiddenOrHasHiddenAncestor else {
                    fail("Site search leaked to a different tab")
                }
            }
            field.stringValue = "draft"
            guard field.window?.makeFirstResponder(field) == true else { fail("Site search keyboard focus") }
            edit.performClick(nil)
            guard panel.isHidden, !palette.isHidden, palette.stringValue == sample.address,
                  field.stringValue.isEmpty, destinations.count == 2, sample.task == nil else {
                fail("Editing an address submitted or retained a site query")
            }
        }
        print("PASS explicit same-origin site search, address overlay and provider isolation")
        limited["address"] = "https://media.test/find?q=hav"
        guard let stopData = try? JSONSerialization.data(withJSONObject:limited),
              let stopped = try? JSONDecoder().decode(Page.self,from:stopData) else { fail("Invalid search response") }
        browser.withTestPage(searchable) { sample in
            browser.offlineSitePages = [searchable,stopped]
            defer { browser.offlineSitePages = nil }
            root.layoutSubtreeIfNeeded()
            guard let field = descendants(panel).compactMap({$0 as? NSTextField}).first(where: {
                $0.identifier?.rawValue == "QueenHiveSiteSearch"
            }) else { fail("Missing local site field") }
            submitSearch("hav",in:field)
            let back = checkSiteStop(root)
            guard sample.address == stopped.address, sample.task == nil, root.bounds.contains(panel.frame)
                else { fail("Incorrect site search response") }
            capture(root,"empty-site-search-response")
            back.performClick(nil)
            root.layoutSubtreeIfNeeded()
            guard sample.address == searchable.address, sample.historyStep(1) == .load,
                  !field.isHiddenOrHasHiddenAncestor, field.stringValue.isEmpty,
                  !sample.siteSearchStopped, picker.titleOfSelectedItem == original
                else { fail("Back failed to restore site search") }
        }
        print("PASS empty site search response, Back to original form and no repeated search")
        var failed = empty
        failed["javascript"] = "active"
        failed["scriptErrors"] = 1
        guard let data = try? JSONSerialization.data(withJSONObject:failed),
              let page = try? JSONDecoder().decode(Page.self,from:data) else { fail("Invalid failed script frame") }
        browser.withTestPage(page) { sample in
            capture(root,"empty-script-error")
            guard !panel.isHidden, root.bounds.contains(panel.frame), !undo.isHiddenOrHasHiddenAncestor,
                  !edit.isHiddenOrHasHiddenAncestor, undo.isEnabled, edit.isEnabled,
                  descendants(panel).contains(where: { ($0 as? NSTextField)?.stringValue.contains("misslyckades") == true })
                else { fail("Missing script error actions") }
            edit.performClick(nil)
            guard panel.isHidden, !palette.isHidden, palette.stringValue == page.address,
                  sample.task == nil, !sample.loading else { fail("Address edit sent a request") }
        }
        browser.withTestPage(page) { sample in
            undo.performClick(nil)
            guard sample.address == "hive:home", panel.isHidden else { fail("Empty page back action") }
        }
        var text = verification
        text["data"] = "Sökresultat"
        for (url,script,available) in [(address,"blocked-csp",true),(address,"blocked-profile",true),
                                      (address,"stopped",true),(address,"active",false),
                                      (address+"&tracking=1","blocked-csp",false),
                                      ("https://library.test/search?q=books","stopped",false)] {
            let frame: [String:Any] = ["address":url,"httpStatus":200,"title":"Search",
                "interactive":false,"javascript":script,"scriptErrors":0,"security":"TLS",
                "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[text]]
            guard let data = try? JSONSerialization.data(withJSONObject:frame),
                  let page = try? JSONDecoder().decode(Page.self,from:data) else { fail("Invalid search frame") }
            browser.withTestPage(page) { sample in
                guard button.isHidden, panel.isHidden, sample.error == nil, page.emptyNotice == nil else { fail("Mislabelled a page with limited scripts") }
                root.move(CGPoint(x:root.bounds.midX,y:root.bounds.maxY-2))
                root.layoutSubtreeIfNeeded()
                let change = descendants(root).compactMap { $0 as? NSButton }.first {
                    $0.identifier?.rawValue == "QueenHiveSwitchSearch" && !$0.isHiddenOrHasHiddenAncestor
                }
                guard (change != nil) == available else { fail("Incorrect manual provider choice") }
                if let change {
                    checkSwitch(change,sample:sample)
                    guard change.isHiddenOrHasHiddenAncestor else { fail("Search toolbar stayed open") }
                }
            }
        }
        print("PASS 200 verification history and transient manual search change with limited scripts")
    }

    private func testDocumentHistory(_ browser: Browser, _ navigate: (String) -> Void) {
        let frame: [String:Any] = ["address":"https://library.test/#books","httpStatus":200,
            "documentIndex":1,"documentLength":3,"documentRevision":2,"title":"Books",
            "interactive":true,"javascript":"active","scriptErrors":0,"security":"TLS",
            "controls":[String:Any](),"cookies":[],"images":[String:String](),"runs":[]]
        guard let data = try? JSONSerialization.data(withJSONObject:frame),
              let page = try? JSONDecoder().decode(Page.self,from:data) else { fail("History frame") }
        for (action, delta) in [("Bakåt",-1),("Framåt",1)] {
            browser.withTestPage(page) { sample in
                let pipe = Pipe()
                sample.input = pipe.fileHandleForWriting
                sample.edits[7] = "draft"
                let generation = sample.sequence
                navigate(action)
                navigate(action)
                guard sample.waiting, sample.sequence == generation, sample.edits[7] == "draft",
                      sample.address == page.address else { fail("Traversal replaced the live document") }
                try? pipe.fileHandleForWriting.close()
                sample.input = nil
                let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
                guard let payload = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                      payload["op"] as? String == "traverse", payload["delta"] as? Int == delta,
                      payload["scrollY"] is NSNumber, payload["edits"] == nil else {
                    fail("Incorrect same-document history message")
                }
            }
        }
        print("PASS Back and Forward use one live document message and keep drafts local")
    }

    private func testStandaloneSearch(_ browser: Browser, canvas: Canvas) {
        guard resultSummary("Sökresultat\n88 träffar på bibliotek") == "träffar på",
              resultSummary("Sökresultat\n140 sökresultat hittades.\nBibliotek") == "140 sökresultat hittades.",
              resultSummary("Sökresultat\n0 sökresultat hittades.") == nil,
              resultSummary("Sökresultat\n0 sökresultat hittades.\nFörslag på träffar på andra sidor") == nil,
              resultSummary("Sökresultat\n-1 sökresultat hittades.") == nil,
              resultSummary("Sökresultat\nText om 7 sökresultat hittades.") == nil,
              resultSummary("Sökresultat\nDin sökning gav inga träffar\n1 sökresultat hittades.") == nil else {
            fail("Incorrect search result summary detection")
        }
        let control: [String:Any] = ["kind":"search","name":"","form":-1,"autocomplete":"",
            "placeholder":"Sök","login":false]
        let input: [String:Any] = ["kind":"input","data":"","target":7,"tracks":[],"href":"",
            "color":"inherit","size":"normal","anchor":"","align":"start","family":"","image":"",
            "indent":0,"bold":false,"italic":false,"mono":false,"pre":false]
        let frame: [String:Any] = ["address":"https://library.test/","httpStatus":200,"title":"Search",
            "interactive":true,"responsive":true,"javascript":"active","scriptErrors":0,"security":"TLS",
            "controls":["7":control],"cookies":[],"images":[String:String](),"runs":[input]]
        guard let data = try? JSONSerialization.data(withJSONObject:frame),
              let page = try? JSONDecoder().decode(Page.self,from:data) else { fail("Search frame") }
        browser.withTestPage(page) { sample in
            guard let field = canvas.subviews.compactMap({$0 as? NSTextField}).first(where:{$0.tag == 7}),
                  let action = field.action else { fail("Missing standalone field") }
            let pipe = Pipe()
            sample.input = pipe.fileHandleForWriting
            sample.edits[8] = "unrelated"
            canvas.fill(7,"blå")
            guard searchField(on:page,in:canvas,value:"blå") == nil else {
                fail("A local draft was mistaken for a restored search")
            }
            browser.withPendingAudioRequest {
                let drafts = sample.edits, request = sample.request
                guard NSApp.sendAction(action,to:field.target,from:field), sample.edits == drafts else {
                    fail("Return during audio startup discarded the search draft")
                }
                canvas.clickNode(9,true)
                guard !sample.waiting, sample.request == request, sample.edits == drafts else {
                    fail("Click during audio startup committed or discarded drafts")
                }
            }
            guard !sample.waiting, NSApp.sendAction(action,to:field.target,from:field),
                  sample.waiting, sample.edits[7] == nil, sample.edits[8] == "unrelated" else {
                fail("Standalone confirmation changed other edits")
            }
            try? pipe.fileHandleForWriting.close()
            sample.input = nil
            let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
            guard let payload = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                  payload["op"] as? String == "commitSearch", payload["node"] as? Int == 7,
                  payload["value"] as? String == "blå", payload["edits"] == nil else {
                fail("Incorrect standalone search message")
            }
        }
        print("PASS Return commits a standalone search without clicking or sending other edits")
        browser.withTestPage(page) { sample in
            let pipe = Pipe()
            sample.input = pipe.fileHandleForWriting
            guard let size = canvas.enclosingScrollView?.contentSize else { fail("Missing search viewport") }
            sample.layoutWidth = Int(size.width)
            sample.layoutHeight = Int(size.height)
            canvas.fill(7,"blå")
            guard browser.settledPage != nil else { fail("Unsettled search fixture") }
            browser.withPendingAudioRequest {
                sample.zoom = 1.15
                browser.displayAndFlushLayout()
                guard !sample.waiting, sample.layoutWidth == Int(size.width), sample.layoutHeight == Int(size.height),
                      browser.settledPage == nil else { fail("Blocked resize marked the viewport current") }
            }
            browser.displayAndFlushLayout()
            try? pipe.fileHandleForWriting.close()
            sample.input = nil
            let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
            guard sample.waiting, sample.edits[7] == "blå", canvas.value(7) == "blå",
                  sample.layoutWidth == Int(size.width / sample.zoom), sample.layoutHeight == Int(size.height / sample.zoom),
                  let payload = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                  payload["op"] as? String == "resize", payload["edits"] == nil,
                  payload["width"] as? Int == sample.layoutWidth,
                  payload["height"] as? Int == sample.layoutHeight else { fail("Lost resize after audio startup") }
        }
        print("PASS A resize blocked by audio startup reaches the document once and keeps the search draft")
    }

    private lazy var filterFrames: [Page] = {
        let path = URL(fileURLWithPath:".build/filter-frames.json")
        guard let data = try? Data(contentsOf:path),
              let frames = try? JSONDecoder().decode([Page].self,from:data),
              frames.count == 29 else { self.fail("Missing packaged controls") }
        return frames
    }()

    private func testReplacedPlayback(_ browser: Browser) {
        let ended = filterFrames[21]
        guard let old = filterFrames[20].mediaAction?.target,
              !ended.runs.contains(where:old.matches),
              ended.runs.contains(where:{ $0.node == old.node && $0.videoURL == "https://library.test/next.mp4" })
              else { fail("Missing replacement after playback") }
        browser.withTestPage(ended) { sample in
            let pipe = Pipe()
            sample.input = pipe.fileHandleForWriting
            browser.closeReplacedPlayback(old)
            try? pipe.fileHandleForWriting.close()
            sample.input = nil
            let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
            guard let state = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                  state["op"] as? String == "mediaState", state["reason"] as? String == "close",
                  state["active"] as? Bool == false, state["paused"] as? Bool == true,
                  state["node"] as? Int == old.node, state["videoURL"] as? String == old.url,
                  state["currentTime"] as? Double == 25 else { fail("Closed the wrong video") }
        }
        print("PASS end handler replaced the source, only the previous player closed")

        guard let selected = filterFrames[18].mediaAction?.target else { fail("Missing selected control") }
        browser.withTestPage(filterFrames[22]) { sample in
            let pipe = Pipe()
            sample.input = pipe.fileHandleForWriting
            browser.pauseAcrossHistory(selected,update:filterFrames[23],paused:filterFrames[24])
            guard sample.page?.title == "paused|3", sample.historyStep(-1) == .traverse else {
                fail("Lost local Back after pushState")
            }
            browser.closeDuringNavigation(filterFrames[25])
            try? pipe.fileHandleForWriting.close()
            sample.input = nil
            let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
            guard let state = try? JSONSerialization.jsonObject(with:bytes) as? [String:Any],
                  state["op"] as? String == "mediaState", state["reason"] as? String == "pause",
                  state["node"] as? Int == selected.node, state["videoURL"] as? String == selected.url,
                  state["currentTime"] as? Double == 3
            else { fail("Lost the native pause across pushState") }
        }
        print("PASS native pause survived pushState and the next document received no stale close")
    }

    private func testFilters(in window: NSWindow) {
        let frames = filterFrames
        let scroll = NSScrollView(frame:NSRect(x:0,y:0,width:390,height:190))
        let preview = Canvas()
        scroll.documentView = preview
        window.contentView?.addSubview(scroll)
        defer { window.makeFirstResponder(nil); scroll.removeFromSuperview() }
        var clicks: [Int] = []
        preview.clickNode = { node, _ in clicks.append(node) }
        let states: [[NSControl.StateValue]] = [[.off,.on,.on,.off],[.on,.on,.on,.off],[.on,.on,.off,.on]]
        for (i,page) in frames.prefix(3).enumerated() {
            preview.show(page.runs,images:[:],scale:1,controls:page.controls)
            let buttons = preview.subviews.compactMap { $0 as? NSButton }
            guard buttons.count == 4, buttons.map({ $0.state }) == states[i],
                  buttons.map({ $0.isEnabled }) == [true,false,true,true],
                  buttons.allSatisfy({ $0.frame.width >= 20 && preview.bounds.contains($0.frame) }),
                  !buttons[0].frame.intersects(buttons[1].frame),
                  !buttons[2].frame.intersects(buttons[3].frame),
                  preview.find("Öppet nu"), let label = preview.matchBounds,
                  label.minX >= buttons[0].frame.maxX - 1 else { fail("Filter layout or state at step " + String(i)) }
            if i < 2 {
                let button = buttons[i == 0 ? 0 : 3]
                button.performClick(nil)
                guard clicks.count == i+1, clicks.last == button.tag else { fail("Incorrect filter activation") }
            }
        }
        let rect = preview.bounds
        guard let rep = preview.bitmapImageRepForCachingDisplay(in:rect) else { fail("Missing filter image") }
        preview.cacheDisplay(in:rect,to:rep)
        try? rep.representation(using:.png,properties:[:])?.write(to:URL(fileURLWithPath:".build/filters.png"))
        print("PASS native checkbox, disabled field and radio selection at 390 points")

        // Replay Space on the same filter after the next frame, then reuse
        // the identical node IDs on a fresh page without transferring focus.
        func key(_ code: UInt16, shift: Bool = false) {
            let text = code == 48 ? "\t" : " "
            guard let event = NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags:shift ? [.shift] : [],
                timestamp:0, windowNumber:window.windowNumber, context:nil, characters:text,
                charactersIgnoringModifiers:text, isARepeat:false, keyCode:code) else { fail("Missing key event") }
            preview.keyDown(with:event)
        }
        var dispatched: Int?
        var pointerHit = false
        preview.clickNode = { [weak preview] id, pointer in
            pointerHit = pointer
            dispatched = preview?.keyboardFilter
            clicks.append(id)
        }
        preview.show(frames[0].runs,images:[:],scale:1)
        guard window.makeFirstResponder(preview),
              let first = frames[0].runs.first(where: { $0.kind=="toggle" }) else { fail("Missing focus target") }
        clicks.removeAll()
        key(48); key(49)
        guard !pointerHit, dispatched == first.target, clicks == [first.target] else { fail("Keyboard filter activation") }
        preview.show(frames[1].runs,images:[:],scale:1,restoringFilter:dispatched)
        key(49)
        guard clicks == [first.target,first.target] else { fail("Lost focus after toggling") }
        preview.show(frames[0].runs,images:[:],scale:1)
        guard !preview.hasKeyboardFocusRegion else { fail("Focus leaked into another document") }

        for (i,page) in frames[3..<7].enumerated() {
            preview.show(page.runs,images:[:],scale:1,controls:page.controls,provisional:true,
                         submitTargets:page.submitTargets ?? [:])
            guard let field = preview.subviews.compactMap({$0 as? NSTextField}).first,
                  field.isBordered == (i < 2), i != 0 || preview.find("Öppet nu"),
                  i != 1 || preview.find("Annan sökning") else { fail("Cover search used the wrong control") }
        }
        print("PASS filter keyboard focus, navigation reset and same-form cover search")

        func sampleColor(_ x: CGFloat, _ y: CGFloat, _ red: CGFloat, _ green: CGFloat,
                         _ blue: CGFloat, _ label: String) {
            // Cache a small area independent of backing scale and bitmap orientation.
            let sample = NSRect(x:floor(x)-2,y:floor(y)-2,width:4,height:4)
            guard preview.bounds.contains(sample),
                  let bitmap = preview.bitmapImageRepForCachingDisplay(in:sample) else {
                fail("Missing background sample for " + label)
            }
            preview.cacheDisplay(in:sample,to:bitmap)
            guard let color = bitmap.colorAt(x:bitmap.pixelsWide/2,y:bitmap.pixelsHigh/2)?.usingColorSpace(.sRGB),
                  abs(color.redComponent*255-red) < 16, abs(color.greenComponent*255-green) < 16,
                  abs(color.blueComponent*255-blue) < 16 else { fail("Wrong background behind " + label) }
        }
        for i in [8,9] {
            preview.show(frames[i].runs,images:[:],scale:1)
            guard preview.find("Note"), let line = preview.matchBounds else { fail("Missing body content") }
            let w = preview.bounds.width, h = preview.bounds.height
            sampleColor(w/2,line.midY,255,235,35,"body text")
            for (x,y) in [(CGFloat(3),line.midY),(w-3,line.midY),(w/2,h-4)] {
                if i == 8 { sampleColor(x,y,255,235,35,"propagated body") }
                else { sampleColor(x,y,0,170,255,"root") }
            }
        }
        print("PASS canvas color at both edges and beneath a short page")
        preview.show(frames[7].runs,images:[:],scale:1)
        let swatches: [(String,CGFloat,CGFloat,CGFloat)] = [
            ("First",255,235,35), ("Second",0,170,255), ("Third",255,235,35), ("After",255,255,255)]
        var previousY: CGFloat = 0
        for (word,red,green,blue) in swatches {
            guard preview.find(word), let line = preview.matchBounds, line.midY > previousY,
                  line.maxX < preview.bounds.midX-2 else { fail("Missing or misplaced background row " + word) }
            previousY = line.midY
            sampleColor(preview.bounds.midX,line.midY,red,green,blue,word)
        }
        print("PASS nested CSS block backgrounds and following white paragraph")
        preview.show(frames[10].runs,images:[:],scale:1)
        guard preview.find("Books"), let hitLine = preview.matchBounds,
              hitLine.maxX < preview.bounds.midX-2,
              frames[10].runs.contains(where: {
                  $0.data == "Books" && $0.color == "#111111" && $0.href.hasSuffix("/books")
              }) else { fail("Missing dynamic result, color or link") }
        sampleColor(preview.bounds.midX,hitLine.midY,229,237,240,"scoped result")
        print("PASS scoped background and text on dynamic result link")
        func tap(_ x: CGFloat, _ y: CGFloat) {
            let pt = preview.convert(CGPoint(x:x,y:y),to:nil)
            guard let event = NSEvent.mouseEvent(with:.leftMouseDown,location:pt,modifierFlags:[],
                timestamp:0,windowNumber:window.windowNumber,context:nil,eventNumber:1,clickCount:1,pressure:1)
                else { fail("Missing block click event") }
            preview.mouseDown(with:event)
        }
        let firstURL = "https://library.test/news", secondURL = "https://library.test/events"
        var followed: [String] = []
        preview.follow = { followed.append($0) }
        let results = frames[11].runs
        preview.show(results,images:[:],scale:1)
        guard let one = results.first(where: { $0.data == "News" }),
              let two = results.first(where: { $0.data == "Events" }),
              let box = preview.linkBounds(for:one,below:0),
              let next = preview.linkBounds(for:two,below:0),
              preview.find("News"), let heading = preview.matchBounds,
              preview.find("Events"), let event = preview.matchBounds,
              abs(heading.minX-box.minX-24)<1, abs(heading.minY-box.minY-24)<1,
              abs(event.minX-next.minX-20)<1, abs(event.minY-next.minY-8)<1,
              abs(next.minY-box.maxY-16)<1, box.width > 350 else { fail("Wrong CSS link insets or gap") }
        sampleColor(box.maxX-6,box.minY+6,229,237,240,"link padding")
        sampleColor(box.midX,box.maxY+8,255,255,255,"outside links")
        tap(box.maxX-6,box.minY+6)
        tap(box.midX,box.maxY+8)
        tap(next.maxX-5,next.maxY-5)
        guard followed == [firstURL,secondURL] else { fail("Padding or gap activated wrong link") }
        key(48); key(36); key(48); key(36)
        guard followed == [firstURL,secondURL,firstURL,secondURL] else { fail("Multiple focus stops on one link") }
        let grid = frames[12].runs
        clicks.removeAll()
        preview.show(grid,images:[:],scale:1)
        guard let link = grid.first(where: { $0.linkBox != nil }), link.target >= 0,
              let child = grid.first(where: { $0.data == "Two" }), child.target != link.target,
              preview.find("One"), let firstCell = preview.matchBounds,
              preview.find("Two"), let secondCell = preview.matchBounds,
              abs(firstCell.minY-secondCell.minY)<1,
              abs(secondCell.minX-preview.bounds.midX)<1 else { fail("Padded grid lost its track bounds") }
        guard let padded = preview.linkBounds(for:link,below:0) else { fail("Anchor padding is unreachable") }
        tap(padded.midX,padded.midY)
        guard pointerHit, clicks == [link.target] else { fail("Link hit landed on a child") }
        clicks.removeAll()
        tap(firstCell.minX-10,firstCell.minY-10)
        tap(secondCell.midX,secondCell.midY)
        guard clicks == [link.target,child.target], followed.count == 4 else {
            fail("Padding did not dispatch to the anchor or masked its child")
        }
        print("PASS link padding, sibling margin, one Tab stop, grid and nested click targets at 390 points")

        for page in frames[14...15] {
            preview.show(page.runs,images:page.images,scale:1)
            guard let card = page.runs.first(where: { $0.marginTop == -80 }),
                  let box = preview.linkBounds(for:card,below:0),
                  (90...150).contains(box.minY) else { fail("Missing overlap over image") }
            let x = box.minX+6
            sampleColor(x,box.minY-8,0,0,0,"exposed image")
            sampleColor(x,box.minY+6,255,235,35,"overlapping card")
            followed.removeAll()
            tap(x,box.minY-8)
            tap(x,box.minY+6)
            guard followed == ["https://library.test/cover",firstURL] else { fail("Overlapping click targets") }
        }
        print("PASS card background and hit order across cover and inline images")

        let thumbnail = Array(frames[15].runs.prefix(1))
        guard let image = thumbnail.first, image.kind == "image", image.data.isEmpty else { fail("Image fixture") }
        preview.show(thumbnail,images:[:],scale:1,provisional:true)
        guard preview.linkBounds(for:image,below:0) == nil, preview.imageBoxes.isEmpty else { fail("Premature image error") }
        preview.show(thumbnail,images:[:],scale:1,completing:true)
        guard let linkBox = preview.linkBounds(for:image,below:0), linkBox.height == 44, preview.imageBoxes[0] == linkBox,
              let openLink = preview.accessibilityCustomActions()?.first?.handler else { fail("Lost image link") }
        followed.removeAll()
        tap(linkBox.midX,linkBox.midY)
        key(48); key(36)
        guard openLink(), followed == Array(repeating:image.href,count:3) else { fail("Missing image activation") }
        preview.show(thumbnail,images:frames[15].images,scale:1)
        guard !openLink(), let bitmapBox = preview.linkBounds(for:image,below:0),
              bitmapBox.height == 180, preview.imageBoxes[0] == bitmapBox else { fail("Stale missing image") }
        print("PASS missing thumbnail, keyboard, accessibility and bitmap replacement")

        func inlineRun(_ kind:String, _ data:String, _ href:String = "", _ key:String = "") -> Run {
            Run(videoURL:nil,banner:nil,visual:nil,accent:nil,menu:nil,target:-1,
                textLines:nil,medium:nil,tracks:[],kind:kind,data:data,href:href,
                color:"",size:"16px",anchor:"",align:"",family:"",image:key,
                indent:0,bold:false,italic:false,mono:false,pre:false)
        }
        guard let inlineBytes = frames[15].images[image.image] else { fail("Missing inline bitmap fixture") }
        var inline = inlineRun("image","Y",firstURL,image.image)
        inline.inlineImage = true
        inline.mediaWidth = "18px"
        let separator = inlineRun("space","")
        let tail = inlineRun("text",String(repeating:"word ",count:18)+"tail")
        for width in [CGFloat(390),CGFloat(1280)] {
            scroll.frame.size.width = width
            preview.show([inline,separator,tail],images:[image.image:inlineBytes],scale:1)
            guard preview.find("tail"), let textBox = preview.matchBounds,
                  let inlineBox = preview.imageBoxes[0], inlineBox.width == 18, inlineBox.height == 18,
                  let actionBox = preview.linkBounds(for:inline,below:0), actionBox == inlineBox,
                  (width == 390 ? textBox.minY > inlineBox.minY
                                : textBox.minY < inlineBox.maxY && textBox.maxY > inlineBox.minY),
                  let accessible = preview.accessibilityValue() as? String,
                  accessible.contains("Y"), accessible.contains("tail"), !accessible.contains("\u{fffc}")
            else { fail("Inline image geometry, wrapping, link or accessibility at \(Int(width)) points") }
            followed.removeAll()
            tap(inlineBox.midX,inlineBox.midY)
            guard followed == [firstURL] else { fail("Inline image link at \(Int(width)) points") }
        }
        preview.show([inline,separator,tail],images:[image.image:inlineBytes],scale:2)
        guard let zoomedInline = preview.imageBoxes[0], zoomedInline.width == 36,
              zoomedInline.height == 36, preview.linkBounds(for:inline,below:0) == zoomedInline else {
            fail("Inline image geometry changed at zoom")
        }
        scroll.frame.size.width = 390
        let rtlText = inlineRun("text","אבג")
        preview.show([rtlText,inline],images:[image.image:inlineBytes],scale:1)
        guard preview.find("אבג"), let rtlTextBox = preview.matchBounds,
              let rtlImageBox = preview.imageBoxes[1],
              abs(rtlImageBox.maxX-rtlTextBox.minX) < 1,
              rtlImageBox.minY < rtlTextBox.maxY, rtlImageBox.maxY > rtlTextBox.minY else {
            fail("Inline image left its CoreText RTL allocation")
        }
        let linkedTail = inlineRun("text","linked label",firstURL)
        preview.show([inline,linkedTail],images:[image.image:inlineBytes],scale:1)
        guard let linkedInline = preview.imageBoxes[0], linkedInline.width == 18,
              linkedInline.height == 18 else { fail("Linked text enlarged the inline image Back anchor") }
        var block = inline
        block.inlineImage = nil
        scroll.frame.size.width = 390
        preview.show([block,separator,tail],images:[image.image:inlineBytes],scale:1)
        guard preview.find("tail"), let blockText = preview.matchBounds,
              let blockBox = preview.imageBoxes[0], blockText.minY > blockBox.maxY else {
            fail("Block image entered inline flow")
        }
        // Keep this fallback assertion independent of the long wrapping sample
        // above. A named missing image remains the established linked alt-text
        // anchor; it must not turn into the 44-point unnamed-image pill.
        let afterAlt = inlineRun("text","after")
        preview.show([inline,separator,afterAlt],images:[:],scale:1,completing:true)
        guard let missingLink = preview.imageBoxes[0], missingLink.height < 44,
              preview.linkBounds(for:inline,below:0) == missingLink,
              preview.find("Y"), let missingAlt = preview.matchBounds,
              preview.find("after"), let missingText = preview.matchBounds,
              abs(missingAlt.minY-missingText.minY) < 2,
              let missingValue = preview.accessibilityValue() as? String,
              missingValue.contains("Y"), missingValue.contains("after"),
              !missingValue.contains("\u{fffc}") else {
            fail("Missing inline image changed its alt-text fallback")
        }
        followed.removeAll()
        tap(missingLink.midX,missingLink.midY)
        guard followed == [firstURL] else { fail("Missing inline alt-text link") }
        // The existing empty-alt missing-link path remains deliberately unchanged.
        var unnamed = inlineRun("image","",firstURL,image.image)
        unnamed.inlineImage = true
        unnamed.mediaWidth = "18px"
        preview.show([unnamed],images:[:],scale:1,completing:true)
        guard let unnamedLink = preview.imageBoxes[0], unnamedLink.height == 44 else {
            fail("Missing inline image bypassed the established accessible link fallback")
        }
        print("PASS inline image dimensions, wrap, paint, link and accessibility at 390/1280 points")

        var icon = image
        icon.mediaWidth = "16px"
        preview.show([icon],images:[:],scale:1)
        guard let iconBox = preview.imageBoxes[0], iconBox.width == 44, iconBox.height == 44 else {
            fail("Missing narrow thumbnail target")
        }
        followed.removeAll()
        tap(iconBox.midX,iconBox.midY)
        guard followed == [image.href] else { fail("Narrow thumbnail click") }
        icon.mediaWidth = "0"
        preview.show([icon],images:[:],scale:1)
        guard preview.imageBoxes.isEmpty, preview.linkBounds(for:icon,below:0) == nil else {
            fail("Zero-width image became actionable")
        }
        func namedThumbnail(_ kind: String, _ label: String = "Skog") -> Run {
            Run(videoURL:nil,banner:nil,visual:nil,accent:nil,menu:nil,target:image.target,
                textLines:nil,medium:nil,tracks:[],kind:kind,data:label,href:image.href,
                color:"",size:"",anchor:"",align:"",family:"",image:"",
                indent:0,bold:false,italic:false,mono:false,pre:false)
        }
        let titleLink = namedThumbnail("text")
        preview.show([icon,titleLink],images:[:],scale:1)
        guard preview.imageBoxes.isEmpty else { fail("Caption revived a hidden thumbnail") }
        let missing = namedThumbnail("image","")
        for card in [[missing,titleLink], [missing,namedThumbnail("text"," "),titleLink],
                     [missing,namedThumbnail("block",""),titleLink], [namedThumbnail("image")]] {
            preview.show(card + [one],images:[:],scale:1)
            guard let label = preview.linkBounds(for:image,below:0), preview.imageBoxes[0] == label,
                  preview.accessibilityCustomActions()?.isEmpty != false else { fail("Missing caption anchor") }
            followed.removeAll()
            tap(label.midX,label.midY)
            key(48); key(36); key(48); key(36)
            guard followed == [image.href,image.href,firstURL] else { fail("Duplicate caption action") }
            let history = Tab()
            history.visit(frames[15].address)
            history.accept(frames[15],isSearch:false)
            history.rememberImages(preview.imageBoxes,in:CGRect(x:0,y:label.minY-4,width:390,height:190))
            history.visit(image.href)
            history.index -= 1
            guard history.beginLoad(restoring:true), history.imageFocus == [0] else { fail("Caption lost on Back") }
            history.zoom = 2
            history.accept(frames[15],isSearch:false)
            preview.show([image] + Array(card.dropFirst()),images:frames[15].images,scale:history.zoom)
            history.restoreImages(preview.imageBoxes)
            guard let restored = preview.imageBoxes[0], restored.height > label.height,
                  restored.minY - history.y == 8 else { fail("Thumbnail moved at zoom on Back") }
        }
        print("PASS caption and alt text preserve Back anchor, click order and Tab at zoom")
        let separate = frames[16].runs
        preview.show(separate,images:[:],scale:1)
        guard let still = separate.first(where:{ $0.kind=="image" }),
              let detail = separate.first(where:{ $0.data=="Mer om klippet" }),
              still.href == detail.href, still.target >= 0, detail.target >= 0, still.target != detail.target,
              let area = preview.linkBounds(for:still,below:0),
              let caption = preview.linkBounds(for:detail,below:0) else { fail("Missing separate thumbnail action") }
        clicks.removeAll()
        key(48,shift:true); key(36); key(48); key(36)
        tap(area.midX,area.midY)
        tap(caption.midX,caption.midY)
        guard clicks == [detail.target,still.target,still.target,detail.target] else { fail("Image and caption targets merged") }
        capture(preview,"local-thumbnail-actions")
        print("PASS separate image and caption actions, reverse Tab and pointer")
        let destination = "https://library.test/#content"
        func jump(_ label: String) -> Run {
            Run(node:123,videoURL:nil,banner:nil,visual:nil,accent:nil,menu:nil,target:-1,
                textLines:nil,medium:nil,tracks:[],kind:"focusLink",data:label,href:destination,
                color:"",size:"",anchor:"",align:"",family:"",image:"",indent:0,
                bold:false,italic:false,mono:false,pre:false)
        }
        followed.removeAll()
        preview.show([jump("Skip "),jump("ahead")] + results,images:[:],scale:1)
        guard window.makeFirstResponder(preview), preview.focusedLinkTitle == nil,
              preview.linkBounds(for:jump("Skip"),below:0) == nil,
              preview.linkBounds(for:one,below:0) == box,
              let action = preview.accessibilityCustomActions()?.first, action.name == "Skip ahead",
              let skip = action.handler else { fail("Clipped link altered layout or accessibility") }
        key(48)
        guard preview.focusedLinkTitle == "Skip ahead" else { fail("Clipped link missing on Tab") }
        key(36); key(48); key(36)
        guard preview.focusedLinkTitle == nil, skip(), followed == [destination,firstURL,destination] else {
            fail("Clipped link target, focus order or accessibility")
        }
        preview.show([],images:[:],scale:1)
        guard !skip() else { fail("Stale clipped link") }
        print("PASS clipped link, one focus stop, Enter and accessible navigation")

        var movies: [String] = []
        var movieNodes: [Int] = []
        preview.playVideo = { node, url in movieNodes.append(node); movies.append(url) }
        preview.show(frames[13].runs,images:frames[13].images,scale:1)
        guard let actions = preview.accessibilityCustomActions(),
              actions.map({ $0.name }) == ["Spela video 1, Skog","Spela video 2, Hav","Spela video 3"],
              let playThird = actions[2].handler
            else { fail("Indistinguishable video actions") }
        guard let poster = preview.posterBounds, poster.width == 96, poster.height == 96,
              mediaWidth("50%", intrinsic: 800, available: 320, scale: 2) == 160,
              mediaWidth("160px", intrinsic: 800, available: 390, scale: 2) == 320,
              mediaWidth("640px", intrinsic: 800, available: 280, scale: 1) == 280 else {
            fail("Missing poster click target or wrong image width at zoom")
        }
        tap(poster.midX,poster.midY)
        key(48); key(36); key(48); key(36); key(48); key(49)
        let clip = "https://library.test/one.mp4"
        guard movies == [clip,clip,"https://library.test/two.mp4",clip],
              movieNodes[0] == movieNodes[1], movieNodes[0] != movieNodes[3],
              let second = preview.videoFrame(node:movieNodes[2],url:movies[2]),
              let third = preview.videoFrame(node:movieNodes[3],url:clip),
              second.size == CGSize(width:300,height:150), third.size == CGSize(width:280,height:160),
              second.minY >= poster.maxY, third.minY >= second.maxY else {
            fail("Poster click or keyboard navigation picked the wrong clip")
        }
        tap(third.midX,third.midY)
        guard movieNodes.last == movieNodes[3], movieNodes.count == 5 else { fail("Repeated video URL") }
        preview.show(frames[13].runs,images:[:],scale:1)
        guard preview.videoFrame(node:movieNodes[3],url:clip)?.size == third.size,
              preview.videoFrame(node:movieNodes[3],url:movies[2]) == nil else { fail("Posterless selection") }
        guard playThird(), movieNodes.last == movieNodes[3], movieNodes.count == 6 else {
            fail("Accessible action opened the wrong occurrence")
        }
        preview.show([],images:[:],scale:1)
        guard preview.videoFrame(node:movieNodes[3],url:clip) == nil, !playThird(),
              movieNodes.count == 6 else { fail("Stale video") }
        print("PASS poster click, distinct accessibility actions and one Tab stop per video")

        var sounds = [Int]()
        preview.playAudio = { node, _ in sounds.append(node) }
        preview.show(frames[17].runs,images:[:],scale:1)
        guard let sound = frames[17].runs.first(where:{ $0.audioURL != nil }),
              let soundNode = sound.node, let soundURL = sound.audioURL,
              let strip = preview.audioFrame(node:soundNode,url:soundURL), strip.height == 116,
              preview.videoFrame(node:soundNode,url:soundURL) == nil,
              let audioAction = preview.accessibilityCustomActions()?.first,
              audioAction.name == "Spela ljud, Uppläsning", let listen = audioAction.handler
            else { fail("Missing inline audio or accessible label") }
        capture(preview,"local-audio-control")
        tap(strip.midX,strip.midY)
        key(48); key(49)
        guard listen(), sounds == [soundNode,soundNode,soundNode], movieNodes.count == 6 else { fail("Audio activation") }
        preview.show([],images:[:],scale:1)
        guard !listen() else { fail("Stale audio action") }
        print("PASS audio click, keyboard and accessible action")

        let clicked = frames[18]
        let clips = clicked.runs.filter { $0.videoURL == clip }
        preview.show(clicked.runs,images:[:],scale:1)
        guard clips.count == 2, clicked.mediaAction?.operation == "play",
              let film = clicked.mediaAction?.target, film.urlKey == "videoURL",
              !film.matches(clips[0]), film.matches(clips[1]), clips[1].videoMuted == true,
              let videoBox = preview.videoFrame(node:film.node,url:film.url),
              preview.audioFrame(node:film.node,url:film.url) == nil else {
            fail("Scripted video matched the wrong media control")
        }
        preview.scroll(.zero)
        guard !localTransport.canStartInline(videoBox,in:preview) else { fail("Offscreen script video") }
        preview.scroll(NSPoint(x:0,y:videoBox.minY))
        guard localTransport.canStartInline(videoBox,in:preview) else { fail("Visible script video rejected") }
        print("PASS scripted video targets the visible muted occurrence of a repeated URL")

        let buffered = frames[26].runs.filter { $0.videoURL != nil }
        preview.show(buffered,images:[:],scale:1)
        guard let old = preview.accessibilityCustomActions()?.first?.handler, old() else { fail("Missing buffer action") }
        preview.show(buffered,images:[:],scale:1)
        guard !old() else { fail("A stale action opened another document's buffer") }

        for (index,width) in [(27,CGFloat(390)),(28,CGFloat(1280))] {
            let page = frames[index]
            scroll.frame.size.width = width
            preview.show(page.runs,images:page.images,scale:1)
            guard let imageIndex = page.runs.firstIndex(where: { $0.kind == "image" && $0.data == "Y" }),
                  let imageBox = preview.imageBoxes[imageIndex], imageBox.size == CGSize(width:18,height:18),
                  preview.find("new"), let navigation = preview.matchBounds,
                  preview.find("login"), let login = preview.matchBounds,
                  preview.find("story"), let story = preview.matchBounds,
                  navigation.minY < imageBox.maxY, navigation.maxY > imageBox.minY,
                  login.minY < imageBox.maxY, login.maxY > imageBox.minY,
                  story.minY >= max(imageBox.maxY,navigation.maxY),
                  let imageTrack = page.runs[imageIndex].tracks.first,
                  let navigationTrack = page.runs.first(where: { $0.data == "new" })?.tracks.first,
                  let loginTrack = page.runs.first(where: { $0.data == "login" })?.tracks.first,
                  let storyTrack = page.runs.first(where: { $0.data == "story" })?.tracks.first,
                  Set([imageTrack.owner,navigationTrack.owner,loginTrack.owner,storyTrack.owner]).count == 1,
                  (imageTrack.row,imageTrack.column,imageTrack.pixels,imageTrack.weight) == (0,0,18,0),
                  (navigationTrack.row,navigationTrack.column) == (0,1),
                  (loginTrack.row,loginTrack.column) == (0,2),
                  (storyTrack.row,storyTrack.column) == (1,1)
            else { fail("Table-cell image, row or column geometry at \(Int(width)) points") }
        }
        scroll.frame.size.width = 390
        print("PASS block logo, shared table columns and next row at 390/1280 points")
    }

    private func testProgressiveInput(in window: NSWindow) {
        let scroll = NSScrollView(frame:NSRect(x:0,y:0,width:420,height:160))
        let preview = Canvas()
        scroll.documentView = preview
        window.contentView?.addSubview(scroll)
        defer { window.makeFirstResponder(nil); scroll.removeFromSuperview() }
        let history = Tab()
        history.visit("https://search.test/results")
        history.visit("https://search.test/redirect")
        history.visit("https://library.test/article",replacing:true)
        guard history.history == ["hive:home","https://search.test/results","https://library.test/article"],
              history.index == 2 else { fail("Unexpected intermediate page in history") }
        let input = Run(videoURL:nil, banner:nil, visual:nil, accent:nil, menu:nil, target:1, textLines:nil, medium:nil,
                        tracks:[], kind:"input", data:"", href:"", color:"", size:"", anchor:"",
                        align:"", family:"", image:"", indent:0, bold:false, italic:false, mono:false, pre:false)
        preview.show([input],images:[:],scale:1,provisional:true)
        guard let field = preview.subviews.compactMap({$0 as? NSTextField}).first,
              window.makeFirstResponder(field),
              let editor = field.currentEditor() as? NSTextView else { fail("Missing early editor") }
        editor.insertText("Bibliotek",replacementRange:NSRange(location:NSNotFound,length:0))
        let selection = NSRange(location:2,length:3)
        editor.setSelectedRange(selection)
        preview.show([input],images:[:],scale:1,completing:true)
        guard !preview.waitingForImages, field.currentEditor() === editor,
              editor.string == "Bibliotek", editor.selectedRange() == selection,
              field.superview === preview else { fail("Final frame replaced the input or selection") }
        print("PASS early input, focus and selection survive final image frame")
    }

    private func testInertChildFrame(in window: NSWindow) {
        func run(_ kind:String, _ data:String, frame:String? = nil) -> Run {
            var value: [String:Any] = ["target":-1,"tracks":[],"kind":kind,"data":data,
                "href":"","color":"inherit","size":"16px","anchor":"","align":"start",
                "family":"","image":"","indent":0,"bold":false,"italic":false,"mono":false,"pre":false]
            if let frame { value["frame"] = frame }
            let bytes = try! JSONSerialization.data(withJSONObject:value)
            return try! JSONDecoder().decode(Run.self,from:bytes)
        }
        let scroll = NSScrollView(frame:NSRect(x:0,y:0,width:420,height:180))
        let preview = Canvas()
        scroll.documentView = preview
        window.contentView?.addSubview(scroll)
        defer { window.makeFirstResponder(nil); scroll.removeFromSuperview() }
        let long = String(repeating:"CHILD CONTENT ",count:40)
        let child = ChildFrame(width:80,height:40,runs:[run("text",long)],images:[:])
        preview.show([run("text","PARENT BEFORE"),run("frame","",frame:"1:1"),
                      run("text","PARENT AFTER")],images:[:],frames:["1:1":child],scale:1)
        guard let viewport = preview.subviews.compactMap({$0 as? NSScrollView}).first,
              let childCanvas = viewport.documentView as? Canvas else { fail("Missing isolated child frame surface") }
        let visible = viewport.documentVisibleRect
        guard abs(viewport.frame.width - 80) < 1, abs(viewport.frame.height - 40) < 1,
              visible.width <= 80, visible.height <= 40,
              childCanvas.contentExtentHeight > visible.height,
              viewport.hitTest(NSPoint(x:40,y:20)) == nil, !viewport.acceptsFirstResponder,
              childCanvas.hitTest(NSPoint(x:40,y:20)) == nil, !childCanvas.acceptsFirstResponder else {
            fail("Child frame is not clipped or inert: viewport \(viewport.frame.size), visible \(visible.size), content \(childCanvas.contentExtentHeight)")
        }
        guard preview.find("PARENT AFTER"), let after=preview.matchBounds,
              after.minY >= viewport.frame.maxY else { fail("Child frame does not bound parent flow") }
        print("PASS child frame is clipped to 80×40, inert and bounded in parent flow")
    }

    private func searchField(on page: Page, in canvas: Canvas, value: String) -> NSTextField? {
        let fields = canvas.subviews.compactMap { $0 as? NSTextField }.filter { field in
            guard let control = page.controls[String(field.tag)], control.kind == "search",
                  field.stringValue == value, field.isEnabled, field.isEditable,
                  !field.isHiddenOrHasHiddenAncestor, field.action != nil else { return false }
            if control.form >= 0 {
                return control.name == "s" && page.submitTargets?[String(control.form)] != nil
            }
            // After Back the page may restore the submitted query in a scripted input.
            // Never use an unrelated empty field or a draft left over from the first edit.
            return !value.isEmpty && control.form == -1 && control.name.isEmpty &&
                page.interactive && page.javascript == "active" &&
                page.runs.contains { $0.kind == "input" && $0.target == field.tag && $0.data == value }
        }
        return fields.count == 1 ? fields[0] : nil
    }

    private func resultSummary(_ text: String) -> String? {
        guard text.contains("Sökresultat"), !text.contains("Din sökning gav inga träffar") else { return nil }
        // The current summary is a separate paragraph. Match its full positive
        // count so Find can't jump to the page heading, a snippet or a zero state.
        if text.contains("sökresultat hittades.") {
            guard let range = text.range(of:#"(?m)^[1-9][0-9]* sökresultat hittades\.$"#,options:.regularExpression) else { return nil }
            return String(text[range])
        }
        return text.contains("träffar på") ? "träffar på" : nil
    }

    private func submitSearch(_ query: String, in field: NSTextField) {
        field.scrollToVisible(field.bounds)
        guard let submit = field.action, let window = field.window, window.makeFirstResponder(field),
              let editor = field.currentEditor() as? NSTextView else { fail("Search field is not editable") }
        editor.insertText(query, replacementRange:NSRange(location:0,length:editor.string.utf16.count))
        guard editor.string == query, NSApp.sendAction(submit,to:field.target,from:field) else {
            fail("Could not submit search")
        }
    }

    private func resultLink(_ query: String, on page: Page, canvas: Canvas, text: String,
                            restoring: Bool = false) -> (href: String, box: CGRect) {
        let site = "https://www.trelleborg.se"
        guard page.httpStatus == 200, Workspaces.site(page.address) == site,
              URLComponents(string:page.address)?.queryItems?.filter({ $0.name == "s" }).map(\.value) == [query],
              let marker = resultSummary(text),
              marker == "träffar på" || page.runs.contains(where: {
                  $0.kind == "text" && $0.href.isEmpty && $0.data.trimmingCharacters(in:.whitespacesAndNewlines) == marker
              }),
              text.lowercased().components(separatedBy:query).count > 2 else {
            fail("Wrong address or no populated results for \(query)")
        }
        let viewport = canvas.visibleRect
        guard canvas.find(marker), let summary = canvas.matchBounds,
              summary.intersects(canvas.visibleRect), restoring || summary.intersects(viewport) else {
            fail("Missing summary or initial results outside the viewport")
        }
        // Only click same-site article links below the summary. Ignore the menu,
        // external services, query strings, downloads and administrative paths.
        for run in page.runs where run.kind == "text" && run.data.localizedCaseInsensitiveContains(query) {
            guard !restoring || run.href == expectedHit,
                  Workspaces.site(run.href) == site, let url = URLComponents(string:run.href),
                  url.query == nil, url.fragment == nil, url.path.localizedCaseInsensitiveContains(query),
                  url.percentEncodedPath.range(of:#"^/(?!wp-|search/)(?:[a-z0-9-]+/)+$"#,options:.regularExpression) != nil,
                  let box = canvas.linkBounds(for:run,below:summary.maxY) else { continue }
            if restoring && !viewport.contains(CGPoint(x:box.midX,y:box.midY)) {
                fail("Back did not restore the clicked result in the viewport")
            }
            return (run.href,box)
        }
        fail("No matching clickable article below the results summary for \(query)")
    }

    private func hasAccessPrompt(_ text: String) -> Bool {
        ["verify your age", "age verification required", "confirm your age", "i am 18",
         "i am over 18", "age restricted", "verifiera din ålder", "bekräfta din ålder",
         "sign in to continue", "log in to continue", "verify you are human", "captcha"].contains {
            text.localizedCaseInsensitiveContains($0)
        }
    }

    func tick() {
        let app = NSApplication.shared
        let views = app.windows.compactMap(\.contentView).flatMap(descendants)
        if let message = views.compactMap({$0 as? NSTextField}).first(where:{
            !$0.isHidden && $0.stringValue.hasPrefix("Sidan kunde inte öppnas.")
        }) {
            if firstCard { exit(20) }
            if step >= 100 { print("MEDIA navigation unavailable at step \(step)"); exit(0) }
            fail("Navigation failed on public test page: " + (message.toolTip ?? message.stringValue))
        }
        if Date() > deadline {
            if firstCard { exit(step == 104 ? 25 : 26) }
            if step >= 100 { print("MEDIA timeout at step \(step)"); exit(0) }
            // Hidden controls contain stale notices and sometimes user input.
            // Report the actual settled frame without echoing any field values.
            if let page = (app.delegate as? Browser)?.settledPage {
                fail("Timed out after load. HTTP \(page.httpStatus ?? 0), JS \(page.javascript), errors \(page.scriptErrors), runs \(page.runs.count), fields \(page.controls.count).")
            }
            fail("Timed out before the document and its viewport settled.")
        }
        guard let browser = app.delegate as? Browser,
              let canvas = views.compactMap({$0 as? Canvas}).first,
              let palette = views.compactMap({$0 as? NSTextField}).first(where: {$0.identifier?.rawValue == "QueenHiveCommandPalette"}),
              let menu = app.mainMenu?.item(withTitle:"Navigering")?.submenu else { return }
        let text = canvas.accessibilityValue() as? String ?? ""
        if (firstCard || watch) && (!browser.isGuest || hasAccessPrompt(text)) {
            if firstCard { exit(21) }
            print("MEDIA watch access-stop")
            exit(0)
        }
        func click(_ title: String) {
            guard let item = menu.item(withTitle:title), let action = item.action,
                  app.sendAction(action,to:item.target,from:item) else { fail("Unavailable menu action \(title)") }
        }
        func openWatchControl() {
            // This independent navigation must never count as a search result click.
            print("MEDIA watch route direct control")
            click("Öppna webbsida…")
            palette.stringValue = watchAddress
            guard let submit = palette.action else { fail("Missing video address action") }
            _ = app.sendAction(submit,to:palette.target,from:palette)
            step = 102
        }
        func hit(_ box: CGRect) {
            guard let window = canvas.window else { fail("Missing canvas window") }
            let point = canvas.convert(CGPoint(x: box.midX, y: box.midY), to: nil)
            guard let event = NSEvent.mouseEvent(with: .leftMouseDown, location: point, modifierFlags: [],
                timestamp: 0, windowNumber: window.windowNumber, context: nil, eventNumber: 1, clickCount: 1, pressure: 1) else {
                fail("Could not create click")
            }
            canvas.mouseDown(with: event)
        }
        func hit(_ text: String) {
            guard canvas.find(text), let box = canvas.matchBounds else { fail("Missing clickable text") }
            hit(box)
        }
        switch step {
        case -6:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            click("Öppna webbsida…")
            palette.stringValue = "https://mdn.github.io/learning-area/html/multimedia-and-embedding/video-and-audio-content/extra-video-features.html"
            guard let submit = palette.action else { fail("Missing page address action") }
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case -5:
            guard let page = browser.settledPage, page.address.hasSuffix("/extra-video-features.html") else { return }
            guard page.httpStatus == 200, page.runs.filter({ $0.videoURL != nil }).count == 1,
                  let poster = canvas.posterBounds else { fail("Missing MDN video target") }
            capture(canvas.window?.contentView,"mdn-inline-poster")
            hit(poster)
        case -4:
            guard let window = canvas.window, let box = canvas.posterBounds,
                  let surface = canvas.subviews.first(where:{ $0.identifier?.rawValue == "QueenHiveMovieSurface" }),
                  let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
                  layer.isReadyForDisplay, let player = layer.player, let item = player.currentItem,
                  movieStep != .capturing else { return }
            guard surface.frame == box else { fail("Player moved off the video") }
            if movieStep == .playing {
                guard player.rate > 0, player.currentTime().seconds > 0.6,
                      descendants(surface).contains(where:{ $0.toolTip == "Pausa" }) else { return }
                captureMovie(window,layer:layer,playing:true,embedded:true)
                return
            }
            guard let expand = surface.subviews.compactMap({$0 as? NSButton}).first(where:{$0.toolTip == "Helskärm"}) else {
                fail("No fullscreen action")
            }
            expand.performClick(nil)
            guard let full = surface.window, full !== window, full.contentView === surface else { fail("Fullscreen refused") }
            full.sendEvent(NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags:[], timestamp:0,
                windowNumber:full.windowNumber, context:nil, characters:"", charactersIgnoringModifiers:"",
                isARepeat:false, keyCode:53)!)
            guard surface.superview === canvas, surface.frame == box, player.currentItem === item,
                  layer.player === player else { fail("Fullscreen restarted the film") }
            click("Bakåt")
            guard surface.superview == nil, player.currentItem == nil else { fail("Player survived Back") }
            movieStep = .playing
            print("PASS MDN poster, inline frames, fullscreen, Escape and Back")
        case -3:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            click("Öppna webbsida…")
            palette.stringValue = "https://mdn.github.io/shared-assets/videos/flower.mp4"
            guard let submit = palette.action else { fail("Missing video address action") }
            _ = app.sendAction(submit, to:palette.target, from:palette)
        case -2:
            guard let panel = app.windows.first(where: { $0.title == "Video – Queen’s Hive" }),
                  let root = panel.contentView, let screen = panel.screen,
                  descendants(root).contains(where: { $0.identifier?.rawValue == "QueenHiveTimeline" && (($0 as? NSSlider)?.doubleValue ?? 0) > 0 }) else { return }
            if panel.frame != screen.frame && deadline.timeIntervalSinceNow > 38 { return }
            guard panel.frame == screen.frame else { fail("Video does not fill screen") }
            guard movieStep != .capturing,
                  let layer = root.subviews.compactMap({ $0.layer as? AVPlayerLayer }).first,
                  layer.isReadyForDisplay, let player = layer.player else { return }
            if movieStep == .playing {
                guard player.rate > 0, player.currentTime().seconds >= 0.6,
                      descendants(root).contains(where: { $0.toolTip == "Pausa" }) else { return }
                captureMovie(panel, layer:layer, playing:true)
                return
            }
            if movieStep == .paused {
                guard player.rate == 0, descendants(root).contains(where: { $0.toolTip == "Spela" }) else { return }
                captureMovie(panel, layer:layer, playing:false)
                return
            }
            panel.sendEvent(NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags: [],
                timestamp:0, windowNumber:panel.windowNumber, context:nil, characters:"",
                charactersIgnoringModifiers:"", isARepeat:false, keyCode:53)!)
            guard !panel.isVisible else { fail("Escape did not close video") }
            print("PASS MDN MP4 through address field, packaged host and native player")
        case -1:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            guard app.mainMenu?.item(withTitle:"Anslutning")?.submenu?.items.last?.state == .on else { fail("Fresh tabs need compatibility mode") }
            click("Öppna webbsida…")
            palette.stringValue = "https://mdn.github.io/learning-area/javascript/apis/document-manipulation/shopping-list-finished.html"
            guard let submit = palette.action else { fail("Missing navigation action") }
            _ = app.sendAction(submit, to: palette.target, from: palette)
            step = 10
        case 0:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            guard let window = canvas.window else { fail("Missing main window") }
            var stream = PageFrames(limit:4)
            let first = Data("åä".utf8)
            guard stream.append(first.prefix(1)) == [],
                  stream.append(first.dropFirst()) == [],
                  stream.append(Data("\nxyz\nx".utf8)) == [first, Data("xyz".utf8)],
                  stream.append(Data("1234".utf8)) == nil else {
                fail("Split UTF-8, multiple frames or per-message byte limit")
            }
            testProgressiveInput(in:window)
            testInertChildFrame(in:window)
            testFilters(in:window)
            testReplacedPlayback(browser)
            testSearchRecovery(browser,views,palette,click)
            testDocumentHistory(browser,click)
            testStandaloneSearch(browser,canvas:canvas)
            let example = Tab()
            example.recordFailure("CERTIFICATE_VERIFY_FAILED",description:"certificate")
            guard !example.canChooseConnection else { fail("Unexpected certificate retry") }
            example.recordFailure("SSLV3_ALERT_HANDSHAKE_FAILURE",description:"negotiation")
            guard example.canChooseConnection, example.mode == .strict else { fail("Policy changed without consent") }
            example.error = nil
            guard !example.canChooseConnection else { fail("Stale connection action") }
            guard let root = canvas.window?.contentView as? ChromeRoot,
                  let desk = app.mainMenu?.item(withTitle:"Arbetsyta")?.submenu,
                  let pin = desk.item(withTitle:"Fäst eller dölj flikfältet"), let action = pin.action,
                  let scroll = canvas.enclosingScrollView else { fail("Missing workspace chrome") }
            guard let shelf = root.subviews.first(where: { $0.identifier?.rawValue == "QueenHiveTabShelf" }) else {
                fail("Missing tab shelf")
            }
            guard canvas.accessibilityCustomActions()?.map({ $0.name }).contains("Sök eller skriv en webbadress") == true else {
                fail("Missing accessibility action on the start page")
            }
            guard canvas.find("Visa öppna flikar"), let first = canvas.matchBounds,
                  canvas.find("Ny flik"), let second = canvas.matchBounds else { fail("Missing home links") }
            let width = scroll.contentSize.width
            let content = min(528,width-40)
            guard abs(second.midX - first.midX - (content+12)/2) < 2 else { fail("Centered action geometry") }
            root.move(nil)
            root.layoutSubtreeIfNeeded()
            guard shelf.isHidden else { fail("Tab shelf remains visible away from the edge") }
            guard abs(scroll.frame.width-root.bounds.width)<1 else {
                fail("Viewport width \(scroll.frame.width), window content width \(root.bounds.width)")
            }
            guard scroll.autohidesScrollers && abs(scroll.contentSize.width-root.bounds.width)<1 else {
                fail("Scroll bar reserves width. Viewport \(scroll.contentSize.width), window \(root.bounds.width), style \(scroll.scrollerStyle.rawValue)")
            }
            root.move(.zero)
            guard shelf.isHidden else { fail("Lower corner activated the tab shelf") }
            _ = canvas.find("")
            capture(root,"new-tab")
            root.move(CGPoint(x:3,y:root.bounds.midY))
            guard shelf.isHidden == false else { fail("Shelf did not reveal at the edge") }
            root.move(nil)
            _ = app.sendAction(action,to:pin.target,from:pin)
            guard shelf.isHidden == false else { fail("Shelf did not pin") }
            _ = app.sendAction(action,to:pin.target,from:pin)
            guard shelf.isHidden == true else { fail("Shelf did not hide") }
            hit("Sök eller skriv en webbadress")
            guard !palette.isHidden else { fail("Home action did not open palette") }
            root.layoutSubtreeIfNeeded()
            guard let box = palette.superview, abs(box.frame.midY-scroll.frame.midY) < 1,
                  abs(box.frame.midX-scroll.frame.midX) < 1 else { fail("Address field is off-center") }
            capture(root,"address")
            guard navigationChoices("trelleborg.se",tabs:[]).first?.target == "https://trelleborg.se",
                navigationChoices("http://example.org",tabs:[]).first?.target == "https://example.org",
                navigationChoices("https://a@example.org",tabs:[]).isEmpty,
                navigationChoices("röda hus",tabs:[]).first?.target == "https://www.mojeek.com/search?q=r%C3%B6da%20hus",
                navigationChoices("token=secret",tabs:[]).isEmpty,
                navigationChoices("a@example.org",tabs:[]).isEmpty else { fail("Address and search dispatch") }
            guard let providers = menu.item(withTitle:"Välj sökmotor")?.submenu,
                  let picker = box.subviews.compactMap({$0 as? NSPopUpButton}).first,
                  let initial = picker.titleOfSelectedItem,
                  providers.items.map(\.title) == ["Mojeek","Qwant","DuckDuckGo","Google"] else {
                fail("Missing search settings")
            }
            palette.stringValue = "röda hus"
            for provider in SearchProvider.allCases {
                guard let entry = providers.item(withTitle:provider.rawValue), let action = entry.action,
                      app.sendAction(action,to:entry.target,from:entry),
                      picker.titleOfSelectedItem == provider.rawValue, entry.state == .on,
                      providers.items.filter({$0.state == .on}).count == 1,
                      !palette.isHidden, palette.stringValue == "röda hus",
                      navigationChoices("röda hus",tabs:[],provider:provider).first?.target == provider.address(for:"röda hus")
                      else { fail("Provider switch changed the query, opened a page or used the wrong provider") }
            }
            picker.selectItem(withTitle:initial)
            guard let choose = picker.action, app.sendAction(choose,to:picker.target,from:picker),
                  providers.item(withTitle:initial)?.state == .on else { fail("Provider picker failed") }
            click("Sök på sidan…")
            guard picker.isHidden else { fail("Page search must stay local") }
            click("Ny flik")
            guard !palette.isHidden else { fail("Missing new-tab palette") }
            palette.stringValue = ":"
            browser.controlTextDidChange(Notification(name:NSControl.textDidChangeNotification,object:palette))
            step = 29
        case 30...32:
            guard let list = views.compactMap({$0 as? NSScrollView}).first(where:{
                $0.identifier?.rawValue == "QueenHiveSuggestions"
            }), !list.isHidden, let doc = list.documentView else { return }
            guard let window = palette.window, let root = window.contentView,
                  doc.subviews.count == 15, let last = doc.subviews.last,
                  last.accessibilityLabel() == "Kompatibel anslutning, Tillåt även klassiskt nyckelutbyte",
                  let submit = palette.action else { fail("Missing local commands or accessibility labels") }
            root.layoutSubtreeIfNeeded()
            guard list.frame.minY >= 0, list.frame.maxY < palette.superview!.frame.minY else {
                fail("Suggestion list outside viewport or covering input")
            }
            func arrow(_ code: UInt16) {
                let key = code == 126 ? "\u{f700}" : "\u{f701}"
                // Let the application event loop deliver the key through
                // the same local monitor used by physical keyboard events.
                app.postEvent(NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags: [.function, .numericPad],
                    timestamp:ProcessInfo.processInfo.systemUptime, windowNumber:window.windowNumber, context:nil,
                    characters:key, charactersIgnoringModifiers:key, isARepeat:false, keyCode:code)!,atStart:false)
            }
            // The timer can fire again before AppKit dispatches a queued arrow,
            // especially after capturing a large window. Never resend the key.
            let expected = step == 31 ? doc.subviews.count - 1 : 0
            let selected = doc.subviews.filter { $0.isAccessibilitySelected() }
            guard selected.count == 1, selected[0] === doc.subviews[expected] else {
                if deadline.timeIntervalSinceNow < 35 {
                    fail("Expected one selected command at row \(expected), got \(selected.map { $0.tag })")
                }
                return
            }
            if step == 30 {
                capture(root,"commands-start")
                arrow(126)
            } else if step == 31 {
                capture(root,"commands-end")
                guard doc.visibleRect.contains(last.frame) else {
                    fail("Last command \(last.frame) outside \(doc.visibleRect)")
                }
                arrow(125)
            } else {
                capture(root,"commands")
                guard let first = doc.subviews.first, doc.visibleRect.contains(first.frame) else {
                    fail("First command outside \(doc.visibleRect)")
                }
                print("PASS command selection, accessibility and wraparound in both directions")
                step = 0
                palette.stringValue = "hive:keys"
                _ = app.sendAction(submit,to:palette.target,from:palette)
            }
        case 1:
            guard text.contains("föregående flik"), palette.isHidden else { return }
            guard canvas.find("Öppna"), !canvas.find("ord-som-saknas-123") else { fail("Text search failed") }
            click("Bakåt")
        case 2:
            guard text.contains("Ny flik") else { return }
            click("Framåt")
        case 3:
            guard text.contains("föregående flik") else { return }
            click("Stäng flik")
        case 4:
            guard text.contains("Ny flik") else { return }
            click("Öppna stängd flik")
        case 5:
            guard text.contains("föregående flik") else { return }
            click("Öppna webbsida…")
            palette.stringValue = "hive:engine"
            guard let submit = palette.action else { fail("No palette action") }
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case 6:
            guard text.contains("Antal klick 0") else { return }
            guard canvas.find("JavaScript"), let left = canvas.matchBounds,
                  canvas.find("Dokumentet"), let right = canvas.matchBounds,
                  abs(left.minY - right.minY) < 1, abs((right.minX - left.minX) - 244) < 2 else { fail("Mixed grid columns have incorrect geometry") }
            hit("Räkna ett klick")
        case 7:
            guard text.contains("Antal klick 1") else { return }
            hit("Räkna ett klick")
        case 8, 10:
            if step == 8 {
                guard text.contains("Antal klick 2") else { return }
            } else {
                // Check the editor notice before the next layout can dismiss it.
                guard text.contains("Skript fungerar"), canvas.window?.attachedSheet == nil,
                      views.contains(where: { !$0.isHidden && ($0 as? NSTextField)?.stringValue == "Skriptet kördes." }) else { return }
                print("PASS native launch, Bee paint, palette, search, tabs, history, grid geometry and repeated JS clicks and the native script editor")
                step = 21
            }
            guard let studio = app.mainMenu?.item(withTitle:"Arbetsyta")?.submenu?.item(withTitle:"Skript och sidstil…"),
                  let action = studio.action else { fail("Missing script editor") }
            let start = ProcessInfo.processInfo.systemUptime
            _ = app.sendAction(action, to:studio.target, from:studio)
            let seconds = ProcessInfo.processInfo.systemUptime - start
            guard seconds < 8, canvas.window?.attachedSheet?.title == "Skript och sidstil" else {
                fail("Script editor failed to open promptly (\(seconds) s)")
            }
            print("Script editor opened in \(Int(seconds*1000)) ms")
        case 9, 22:
            guard let panel = canvas.window?.attachedSheet?.contentView else { return }
            let controls = descendants(panel)
            guard let editor = controls.compactMap({ $0 as? NSTextView }).first(where: { $0.isEditable }),
                  let run = controls.compactMap({ $0 as? NSButton }).first(where: { $0.title == "Kör JavaScript en gång" }) else {
                fail("Missing JavaScript editor or Run button")
            }
            if step == 22 {
                browser.observeScroll = { [weak self] y in self?.scrollRequests.append(y) }
            }
            editor.string = step == 9 ? "document.getElementById('count').textContent = 'Skript fungerar'" : """
                for (let i=0; i<120; i++) {
                    const p = document.createElement('p');
                    p.textContent = 'Rad ' + i;
                    document.body.appendChild(p);
                }
                window.scrollTo(0,120);
                document.title = innerHeight + "/" + scrollY;
                """
            run.performClick(nil)
        case 23:
            guard let page = browser.settledPage, page.runs.count > 300, canvas.window?.attachedSheet == nil else { return }
            guard page.scriptErrors == 0, text.contains("Rad 119"), let scroll = canvas.enclosingScrollView else {
                fail("The long viewport fixture did not render")
            }
            guard page.title == String(Int(scroll.contentSize.height)) + "/120" else {
                fail("Incorrect script viewport height or scroll position")
            }
            let y = scroll.contentView.bounds.origin.y
            guard scrollRequests == [120], abs(y - 120) < 1 else {
                fail("Scroll requests \(scrollRequests), clip \(y), document \(canvas.frame.height), viewport \(scroll.contentSize.height)")
            }
            print("Scroll requests \(scrollRequests), clip \(y), document \(canvas.frame.height), viewport \(scroll.contentSize.height)")
            print("PASS native viewport height and script-requested scroll position")
            guard let window = canvas.window else { fail("Missing local player host") }
            let file: URL
            do { file = try bufferedFixture() }
            catch { fail("Missing local transport fixture") }
            localTransport.present(file:file,from:window,muted:true)
        case 24:
            guard movieStep != .capturing, let panel = localTransport.window, let surface = panel.contentView,
                  let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
                  let player = layer.player, let item = player.currentItem, layer.isReadyForDisplay,
                  player.timeControlStatus == .playing, item.currentTime().seconds >= 0.6 else { return }
            guard player.isMuted, !item.tracks.contains(where: { $0.assetTrack?.mediaType == .audio }) else {
                fail("Unexpected local fixture or mute state")
            }
            movieStep = .capturing
            Task { @MainActor in
                if #available(macOS 14.4, *) {
                    do {
                        guard let png = try await self.movingPNG(panel,surface:surface,layer:layer,item:item,authorized:{
                            panel.parent === canvas.window && self.localTransport.window === panel
                        }) else { self.fail("No moving custom-controlled video") }
                        self.savePNG(png,"local-custom-player")
                    } catch { self.fail("Custom-controlled video capture: \(error)") }
                }
                await self.checkTransport(panel,layer:layer,item:item,canvas:canvas)
                self.localTransport.close()
                print("PASS local H.264, no audio track, pause, seek while paused, resume and gain")
                guard let host = canvas.window else { self.fail("Missing host window") }
                do {
                    try await self.checkSelectedMovie(in:host)
                    try await self.checkGrowingMovie(in:host)
                } catch { self.fail("Local playback: \(error)") }
                exit(0)
            }
            return
        case 11:
            guard text.contains("My shopping list") else { return }
            guard let field = canvas.subviews.compactMap({$0 as? NSTextField}).first,
                  let window = field.window else { fail("Missing public text field") }
            window.makeFirstResponder(field)
            guard let editor = field.currentEditor() as? NSTextView else { fail("Missing field editor") }
            editor.insertText("Crownboard Mac", replacementRange: NSRange(location: NSNotFound,length: 0))
            hit("Add item")
        case 12:
            guard text.contains("Crownboard Mac"), text.contains("Delete") else { return }
            capture(canvas.window?.contentView,"mdn-added")
            hit("Delete")
        case 13:
            guard text.contains("My shopping list"), !text.contains("Crownboard Mac"), !text.contains("Delete") else { return }
            print("PASS public MDN: native text entry, Add and Delete")
            capture(canvas.window?.contentView,"mdn-removed")
            click("Öppna webbsida…")
            palette.stringValue = "https://mdn.github.io/learning-area/javascript/oojs/json/heroes-finished.html"
            guard let submit = palette.action else { fail("Missing navigation action") }
            _ = app.sendAction(submit, to:palette.target, from:palette)
        case 14:
            guard ["Super Hero Squad","Molecule Man","Madame Uppercut","Eternal Flame"].allSatisfy(text.contains) else { return }
            print("PASS public MDN: asynchronous JSON, three DOM cards and native paint")
            capture(canvas.window?.contentView,"mdn-heroes")
            click("Öppna webbsida…")
            palette.stringValue = "trelleborg.se"
            guard let submit = palette.action else { fail("Missing navigation action") }
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case 15:
            guard !canvas.waitingForImages, text.contains("Barn och utbildning"), text.contains("Trafik och resor") else { return }
            guard palette.isHidden, let root = canvas.window?.contentView,
                  canvas.bounds.width >= root.bounds.width * 0.97 else { fail("Narrow website viewport") }
            guard let window = canvas.window else { fail("Missing window") }
            NotificationCenter.default.addObserver(forName:NSWindow.didEnterFullScreenNotification,object:window,queue:.main) { [weak self] _ in
                self?.entered = true
            }
            window.toggleFullScreen(nil)
        case 16:
            guard let window = canvas.window, let screen = window.screen,
                  window.styleMask.contains(.fullScreen),
                  let root = window.contentView, let scroll = canvas.enclosingScrollView else { return }
            let width = screen.frame.width
            if !entered && deadline.timeIntervalSinceNow > 38 { return }
            root.layoutSubtreeIfNeeded()
            guard let page = browser.settledPage else { return }
            let site = Workspaces.site(page.address)
            guard site == "https://trelleborg.se" || site == "https://www.trelleborg.se" else { fail("Unexpected municipal origin") }
            print("Screen, window, root, scroll, canvas:",width, window.frame.width, root.bounds.width,scroll.contentSize.width,canvas.bounds.width)
            guard [window.frame.width, root.bounds.width,scroll.contentSize.width,canvas.bounds.width].allSatisfy({abs($0-width)<2}),
                  abs(window.frame.minX-screen.frame.minX)<2 else { fail("Fullscreen letterboxing") }
            guard let chrome = root as? ChromeRoot,
                  let shelf = root.subviews.first(where: { $0.identifier?.rawValue == "QueenHiveTabShelf" }) else { fail("Missing fullscreen controls") }
            chrome.move(CGPoint(x:3,y:root.bounds.midY))
            guard !shelf.isHidden else { fail("Fullscreen tabs unavailable") }
            chrome.move(CGPoint(x:width/2,y:root.bounds.midY))
            guard shelf.isHidden else { fail("Tabs cover the fullscreen page") }
            if !FileManager.default.fileExists(atPath:".build/fullscreen.png") {
                if let rep = root.bitmapImageRepForCachingDisplay(in:root.bounds) {
                    root.cacheDisplay(in:root.bounds,to:rep)
                    try? rep.representation(using:.png,properties:[:])?.write(to:URL(fileURLWithPath:".build/fullscreen.png"))
                }
            }
            // The input has 24pt leading padding, a 10pt gap and a 110pt submit button.
            print("Search fields:",canvas.subviews.compactMap { ($0 as? NSTextField)?.frame }, "menu visible:", text.contains("Stäng"))
            if let styles = page.styleResources {
                print("Top-level styles initial/ready/admitted/loaded/failed:",styles.initial,styles.ready,
                      styles.admitted,styles.loaded,styles.failed)
            }
            if let projection = page.styleProjection {
                print("CSS projection source/rules/declarations:",projection.source_rules,
                      projection.emitted_rules,projection.emitted_declarations)
            }
            let languagePanelVisible = page.runs.contains {
                $0.kind == "text" && $0.data.trimmingCharacters(in:.whitespacesAndNewlines) == "Choose language"
            }
            if languagePanelVisible { fail("Closed language panel occupies the page") }
            guard palette.isHidden, text.contains("Barn och utbildning"), !text.contains("Stäng"),
                  let field = searchField(on:page,in:canvas,value:""),
                  field.frame.width >= 300, abs(field.frame.midX+48-width/2)<3 else { return }
            guard canvas.bounds.height>scroll.contentSize.height else { fail("Missing content below fold") }
            canvas.scroll(NSPoint(x:0,y:100))
            guard scroll.contentView.bounds.minY > 0 else { fail("Scrolling failed") }
            canvas.scroll(NSPoint.zero)
            print("PASS public trelleborg.se from bare hostname in full-width viewport")
            chrome.move(CGPoint(x:3,y:root.bounds.midY))
            guard !shelf.isHidden else { fail("Cannot reopen tabs before keyboard submission") }
            capture(root,"tabs")
            submitSearch("bibliotek", in:field)
            guard shelf.isHidden else { fail("Keyboard submission left tabs over the page") }
        case 17, 20:
            guard let page = browser.settledPage, !canvas.waitingForImages, palette.isHidden,
                  let root = canvas.window?.contentView else { return }
            guard let shelf = root.subviews.first(where: { $0.identifier?.rawValue == "QueenHiveTabShelf" }),
                  shelf.isHidden else { fail("Tab shelf obscures search results") }
            let query = step == 17 ? "bibliotek" : "bygglov"
            if step == 17, let rep = root.bitmapImageRepForCachingDisplay(in:root.bounds) {
                root.cacheDisplay(in:root.bounds,to:rep)
                try? rep.representation(using:.png,properties:[:])?.write(to:URL(fileURLWithPath:".build/search-results.png"))
            }
            if let styles = page.styleResources {
                print("Top-level styles step \(step) initial/ready/admitted/loaded/failed:",styles.initial,
                      styles.ready,styles.admitted,styles.loaded,styles.failed)
            }
            if let projection = page.styleProjection {
                print("CSS projection step \(step) source/rules/declarations:",projection.source_rules,
                      projection.emitted_rules,projection.emitted_declarations)
            }
            let link = resultLink(query,on:page,canvas:canvas,text:text)
            if step == 20 { capture(root,"second-results") }
            if step == 17 {
                savedResults = page.address
            } else if link.href == expectedHit {
                fail("Second search led to the same article")
            }
            expectedHit = link.href
            if step == 17 { canvas.scroll(NSPoint(x:0,y:96)) }
            canvas.scrollToVisible(link.box)
            guard canvas.visibleRect.contains(CGPoint(x:link.box.midX,y:link.box.midY)) else { fail("Hit is off screen") }
            if step == 17 { savedResultsY = canvas.visibleRect.minY }
            hit(link.box)
        case 18, 21:
            guard let page = browser.settledPage, palette.isHidden else { return }
            let query = step == 18 ? "bibliotek" : "bygglov"
            guard page.httpStatus == 200, page.address == expectedHit, page.title.localizedCaseInsensitiveContains(query),
                  text.localizedCaseInsensitiveContains(query) else {
                fail("Click did not open the expected \(query) article with matching title and content")
            }
            if let styles = page.styleResources {
                print("Top-level styles step \(step) initial/ready/admitted/loaded/failed:",styles.initial,
                      styles.ready,styles.admitted,styles.loaded,styles.failed)
            }
            if let projection = page.styleProjection {
                print("CSS projection step \(step) source/rules/declarations:",projection.source_rules,
                      projection.emitted_rules,projection.emitted_declarations)
            }
            capture(canvas.window?.contentView,step == 18 ? "first-article" : "second-article")
            if step == 21 {
                print("PASS public search, first article, Back, second search and distinct article in the Mac window")
                exit(0)
            }
            click("Bakåt")
        case 99:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            click("Öppna webbsida…")
            palette.stringValue = "https://www.youtube.com/"
            guard let submit = palette.action else { fail("Missing navigation action") }
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case 100,101,102:
            guard let page = browser.settledPage, palette.isHidden else { return }
            guard Workspaces.site(page.address) == "https://www.youtube.com", page.httpStatus == 200,
                  page.refusal == nil else { print("MEDIA no verified same-site document"); exit(0) }
            let linked = page.runs.filter { $0.kind == "image" && !$0.image.isEmpty && !$0.href.isEmpty }
            print("MEDIA step \(step) linked images \(linked.count), players \(page.runs.filter { $0.videoURL != nil }.count)")
            if step == 102 {
                guard page.address == "https://www.youtube.com/" else { fail("Back did not restore site entry") }
                if page.siteSearch != nil {
                    guard views.contains(where: {
                        $0.identifier?.rawValue == "QueenHiveSiteSearch" && !$0.isHiddenOrHasHiddenAncestor &&
                        ($0 as? NSTextField)?.stringValue == ""
                    }) else { fail("Missing clean site form after Back") }
                }
                print("MEDIA Back restored site entry after empty search response")
                openWatchControl()
                break
            }
            if step == 101 {
                guard page.address == expectedHit else { print("MEDIA destination changed"); exit(0) }
                if let card = linked.first(where: { $0.href == watchAddress }),
                   let rect = canvas.linkBounds(for: card, below: 0) {
                    canvas.scrollToVisible(rect)
                    savedResultsY = canvas.visibleRect.minY
                    watchViaCard = true
                    print("MEDIA watch route result thumbnail")
                    hit(rect)
                    step = 102
                    break
                }
                guard page.emptyNotice != nil, let root = canvas.window?.contentView else {
                    openWatchControl()
                    break
                }
                checkSiteStop(root).performClick(nil)
                break
            }
            let query = "Big Buck Bunny Blender Foundation"
            guard page.address == "https://www.youtube.com/", let target = page.siteSearch?.address(for:query)
                else { print("MEDIA no site search offered"); exit(0) }
            guard let field = views.compactMap({ $0 as? NSTextField }).first(where: {
                $0.identifier?.rawValue == "QueenHiveSiteSearch" && !$0.isHiddenOrHasHiddenAncestor
            }) else { fail("Missing advertised site search") }
            expectedHit = target
            submitSearch(query,in:field)
        case 200:
            guard text.contains("Ny flik"), palette.isHidden else { return }
            guard browser.isGuest else { exit(21) }
            click("Öppna webbsida…")
            palette.stringValue = "https://www.pornhub.com/"
            guard let submit = palette.action else { exit(20) }
            _ = app.sendAction(submit,to:palette.target,from:palette)
        case 201:
            guard let page = browser.settledPage, palette.isHidden else { return }
            guard browser.isGuest, page.address == "https://www.pornhub.com/", page.httpStatus == 200,
                  page.refusal == nil, !hasAccessPrompt(text) else { exit(21) }
            // Only a real same-site video link with a single opaque identifier.
            // No consent actions, retries, redirects or alternative destinations.
            guard let card = page.runs.first(where: { $0.href.hasPrefix("https://www.pornhub.com/view_video.php?") })
                  else { exit(22) }
            guard card.href.range(of:#"^https://www\.pornhub\.com/view_video\.php\?viewkey=[A-Za-z0-9_-]{1,80}$"#,
                                  options:.regularExpression) != nil else { exit(29) }
            // Only another fragment of the same destination may supply the
            // hit box, never a later card or an unverified synthetic URL.
            let parts = page.runs.lazy.filter { $0.href == card.href }.prefix(16)
            guard let rect = parts.lazy.compactMap({ canvas.linkBounds(for:$0,below:0) }).first else { exit(30) }
            watchAddress = card.href
            canvas.scrollToVisible(rect)
            watchViaCard = true
            expectedHit = page.address
            savedResultsY = canvas.visibleRect.minY
            hit(rect)
            step = 102
        case 103:
            guard let page = browser.settledPage, palette.isHidden else { return }
            guard page.address == watchAddress, page.httpStatus == 200, page.refusal == nil else {
                if firstCard { exit(23) }
                print("MEDIA watch unavailable or redirected")
                exit(0)
            }
            let players = page.runs.filter { $0.videoURL != nil }
            print("MEDIA watch controls \(players.count), size limit \(page.scriptSizeLimit ?? "none")")
            guard players.count == 1, let box = canvas.posterBounds, !box.isEmpty else {
                guard watchViaCard else { exit(firstCard ? 24 : 0) }
                missingPlayer = true
                click("Bakåt")
                step = 104
                break
            }
            movieStep = .playing
            canvas.scrollToVisible(box)
            hit(box)
        case 104:
            guard movieStep != .capturing, let window = canvas.window,
                  let surface = canvas.subviews.first(where:{ $0.identifier?.rawValue == "QueenHiveMovieSurface" }),
                  let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
                  let player = layer.player, let item = player.currentItem,
                  player.timeControlStatus == .playing, layer.isReadyForDisplay,
                  player.rate > 0, player.currentTime().seconds.isFinite else { return }
            if movieStep == .playing {
                let t = player.currentTime().seconds
                guard let start = watchTime, watchItem === item else { watchTime = t; watchItem = item; return }
                guard t - start >= 0.6, surface.frame.intersects(canvas.visibleRect) else { return }
                guard let page = browser.settledPage, page.address == watchAddress, page.refusal == nil else {
                    if firstCard { exit(23) }
                    print("MEDIA watch interrupted")
                    exit(0)
                }
                let gain = player.volume, muted = player.isMuted
                watchAudio = item.tracks.contains { $0.isEnabled && $0.assetTrack?.mediaType == .audio }
                guard let expand = surface.subviews.compactMap({$0 as? NSButton}).first(where: {
                    $0.toolTip == "Helskärm" && !$0.isHiddenOrHasHiddenAncestor
                }) else { return }
                movieStep = .capturing
                expand.performClick(nil)
                guard let panel = surface.window, panel !== window, panel.contentView === surface else {
                    fail("Failed to enter fullscreen during live playback")
                }
                Task { @MainActor in
                    let start = item.currentTime().seconds
                    try? await Task.sleep(nanoseconds:350_000_000)
                    guard panel.isVisible, panel.contentView === surface, layer.isReadyForDisplay,
                          layer.player === player, player.currentItem === item, player.timeControlStatus == .playing,
                          item.currentTime().seconds > start else {
                        if self.firstCard { exit(25) }
                        print("MEDIA watch no fullscreen advancement")
                        exit(0)
                    }
                    if let png = try? await self.watchPNG(panel,surface:surface,layer:layer,item:item,canvas:canvas) {
                        self.savePNG(png,self.firstCard ? "first-card-player" : "youtube-player")
                        self.watchProof = true
                    }
                    await self.checkTransport(panel,layer:layer,item:item,canvas:canvas)
                    expand.performClick(nil)
                    guard surface.superview === canvas, layer.player === player, player.currentItem === item else {
                        self.fail("Live fullscreen did not preserve the current movie")
                    }
                    guard player.isMuted == muted, player.volume == gain else {
                        if self.firstCard { exit(35) }
                        self.fail("Fullscreen changed audio settings")
                    }
                    self.movieStep = .done
                }
                return
            }
            guard watchItem === item else { fail("Player changed after fullscreen") }
            print("MEDIA watch advancing fullscreen-return, audio track \(watchAudio), screenshot \(watchProof), pause seek resume gain-preserved,",
                  watchAudio ? "audible unverified" : "no enabled audio track")
            click("Bakåt")
        case 105:
            guard let page = browser.settledPage, palette.isHidden else { return }
            if watchViaCard {
                guard page.address == expectedHit, abs(canvas.visibleRect.minY - savedResultsY) < 1 else {
                    fail("Watch Back lost the result position")
                }
                print("MEDIA watch result restored")
            }
            if missingPlayer {
                if firstCard { exit(31) }
                print("MEDIA watch no single player, Back restored")
                exit(0)
            }
            if firstCard {
                // Only these two flags cross the guest process boundary.
                exit(40 + (watchAudio ? 2 : 0) + (watchProof ? 1 : 0))
            }
            exit(0)
        case 19:
            guard let page = browser.settledPage, palette.isHidden else { return }
            guard page.address == savedResults, savedResultsY > 0, abs(canvas.visibleRect.minY - savedResultsY) < 1 else {
                fail("Back lost the search address or scroll position")
            }
            // Find scrolls to the summary, which can be a full image above the link.
            capture(canvas.window?.contentView,"back-to-results")
            _ = resultLink("bibliotek",on:page,canvas:canvas,text:text,restoring:true)
            guard let field = searchField(on:page,in:canvas,value:"bibliotek") else {
                fail("Back did not restore the submitted search field")
            }
            submitSearch("bygglov",in:field)
        default:
            fail("Unknown test step")
        }
        FileHandle.standardError.write(Data(("Passed UI step " + String(step) + "\n").utf8))
        step += 1
        deadline = Date().addingTimeInterval(40)
    }
}

@main
struct AppSmoke {
    static func main() {
        let abc = Data("abc".utf8)
        let digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        precondition(MediaProof.approved(abc,by:digest) && MediaProof.approved(abc,by:"other,"+digest))
        precondition(!MediaProof.approved(abc,by:"") && !MediaProof.approved(abc,by:digest+"0"))
        precondition(!MediaProof.approved(Data("abcd".utf8),by:digest))
        precondition(!MediaProof.moved([0,5,9],[0,5,9]) && MediaProof.moved([0,5,9],[9,0,20]))
        let app = NSApplication.shared
        let browser = Browser()
        let probe = Probe()
        app.delegate = browser
        app.setActivationPolicy(.regular)
        let timer = Timer.scheduledTimer(withTimeInterval:0.1, repeats:true) { _ in probe.tick() }
        withExtendedLifetime((browser,timer)) { app.run() }
    }
}
