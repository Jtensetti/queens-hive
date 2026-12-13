import AppKit
import AVFoundation

// The host has already fetched one file under the tab's connection policy.
// Never let the system decoder resolve a second URL, playlist or local alias.
enum LocalMovie {
    static func temporaryFile(_ file: URL) -> Bool {
        guard file.isFileURL, file.host == nil || file.host == "",
              file.pathExtension.lowercased() == "mp4",
              let info = try? file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
              info.isRegularFile == true, info.isSymbolicLink == false else { return false }
        let root = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().pathComponents
        return file.resolvingSymlinksInPath().pathComponents.starts(with: root)
    }

    static func asset(_ file: URL) -> AVURLAsset? {
        guard #available(macOS 14, *), temporaryFile(file),
              let input = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? input.close() }
        guard let header = try? input.read(upToCount: 12), header.count == 12,
              header[4..<8].elementsEqual("ftyp".utf8) else { return nil }
        return AVURLAsset(url: file, options: [
            AVURLAssetOverrideMIMETypeKey: "video/mp4",
            AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue,
            AVURLAssetShouldSupportAliasDataReferencesKey: false,
            AVURLAssetAllowsCellularAccessKey: false,
            AVURLAssetAllowsConstrainedNetworkAccessKey: false,
            AVURLAssetAllowsExpensiveNetworkAccessKey: false
        ])
    }

    static func target(_ seconds: Double, duration: Double) -> Double? {
        guard seconds.isFinite, duration.isFinite, duration > 0 else { return nil }
        return min(max(0, seconds), duration)
    }

    static func clock(_ seconds: Double) -> String {
        guard seconds.isFinite, seconds >= 0, seconds < Double(Int32.max) else { return "–:––" }
        let t = Int(seconds)
        if t >= 3600 { return String(format: "%d:%02d:%02d", t / 3600, t / 60 % 60, t % 60) }
        return String(format: "%d:%02d", t / 60, t % 60)
    }
}

private final class MovieWindow: NSWindow {
    weak var owner: VideoPlayerController?
    override var canBecomeKey: Bool { true }
    override func sendEvent(_ event: NSEvent) {
        switch event.type {
        case .mouseMoved, .leftMouseDragged, .leftMouseDown, .keyDown:
            owner?.reveal()
        default: break
        }
        if event.type == .keyDown, owner?.shortcut(event) == true { return }
        super.sendEvent(event)
    }
}

private final class MovieSurface: NSView {
    weak var owner: VideoPlayerController?
    override var acceptsFirstResponder: Bool { true }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        owner?.toggle()
    }
}

final class VideoPlayerController: NSObject, NSWindowDelegate {
    private(set) var window: NSWindow?
    private weak var browser: NSWindow?
    private var file: URL?
    private var player = AVPlayer()
    private var picture = AVPlayerLayer()
    private var observers: [NSObjectProtocol] = []
    private let bar = NSStackView()
    private let message = NSTextField(labelWithString: "")
    private let stamp = NSTextField(labelWithString: "0:00")
    private lazy var timeline = NSSlider(value: 0, minValue: 0, maxValue: 1, target: self, action: #selector(scrub))
    private lazy var play = button("play.fill", "Spela", #selector(toggle))
    private lazy var audio = button("speaker.wave.2.fill", "Stäng av ljud", #selector(mute))
    private lazy var exit = button("xmark", "Stäng videon", #selector(close))
    private var timer: Timer?
    private var deadline: TimeInterval = 0
    private var lastInput: TimeInterval = 0
    private var finished = false
    private var priorPresentation: NSApplication.PresentationOptions?

    private func icon(_ button: NSButton, _ symbol: String, _ label: String) {
        if button.toolTip == label { return }
        button.toolTip = label
        button.setAccessibilityLabel(label)
        button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)?
            .withSymbolConfiguration(.init(pointSize: 20, weight: .medium))
    }

    private func button(_ symbol: String, _ label: String, _ action: Selector) -> NSButton {
        let control = NSButton(title: "", target: self, action: action)
        icon(control, symbol, label)
        control.isBordered = false
        control.imagePosition = .imageOnly
        control.contentTintColor = .white
        control.translatesAutoresizingMaskIntoConstraints = false
        control.widthAnchor.constraint(equalToConstant: 44).isActive = true
        control.heightAnchor.constraint(equalToConstant: 44).isActive = true
        return control
    }

    private func makeSurface() -> NSView {
        let root = MovieSurface()
        root.owner = self
        let image = NSView()
        picture = AVPlayerLayer()
        picture.videoGravity = .resizeAspect
        image.layer = picture
        image.wantsLayer = true
        bar.orientation = .horizontal
        bar.alignment = .centerY
        bar.spacing = 4
        bar.edgeInsets = NSEdgeInsets(top: 5, left: 10, bottom: 5, right: 10)
        timeline.isContinuous = false
        timeline.setAccessibilityLabel("Spola i videon")
        stamp.font = .monospacedDigitSystemFont(ofSize: 13, weight: .medium)
        stamp.textColor = .white
        stamp.setContentHuggingPriority(.required, for: .horizontal)
        if bar.arrangedSubviews.isEmpty {
            bar.addArrangedSubview(button("gobackward.10", "Spola tillbaka 10 sekunder", #selector(back)))
            bar.addArrangedSubview(play)
            bar.addArrangedSubview(button("goforward.10", "Spola fram 10 sekunder", #selector(forwardTen)))
            bar.addArrangedSubview(timeline)
            bar.addArrangedSubview(stamp)
            bar.addArrangedSubview(audio)
        }
        for view in [bar, exit] as [NSView] {
            view.wantsLayer = true
            view.layer?.backgroundColor = NSColor(white: 0.09, alpha: 0.87).cgColor
            view.layer?.cornerRadius = 22
        }
        message.font = .systemFont(ofSize: 17, weight: .medium)
        message.textColor = .white
        for view in [image, bar, exit, message] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        let width = bar.widthAnchor.constraint(equalToConstant: 680)
        width.priority = .defaultHigh
        NSLayoutConstraint.activate([
            image.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            image.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            image.topAnchor.constraint(equalTo: root.topAnchor),
            image.bottomAnchor.constraint(equalTo: root.bottomAnchor),
            exit.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -24),
            exit.topAnchor.constraint(equalTo: root.topAnchor, constant: 36),
            bar.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -40),
            bar.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            width, bar.widthAnchor.constraint(lessThanOrEqualTo: root.widthAnchor, constant: -48),
            message.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            message.centerYAnchor.constraint(equalTo: root.centerYAnchor)
        ])
        return root
    }

    /// Takes ownership of the app's temporary MP4, including on failure. The caller
    /// keeps this controller alive and calls close() before locking or terminating.
    func present(file: URL, from source: NSWindow) {
        close()
        guard LocalMovie.temporaryFile(file) else { return }
        self.file = file
        guard let screen = source.screen ?? NSScreen.main else { cleanup(); return }
        browser = source
        let panel = MovieWindow(contentRect: screen.frame, styleMask: .borderless, backing: .buffered, defer: false)
        window = panel
        panel.owner = self
        panel.delegate = self
        panel.isReleasedWhenClosed = false
        panel.title = "Video – Queen’s Hive"
        panel.appearance = NSAppearance(named: .darkAqua)
        panel.backgroundColor = .black
        panel.collectionBehavior = [.fullScreenAuxiliary, .moveToActiveSpace]
        panel.acceptsMouseMovedEvents = true
        panel.contentView = makeSurface()
        panel.setFrame(screen.frame, display: false)
        bar.isHidden = true
        exit.isHidden = false
        message.stringValue = "Öppnar videon…"
        message.isHidden = false
        source.addChildWindow(panel, ordered: .above)
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(panel.contentView)
        NotificationCenter.default.addObserver(self, selector: #selector(parentClosing(_:)),
            name: NSWindow.willCloseNotification, object: source)
        guard let asset = LocalMovie.asset(file) else { failed(); return }
        let item = AVPlayerItem(asset: asset)
        // AVFoundation can deliver these notifications off the main thread.
        let center = NotificationCenter.default
        observers = [
            center.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification, object: item,
                               queue: .main) { [weak self, weak item] _ in
                guard let self, let item, self.player.currentItem === item else { return }
                self.finished = true
                self.reveal()
            },
            center.addObserver(forName: AVPlayerItem.failedToPlayToEndTimeNotification, object: item,
                               queue: .main) { [weak self, weak item] _ in
                guard let self, let item, self.player.currentItem === item else { return }
                self.failed()
            }
        ]
        if player.status == .failed { player = AVPlayer() }
        player.allowsExternalPlayback = false
        picture.player = player
        finished = false
        player.replaceCurrentItem(with: item)
        player.play()
        lastInput = ProcessInfo.processInfo.systemUptime
        deadline = lastInput + 20
        let pulse = Timer(timeInterval: 0.2, target: self, selector: #selector(tick), userInfo: nil, repeats: true)
        timer = pulse
        RunLoop.main.add(pulse, forMode: .common)
    }

    func windowDidBecomeKey(_ notification: Notification) {
        if priorPresentation == nil, browser?.styleMask.contains(.fullScreen) != true {
            priorPresentation = NSApp.presentationOptions
            NSApp.presentationOptions = [.autoHideMenuBar, .autoHideDock]
        }
    }

    private func restorePresentation() {
        if let options = priorPresentation {
            NSApp.presentationOptions = options
            priorPresentation = nil
        }
    }

    func windowDidResignKey(_ notification: Notification) {
        restorePresentation()
    }

    fileprivate func reveal() {
        lastInput = ProcessInfo.processInfo.systemUptime
        bar.isHidden = !message.isHidden
        exit.isHidden = false
    }

    @objc private func tick() {
        guard let window, let item = player.currentItem else { return }
        let now = ProcessInfo.processInfo.systemUptime
        if player.status == .failed || item.status == .failed { failed(); return }
        let duration = item.duration.seconds
        guard item.status == .readyToPlay, duration > 0, duration.isFinite else {
            if now > deadline { failed() }
            return
        }
        if !message.isHidden {
            message.isHidden = true
            reveal()
        }
        let playing = player.rate != 0 && !finished
        icon(play, playing ? "pause.fill" : "play.fill", playing ? "Pausa" : "Spela")
        let current = LocalMovie.target(player.currentTime().seconds, duration: duration) ?? 0
        if timeline.cell?.isHighlighted != true {
            timeline.maxValue = duration
            timeline.doubleValue = current
            stamp.stringValue = LocalMovie.clock(current) + " / " + LocalMovie.clock(duration)
            timeline.setAccessibilityValueDescription(stamp.stringValue)
        }
        let point = window.mouseLocationOutsideOfEventStream
        let hide = playing && now - lastInput > 2.8 && window.firstResponder === window.contentView &&
                   !NSWorkspace.shared.isVoiceOverEnabled && !bar.frame.contains(point) && !exit.frame.contains(point)
        if hide != bar.isHidden { bar.isHidden = hide; exit.isHidden = hide }
    }

    fileprivate func shortcut(_ event: NSEvent) -> Bool {
        if event.keyCode == 53 || (event.modifierFlags.contains(.command) && event.charactersIgnoringModifiers == "w") {
            close()
            return true
        }
        guard event.modifierFlags.intersection([.command, .option, .control]).isEmpty else { return false }
        switch event.keyCode {
        case 49 where !(window?.firstResponder is NSButton):
            if !event.isARepeat { toggle() }
        case 123: back()
        case 124: forwardTen()
        case 46: if !event.isARepeat { mute() }
        default: return false
        }
        return true
    }

    @objc fileprivate func toggle() {
        guard let item = player.currentItem, item.status == .readyToPlay else { return }
        reveal()
        if player.rate != 0 { player.pause() }
        else {
            if finished { seek(0) }
            player.play()
        }
    }

    @objc private func mute() {
        player.isMuted.toggle()
        icon(audio, player.isMuted ? "speaker.slash.fill" : "speaker.wave.2.fill",
             player.isMuted ? "Slå på ljud" : "Stäng av ljud")
    }

    @objc private func back() { seek(player.currentTime().seconds - 10) }
    @objc private func forwardTen() { seek(player.currentTime().seconds + 10) }
    @objc private func scrub() { seek(timeline.doubleValue) }

    private func seek(_ seconds: Double) {
        guard let item = player.currentItem, let time = LocalMovie.target(seconds, duration: item.duration.seconds) else { return }
        finished = time >= item.duration.seconds
        player.seek(to: CMTime(seconds: time, preferredTimescale: 600), toleranceBefore: .zero, toleranceAfter: .zero)
        reveal()
    }

    @objc private func failed() {
        cleanup()
        bar.isHidden = true
        exit.isHidden = false
        message.stringValue = "Videon kunde inte spelas. Stäng med Esc."
        message.isHidden = false
        NSAccessibility.post(element: message, notification: .valueChanged)
    }

    private func cleanup() {
        timer?.invalidate()
        timer = nil
        player.pause()
        for observation in observers { NotificationCenter.default.removeObserver(observation) }
        observers.removeAll()
        picture.player = nil
        player.replaceCurrentItem(with: nil)
        if let file {
            try? FileManager.default.removeItem(at: file)
            self.file = nil
        }
    }

    @objc private func parentClosing(_ note: Notification) {
        browser = nil
        close()
    }

    @objc func close() { window?.close() }

    func windowWillClose(_ notification: Notification) {
        cleanup()
        restorePresentation()
        NotificationCenter.default.removeObserver(self)
        if let window { window.parent?.removeChildWindow(window) }
        window = nil
        if let browser, browser.isVisible { browser.makeKeyAndOrderFront(nil) }
        browser = nil
    }
}
