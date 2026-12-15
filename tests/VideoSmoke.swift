import AppKit
import AVFoundation

// Offline synthetic H.264 fixture. Regenerate with ffmpeg -f lavfi -i color=black:s=64x64:r=1
// -t 25 -c:v libx264 -g 1 -bsf:v filter_units=remove_types=6 -map_metadata -1 sample.mp4
private let movie = Data(base64Encoded: """
AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAAIZnJlZQAAA6RtZGF0AAAAIGWIhAS//vet34FNwys1a7pXOLSV
reQDky2wRNRWni73AAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIQF//731LfMsu4HIrYLqPei
nIyB7gwZUaJ8gb17Rs0AAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIhAX//vfUt8yy7gcitguo
96KcjIHuDBlRonyBvXtGzQAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0AAAAhZYiEBf/+99S3zLLuByK2
C6j3opyMge4MGVGifIG9e0bNAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIQF//731LfMsu4H
IrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIhAX//vfUt8yy
7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiEBf/+99S3
zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIQF//73
1LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0AAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAAIWWIhAX/
/vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiE
Bf/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFl
iIQF//731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAA
IWWIhAX//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0A
AAAhZYiEBf/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAADdG1vb3YAAABsbXZoZAAAAAAAAAAAAAAAAAAAA+gAAGGo
AAEAAAEAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAIAAAKfdHJhawAAAFx0a2hkAAAAAwAAAAAAAAAAAAAAAQAAAAAAAGGoAAAAAAAAAAAAAAAAAAAAAAABAAAAAAAA
AAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAQAAAAABAAAAAQAAAAAAAJGVkdHMAAAAcZWxzdAAAAAAAAAABAABhqAAAAAAAAQAA
AAACF21kaWEAAAAgbWRoZAAAAAAAAAAAAAAAAAAAQAAABkAAVcQAAAAAAC1oZGxyAAAAAAAAAAB2aWRlAAAAAAAAAAAAAAAA
VmlkZW9IYW5kbGVyAAAAAcJtaW5mAAAAFHZtaGQAAAABAAAAAAAAAAAAAAAkZGluZgAAABxkcmVmAAAAAAAAAAEAAAAMdXJs
IAAAAAEAAAGCc3RibAAAALpzdHNkAAAAAAAAAAEAAACqYXZjMQAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAABAAEAASAAAAEgA
AAAAAAAAARVMYXZjNjEuMTkuMTAwIGxpYngyNjQAAAAAAAAAAAAAABj//wAAADBhdmNDAWQQCv/hABRnZBAKrLiE2AiAAAAD
AIAAAAMBAgEABWjuDyyL/fj4AAAAABBwYXNwAAAAAQAAAAEAAAAUYnRydAAAAAAAAAEnAAABJwAAABhzdHRzAAAAAAAAAAEA
AAAZAABAAAAAABxzdHNjAAAAAAAAAAEAAAABAAAAGQAAAAEAAAB4c3RzegAAAAAAAAAAAAAAGQAAACQAAAAlAAAAJQAAACUA
AAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUA
AAAlAAAAJQAAACUAAAAUc3RjbwAAAAAAAAABAAAAMAAAAGF1ZHRhAAAAWW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAG1kaXJh
cHBsAAAAAAAAAAAAAAAALGlsc3QAAAAkqXRvbwAAABxkYXRhAAAAAQAAAABMYXZmNjEuNy4xMDA=

""", options: .ignoreUnknownCharacters)!

private final class VideoPage: NSView {
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }
}

@main
struct VideoSmoke {
    @MainActor static func main() throws {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: dir) }
        let file = dir.appendingPathComponent("clip.mp4")
        let alias = dir.appendingPathComponent("alias.mp4")
        let invalid = dir.appendingPathComponent("bad.mp4")
        try movie.write(to: file)
        try fm.createSymbolicLink(at: alias, withDestinationURL: file)
        try Data("#EXTM3U\nhttps://example.invalid/video.ts".utf8).write(to: invalid)
        precondition(LocalMovie.asset(URL(string:"https://example.invalid/clip.mp4")!) == nil)
        precondition(LocalMovie.asset(alias) == nil && LocalMovie.asset(invalid) == nil)
        precondition(LocalMovie.asset(file)?.referenceRestrictions == .forbidAll)
        precondition(LocalMovie.target(-5, duration: 25) == 0)
        precondition(LocalMovie.target(29, duration: 25) == 25)
        precondition(LocalMovie.target(.nan, duration: 10) == nil)
        precondition(LocalMovie.target(1, duration: .infinity) == nil)
        precondition(LocalMovie.clock(3661.9) == "1:01:01")
        print("PASS local MP4 policy, reference restrictions and seek bounds")
        if CommandLine.arguments.contains("--headless") { return }

        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.finishLaunching()
        let source = NSWindow(contentRect: NSRect(x:0,y:0,width:640,height:400),
                              styleMask: [.titled,.closable], backing: .buffered, defer: false)
        source.center()
        source.makeKeyAndOrderFront(nil)
        app.activate(ignoringOtherApps: true)
        let controller = VideoPlayerController()
        controller.present(file: file, from: source)
        guard let panel = controller.window, let root = panel.contentView, let screen = panel.screen,
              let controls = root.subviews.first(where: { $0 is NSStackView }) as? NSStackView,
              let timeline = controls.arrangedSubviews.compactMap({$0 as? NSSlider}).first else {
            fatalError("Missing video player controls (screen available: \(source.screen != nil))")
        }
        precondition(panel.frame == screen.frame, "Video frame \(panel.frame) does not match screen \(screen.frame)")
        func wait(_ reason: String, _ condition: () -> Bool) {
            let deadline = Date().addingTimeInterval(15)
            while !condition() && Date() < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.05))
            }
            precondition(condition(), "\(reason), timeline \(timeline.doubleValue)/\(timeline.maxValue), \(root.subviews.compactMap { ($0 as? NSTextField)?.stringValue })")
        }
        func key(_ code: UInt16) {
            panel.sendEvent(NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags: [],
                timestamp:0, windowNumber:panel.windowNumber, context:nil, characters:"",
                charactersIgnoringModifiers:"", isARepeat:false, keyCode:code)!)
        }
        // The local timing clip is deliberately black. Record the actual UI
        // and timestamps separately from the public film in AppSmoke.
        func captureControls(_ name: String) throws {
            root.layoutSubtreeIfNeeded()
            guard let bitmap = root.bitmapImageRepForCachingDisplay(in: root.bounds) else {
                fatalError("Missing video controls snapshot")
            }
            root.cacheDisplay(in: root.bounds, to: bitmap)
            let folder = URL(fileURLWithPath: ".build/screens", isDirectory: true)
            try fm.createDirectory(at: folder, withIntermediateDirectories: true)
            guard let png = bitmap.representation(using: .png, properties: [:]) else {
                fatalError("Video controls encoding failed")
            }
            try png.write(to: folder.appendingPathComponent("seek-" + name + ".png"), options: .atomic)
        }
        wait("Video did not play") { timeline.maxValue == 25 && timeline.doubleValue > 0 }
        key(49)
        wait("Video did not pause") { controls.arrangedSubviews.contains { $0.toolTip == "Spela" } }
        let paused = timeline.doubleValue
        try captureControls("paused")
        key(124)
        wait("Forward failed") { abs(timeline.doubleValue - paused - 10) < 0.3 }
        try captureControls("forward")
        key(123)
        wait("Back failed") { abs(timeline.doubleValue - paused) < 0.3 }
        key(46)
        precondition(controls.arrangedSubviews.contains { $0.toolTip == "Slå på ljud" })
        try captureControls("back-muted")
        key(53)
        precondition(controller.window == nil && !fm.fileExists(atPath: file.path))
        controller.present(file: invalid, from: source)
        precondition(!fm.fileExists(atPath: invalid.path))
        precondition(controller.window?.contentView?.subviews.contains {
            ($0 as? NSTextField)?.stringValue.contains("kunde inte spelas") == true && !$0.isHidden
        } == true)
        controller.close()
        controller.close()
        precondition(controller.window == nil)
        print("PASS fullscreen playback, pause, ±10s, mute, Escape, failure and file cleanup")

        try movie.write(to:file)
        let host = VideoPage(frame:source.contentView!.bounds)
        source.contentView = host
        let rect = CGRect(x:37,y:56,width:260,height:146)
        controller.present(file:file, from:source, inlineIn:host, frame:rect)
        guard let surface = host.subviews.first(where:{ $0.identifier?.rawValue == "QueenHiveMovieSurface" }),
              let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              let player = layer.player, let item = player.currentItem,
              let expand = surface.subviews.compactMap({$0 as? NSButton}).first(where:{$0.toolTip == "Helskärm"})
              else { fatalError("Missing embedded player") }
        func event(_ code: UInt16, in window: NSWindow) -> NSEvent {
            NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags:[], timestamp:0,
                windowNumber:window.windowNumber, context:nil, characters:"", charactersIgnoringModifiers:"",
                isARepeat:false, keyCode:code)!
        }
        precondition(controller.isInline && controller.window == nil && surface.frame == rect)
        wait("Embedded clip did not start") { timeline.maxValue == 25 && timeline.doubleValue > 0 && layer.isReadyForDisplay }
        precondition(source.makeFirstResponder(host))
        precondition(!controller.handleInlineKey(event(49,in:source)) && player.rate > 0)
        precondition(source.makeFirstResponder(surface))
        precondition(controller.handleInlineKey(event(49,in:source)))
        wait("Embedded pause") { player.rate == 0 && controls.arrangedSubviews.contains { $0.toolTip == "Spela" } }
        precondition(controller.handleInlineKey(event(124,in:source)))
        wait("Embedded seek") { timeline.doubleValue >= 10 }
        let position = player.currentTime().seconds
        let muted = player.isMuted
        try captureControls("inline-260")
        func checkStrip(_ minSeekWidth: CGFloat) {
            let buttons = controls.arrangedSubviews.compactMap { $0 as? NSButton }
            precondition(surface.bounds.contains(controls.frame) && timeline.frame.width >= minSeekWidth,
                         "Player \(surface.bounds), strip \(controls.frame), seek \(timeline.frame)")
            precondition(buttons.count == 4 && buttons.allSatisfy { !$0.isHidden && $0.frame.width >= 28 })
        }
        checkStrip(44)
        expand.performClick(nil)
        guard let full = controller.window, let display = full.screen else { fatalError("No fullscreen window") }
        precondition(!controller.isInline && full.frame == display.frame && full.contentView === surface)
        precondition(expand.toolTip == "Lämna helskärm" && layer.player === player && player.currentItem === item)
        let resized = CGRect(x:10,y:15,width:608,height:342)
        controller.updateInlineFrame(resized)
        full.sendEvent(event(53,in:full))
        precondition(controller.isInline && surface.superview === host && surface.frame == resized)
        precondition(layer.player === player && player.currentItem === item && player.rate == 0 && player.isMuted == muted)
        precondition(abs(player.currentTime().seconds - position) < 0.1 && fm.fileExists(atPath:file.path))
        try captureControls("inline-returned")
        controller.updateInlineFrame(CGRect(x:10,y:10,width:204,height:115))
        try captureControls("inline-small")
        checkStrip(44)
        precondition(controller.handleInlineKey(event(3,in:source)))
        guard let again = controller.window else { fatalError("Fullscreen shortcut") }
        surface.layoutSubtreeIfNeeded()
        checkStrip(100)
        precondition(controls.arrangedSubviews.compactMap { $0 as? NSButton }.allSatisfy { $0.frame.width == 44 })
        again.sendEvent(event(3,in:again))
        precondition(controller.isInline && surface.superview === host && player.currentItem === item)
        precondition(controller.handleInlineKey(event(53,in:source)))
        precondition(!controller.isInline && surface.superview == nil && !fm.fileExists(atPath:file.path))
        print("PASS embedded player, focus, seek, fullscreen round trips and file lifetime")
    }
}
