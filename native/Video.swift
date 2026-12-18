import AppKit
import AVFoundation

// The host has already fetched one file under the tab's connection policy.
// Never let the system decoder resolve a second URL, playlist or local alias.
enum LocalMovie {
    // Keep transport seeks responsive without changing the displayed second.
    static let seekTolerance = CMTime(seconds: 0.05, preferredTimescale: 600)

    static func temporaryFile(_ file: URL) -> Bool {
        guard file.isFileURL, file.host == nil || file.host == "",
              file.pathExtension.lowercased() == "mp4",
              let info = try? file.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
              info.isRegularFile == true, info.isSymbolicLink == false else { return false }
        let root = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().pathComponents
        return file.resolvingSymlinksInPath().pathComponents.starts(with: root)
    }

    static func options() -> [String: Any] {
        [
            AVURLAssetOverrideMIMETypeKey: "video/mp4",
            AVURLAssetReferenceRestrictionsKey: AVAssetReferenceRestrictions.forbidAll.rawValue,
            AVURLAssetShouldSupportAliasDataReferencesKey: false,
            AVURLAssetAllowsCellularAccessKey: false,
            AVURLAssetAllowsConstrainedNetworkAccessKey: false,
            AVURLAssetAllowsExpensiveNetworkAccessKey: false
        ]
    }

    static func asset(_ file: URL) -> AVURLAsset? {
        guard #available(macOS 14, *), temporaryFile(file),
              let input = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? input.close() }
        guard let header = try? input.read(upToCount: 12), header.count == 12,
              header[4..<8].elementsEqual("ftyp".utf8) else { return nil }
        return AVURLAsset(url: file, options: options())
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

final class ProgressiveMovie: NSObject, AVAssetResourceLoaderDelegate {
    private let file: URL
    private let handle: FileHandle
    private let resourceURL = URL(string: "qh-progressive://\(UUID().uuidString)/movie.mp4")!
    private let length: Int64
    private var available: Int64
    private var outcome: Bool?
    private var requests = [AVAssetResourceLoadingRequest]()
    var onCancel: (() -> Void)?
    fileprivate var onFailure: (() -> Void)?
    private(set) lazy var asset: AVURLAsset = {
        let value = AVURLAsset(url: resourceURL, options: LocalMovie.options())
        value.resourceLoader.setDelegate(self, queue: .main)
        return value
    }()

    init?(file: URL, length: Int) {
        guard length >= 12, LocalMovie.temporaryFile(file),
              let attributes = try? FileManager.default.attributesOfItem(atPath: file.path),
              let permissions = (attributes[.posixPermissions] as? NSNumber)?.intValue,
              (permissions & 0o777) == 0o600,
              let input = try? FileHandle(forReadingFrom: file),
              let size = try? input.seekToEnd(), size >= 12, size <= UInt64(length),
              (try? input.seek(toOffset: 0)) != nil,
              let header = try? input.read(upToCount: 12), header.count == 12,
              header[4..<8].elementsEqual("ftyp".utf8) else { return nil }
        self.file = file
        handle = input
        self.length = Int64(length)
        available = 0
        super.init()
    }

    deinit { try? handle.close() }

    func advance(to count: Int) {
        dispatchPrecondition(condition: .onQueue(.main))
        guard outcome == nil else { return }
        guard Int64(count) >= available, Int64(count) <= length,
              let size = try? handle.seekToEnd(), size >= UInt64(count) else {
            complete(success: false, report: true)
            return
        }
        available = Int64(count)
        drain()
    }

    func finish(success: Bool) {
        dispatchPrecondition(condition: .onQueue(.main))
        complete(success: success, report: true)
    }

    var completedFile: URL? { outcome == true ? file : nil }

    func completedFile(for candidate: AVAsset) -> URL? {
        candidate === asset ? completedFile : nil
    }

    fileprivate func matches(_ candidate: URL) -> Bool { candidate == file }
    fileprivate func cancel() { complete(success: false, report: false) }

    func resourceLoader(_ resourceLoader: AVAssetResourceLoader,
                        shouldWaitForLoadingOfRequestedResource request: AVAssetResourceLoadingRequest) -> Bool {
        dispatchPrecondition(condition: .onQueue(.main))
        guard request.request.url == resourceURL, outcome != false else {
            request.finishLoading(with: error())
            return false
        }
        requests.append(request)
        drain()
        return true
    }

    func resourceLoader(_ resourceLoader: AVAssetResourceLoader,
                        didCancel request: AVAssetResourceLoadingRequest) {
        dispatchPrecondition(condition: .onQueue(.main))
        requests.removeAll { $0 === request }
    }

    private func complete(success: Bool, report: Bool) {
        guard outcome == nil else { return }
        guard success else {
            abort(report: report)
            return
        }
        guard let size = try? handle.seekToEnd(), size == UInt64(length) else {
            abort(report: report)
            return
        }
        available = length
        outcome = true
        drain()
    }

    private func drain() {
        do {
            var waiting = [AVAssetResourceLoadingRequest]()
            for request in requests {
                if try !respond(to: request) { waiting.append(request) }
            }
            requests = waiting
        } catch {
            abort(report: true)
        }
    }

    private func respond(to request: AVAssetResourceLoadingRequest) throws -> Bool {
        if let information = request.contentInformationRequest {
            information.contentType = AVFileType.mp4.rawValue
            information.contentLength = length
            information.isByteRangeAccessSupported = true
            information.isEntireLengthAvailableOnDemand = false
        }
        guard let data = request.dataRequest else {
            request.finishLoading()
            return true
        }
        let requested = data.requestedOffset
        let cursor = max(requested, data.currentOffset)
        guard requested >= 0, cursor >= requested else { throw error() }
        let end: Int64
        if data.requestsAllDataToEndOfResource {
            end = length
        } else {
            let (sum, overflow) = requested.addingReportingOverflow(Int64(data.requestedLength))
            guard !overflow else { throw error() }
            end = min(length, sum)
        }
        guard cursor <= end else { throw error() }
        let exposed = outcome == true ? available : min(available, length - 1)
        let ready = min(exposed, end)
        if ready > cursor {
            try handle.seek(toOffset: UInt64(cursor))
            let count = Int(ready - cursor)
            guard let bytes = try handle.read(upToCount: count), bytes.count == count else { throw error() }
            data.respond(with: bytes)
        }
        if data.currentOffset >= end && (!data.requestsAllDataToEndOfResource || outcome == true) {
            request.finishLoading()
            return true
        }
        if outcome != nil { throw error() }
        return false
    }

    private func failPending() {
        let failure = error()
        let pending = requests
        requests.removeAll()
        for request in pending { request.finishLoading(with: failure) }
    }

    private func abort(report: Bool) {
        guard outcome != false else { return }
        outcome = false
        failPending()
        let cancel = onCancel
        onCancel = nil
        cancel?()
        if report { onFailure?() }
    }

    private func error() -> NSError { NSError(domain: "QueenHiveProgressiveMovie", code: 1) }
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
    private var tracking: NSTrackingArea?
    override var acceptsFirstResponder: Bool { true }
    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(rect: .zero, options: [.activeInKeyWindow, .mouseMoved, .inVisibleRect],
                                  owner: self, userInfo: nil)
        addTrackingArea(area)
        tracking = area
    }
    override func mouseMoved(with event: NSEvent) { owner?.reveal() }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        owner?.toggle()
    }
}

private final class MovieImage: NSView {
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

// AppKit gives borderless image buttons a platform-dependent alignment inset.
// Size the actual clickable frame, not that inset alignment rectangle: a 44 pt
// transport constraint must remain a 44 pt target after compact/fullscreen moves.
private final class MovieButton: NSButton {
    override var alignmentRectInsets: NSEdgeInsets {
        NSEdgeInsets(top: 0, left: 0, bottom: 0, right: 0)
    }
}

final class VideoPlayerController: NSObject, NSWindowDelegate {
    enum MediaStateReason: String { case play, pause, seek, end, close }
    typealias ScriptedCompletion = (_ ok: Bool, _ active: Bool,
                                    _ paused: Bool, _ currentTime: Double) -> Void
    typealias ScriptedState = (_ reason: MediaStateReason, _ active: Bool,
                               _ paused: Bool, _ currentTime: Double) -> Void

    private enum ScriptedWait {
        case play(Double, ScriptedCompletion)
        case pause(ScriptedCompletion)
        case seek(ScriptedCompletion)
        case replay(ScriptedCompletion)

        var completion: ScriptedCompletion {
            switch self {
            case .play(_, let completion): return completion
            case .pause(let completion): return completion
            case .seek(let completion): return completion
            case .replay(let completion): return completion
            }
        }
    }

    private(set) var window: NSWindow?
    private weak var browser: NSWindow?
    private weak var inlineHost: NSView?
    private var inlineFrame = CGRect.zero
    private lazy var surface = makeSurface()
    var isInline: Bool { inlineHost != nil && window == nil }
    private var file: URL?
    private var progressiveMovie: ProgressiveMovie?
    private var player = AVPlayer()
    private var audioOnly = false
    private var userMuted = false
    private let picture = AVPlayerLayer()
    private var observers: [NSObjectProtocol] = []
    private let bar = NSStackView()
    private var transportWidths: [NSLayoutConstraint] = []
    private var exitTop: NSLayoutConstraint!
    private var controlsBottom: NSLayoutConstraint!
    private let message = NSTextField(labelWithString: "")
    private let stamp = NSTextField(labelWithString: "0:00")
    private let compactClock = NSStackView()
    private let compactStamp = NSTextField(labelWithString: "")
    private lazy var timeline = NSSlider(value: 0, minValue: 0, maxValue: 1, target: self, action: #selector(scrub))
    private lazy var volume = NSSlider(value: 100, minValue: 0, maxValue: 100, target: self, action: #selector(slideVolume))
    private lazy var speed = MovieButton(title: "1×", target: self, action: #selector(showSpeeds))
    private lazy var play = button("play.fill", "Spela", #selector(toggle))
    private lazy var audio = button("speaker.wave.2.fill", "Stäng av ljud", #selector(mute))
    private lazy var exit = button("xmark", "Stäng videon", #selector(close), fixed: true)
    private lazy var expand = button("arrow.up.left.and.arrow.down.right", "Helskärm", #selector(toggleScreen), fixed: true)
    private var timer: Timer?
    private var deadline: TimeInterval = 0
    private var lastInput: TimeInterval = 0
    private var feedbackUntil: TimeInterval = 0
    private var showingSpeed = false
    private let speeds: [(rate: Float, label: String)] = [
        (0.5, "0,5×"), (0.75, "0,75×"), (1, "1×"), (1.25, "1,25×"), (1.5, "1,5×"), (1.75, "1,75×"), (2, "2×")
    ]
    private static let normalSpeed = 2
    private var speedIndex = VideoPlayerController.normalSpeed
    private var volumePercent: Int { Int((player.volume * 100).rounded()) }
    private var finished = false
    private var pendingSeek: (id: UUID, seconds: Double)?
    private var scriptedWait: ScriptedWait?
    private var scriptedStateObserver: ScriptedState?
    private var nativePlayBaseline: Double?
    private var playhead: Double { pendingSeek?.seconds ?? player.currentTime().seconds }
    private var priorPresentation: NSApplication.PresentationOptions?

    var hasActiveItem: Bool { player.currentItem != nil }

    private static let minimumInline = CGSize(width:196,height:112)

    func canStartInline(_ frame: CGRect, in host: NSView) -> Bool {
        let visible = frame.intersection(host.visibleRect)
        return host.window?.isVisible == true && !host.isHiddenOrHasHiddenAncestor &&
            visible.width >= Self.minimumInline.width && visible.height >= Self.minimumInline.height
    }

    func completedFile(for item: AVPlayerItem) -> URL? {
        progressiveMovie?.completedFile(for: item.asset)
    }

    private func scriptedState() -> (Bool, Double) {
        let current = player.currentTime().seconds
        return (player.rate == 0, current.isFinite && current >= 0 ? current : 0)
    }

    @discardableResult private func completeScripted(_ ok: Bool, active: Bool = true) -> Bool {
        guard let wait = scriptedWait else { return false }
        scriptedWait = nil
        let (paused,current) = scriptedState()
        wait.completion(ok,active,paused,current)
        return true
    }

    func observeScriptedState(_ completion: @escaping ScriptedState) {
        scriptedStateObserver = hasActiveItem ? completion : nil
    }

    private func reportScriptedState(_ reason: MediaStateReason, active: Bool = true) {
        guard let observer = scriptedStateObserver else { return }
        let (paused,current) = scriptedState()
        observer(reason,active,paused,current)
    }

    private func icon(_ button: NSButton, _ symbol: String, _ label: String) {
        if button.toolTip == label { return }
        button.toolTip = label
        button.setAccessibilityLabel(label)
        button.image = NSImage(systemSymbolName: symbol, accessibilityDescription: label)?
            .withSymbolConfiguration(.init(pointSize: 20, weight: .medium))
    }

    private func updatePlayControl(playing: Bool? = nil, notify: Bool = false) {
        let isPlaying = (playing ?? (player.rate != 0)) && !finished
        let label = isPlaying ? "Pausa" : (finished ? "Spela igen" : "Spela")
        let changed = play.toolTip != label
        icon(play, isPlaying ? "pause.fill" : "play.fill", label)
        if notify && changed { NSAccessibility.post(element: play, notification: .valueChanged) }
    }

    private func button(_ symbol: String, _ label: String, _ action: Selector, fixed: Bool = false) -> NSButton {
        let control = MovieButton(title: "", target: self, action: action)
        icon(control, symbol, label)
        control.isBordered = false
        control.imagePosition = .imageOnly
        control.contentTintColor = .white
        control.translatesAutoresizingMaskIntoConstraints = false
        let width = control.widthAnchor.constraint(equalToConstant: 44)
        width.isActive = true
        if !fixed { transportWidths.append(width) }
        control.heightAnchor.constraint(equalToConstant: 44).isActive = true
        return control
    }

    private func makeSurface() -> MovieSurface {
        let root = MovieSurface()
        root.owner = self
        root.identifier = NSUserInterfaceItemIdentifier("QueenHiveMovieSurface")
        root.appearance = NSAppearance(named: .darkAqua)
        root.wantsLayer = true
        root.layer?.backgroundColor = NSColor.black.cgColor
        root.layer?.masksToBounds = true
        let image = MovieImage()
        picture.videoGravity = .resizeAspect
        image.layer = picture
        image.wantsLayer = true
        bar.orientation = .horizontal
        bar.alignment = .centerY
        bar.spacing = 2
        bar.edgeInsets = NSEdgeInsets(top: 4, left: 5, bottom: 4, right: 5)
        timeline.identifier = NSUserInterfaceItemIdentifier("QueenHiveTimeline")
        timeline.isContinuous = false
        timeline.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        timeline.toolTip = "Spola 10 sekunder med ← och → eller 1 sekund med Skift + pil. Tryck 0–9 för 0–90 %, Home för början eller End för slutet."
        timeline.setAccessibilityHelp(timeline.toolTip)
        timeline.setAccessibilityCustomActions([-1.0, 1.0].map { step in
            NSAccessibilityCustomAction(name: step < 0 ? "Spola tillbaka 1 sekund" : "Spola fram 1 sekund") { [weak self] in
                guard let self else { return false }
                return self.seek(self.playhead + step)
            }
        })
        volume.identifier = NSUserInterfaceItemIdentifier("QueenHiveVolume")
        volume.isContinuous = true
        volume.widthAnchor.constraint(equalToConstant: 92).isActive = true
        volume.setAccessibilityHelp("Ändrar endast spelarens ljudnivå. M slår på eller av ljudet.")
        let speedHelp = "Ändra hastighet med < och >. Återställ till 1× med =."
        speed.identifier = NSUserInterfaceItemIdentifier("QueenHiveSpeed")
        speed.isBordered = false
        speed.translatesAutoresizingMaskIntoConstraints = false
        speed.widthAnchor.constraint(equalToConstant: 44).isActive = true
        speed.heightAnchor.constraint(equalToConstant: 44).isActive = true
        speed.toolTip = "Uppspelningshastighet. " + speedHelp
        speed.setAccessibilityLabel("Uppspelningshastighet")
        speed.setAccessibilityHelp(speedHelp)
        play.setAccessibilityHelp(speedHelp + " Högerklicka för att välja hastighet.")
        play.setAccessibilityCustomActions([-1, 1].map { step in
            NSAccessibilityCustomAction(name: step < 0 ? "Spela långsammare" : "Spela snabbare") { [weak self] in
                guard let self else { return false }
                return self.setSpeed(self.speedIndex + step)
            }
        })
        let rates = NSMenu(title: "Uppspelningshastighet")
        rates.autoenablesItems = false
        for (index, choice) in speeds.enumerated() {
            let item = rates.addItem(withTitle: "Hastighet " + choice.label, action: #selector(pickSpeed(_:)), keyEquivalent: "")
            item.target = self
            item.tag = index
        }
        play.menu = rates
        audio.setAccessibilityHelp("Ändra volymen med ↑ och ↓ eller högerklicka för att välja nivå.")
        audio.setAccessibilityCustomActions([-10, 10].map { step in
            NSAccessibilityCustomAction(name: step < 0 ? "Sänk volymen" : "Höj volymen") { [weak self] in
                guard let self else { return false }
                return self.setVolume(self.volumePercent + step)
            }
        })
        let levels = NSMenu(title: "Videons volym")
        for level in [0, 25, 50, 75, 100] {
            let item = levels.addItem(withTitle: "Volym \(level) %", action: #selector(pickVolume(_:)), keyEquivalent: "")
            item.target = self
            item.tag = level
        }
        audio.menu = levels
        stamp.font = .monospacedDigitSystemFont(ofSize: 13, weight: .medium)
        stamp.textColor = .white
        stamp.setContentHuggingPriority(.required, for: .horizontal)
        compactClock.identifier = NSUserInterfaceItemIdentifier("QueenHiveCompactClock")
        compactStamp.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
        compactStamp.textColor = .white
        compactStamp.setAccessibilityElement(false)
        compactClock.edgeInsets = NSEdgeInsets(top: 4, left: 8, bottom: 4, right: 8)
        compactClock.addArrangedSubview(compactStamp)
        compactClock.isHidden = true
        bar.addArrangedSubview(button("gobackward.10", "Spola tillbaka 10 sekunder", #selector(back)))
        bar.addArrangedSubview(play)
        bar.addArrangedSubview(button("goforward.10", "Spola fram 10 sekunder", #selector(forwardTen)))
        bar.addArrangedSubview(timeline)
        bar.addArrangedSubview(stamp)
        bar.addArrangedSubview(speed)
        bar.addArrangedSubview(audio)
        bar.addArrangedSubview(volume)
        for view in [bar, exit, expand, compactClock] as [NSView] {
            view.wantsLayer = true
            view.layer?.backgroundColor = NSColor(white: 0.09, alpha: 0.87).cgColor
            view.layer?.cornerRadius = view === exit || view === expand ? 22 : 12
        }
        message.font = .systemFont(ofSize: 17, weight: .medium)
        message.textColor = .white
        message.alignment = .center
        message.lineBreakMode = .byWordWrapping
        message.maximumNumberOfLines = 2
        for view in [image, bar, exit, expand, compactClock, message] as [NSView] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        let width = bar.widthAnchor.constraint(equalToConstant: 680)
        width.priority = .defaultHigh
        exitTop = exit.topAnchor.constraint(equalTo: root.topAnchor, constant: 8)
        controlsBottom = bar.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -8)
        NSLayoutConstraint.activate([
            image.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            image.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            image.topAnchor.constraint(equalTo: root.topAnchor),
            image.bottomAnchor.constraint(equalTo: root.bottomAnchor),
            exit.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -8),
            exitTop,
            expand.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 8),
            expand.topAnchor.constraint(equalTo: exit.topAnchor),
            compactClock.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            compactClock.centerYAnchor.constraint(equalTo: exit.centerYAnchor),
            controlsBottom,
            bar.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            width, bar.widthAnchor.constraint(lessThanOrEqualTo: root.widthAnchor, constant: -16),
            message.widthAnchor.constraint(lessThanOrEqualTo: root.widthAnchor, constant: -24),
            message.centerXAnchor.constraint(equalTo: root.centerXAnchor),
            message.centerYAnchor.constraint(equalTo: root.centerYAnchor)
        ])
        return root
    }

    func updateInlineFrame(_ frame: CGRect) {
        guard inlineHost != nil else { return }
        inlineFrame = frame
        guard isInline else { return }
        guard !frame.isEmpty else { close(); return }
        let scale = max(1, Self.minimumInline.width / frame.width, Self.minimumInline.height / frame.height)
        guard scale.isFinite else { close(); return }
        stamp.isHidden = frame.width < 416
        if (frame.width < 544 && surface.window?.firstResponder === volume) ||
           (frame.width < 600 && surface.window?.firstResponder === speed) {
            surface.window?.makeFirstResponder(surface)
        }
        volume.isHidden = frame.width < 544
        speed.isHidden = frame.width < 600
        // Reserve 48 pt for seeking, 16 for margins, 10 for padding and 8 for spacing.
        let buttonWidth = max(28, min(44, floor((frame.width - 82) / 4)))
        for width in transportWidths { width.constant = buttonWidth }
        surface.frame = frame
        surface.bounds = CGRect(x:0, y:0, width:frame.width * scale, height:frame.height * scale)
        updateClock()
    }

    private func showInline(in host: NSView) {
        guard !inlineFrame.isEmpty else { close(); return }
        surface.autoresizingMask = []
        exitTop.constant = 8
        controlsBottom.constant = -8
        updateInlineFrame(inlineFrame)
        host.addSubview(surface)
        host.window?.makeFirstResponder(surface)
        icon(expand, "arrow.up.left.and.arrow.down.right", "Helskärm")
        reveal()
    }

    private func showFullscreen(from source: NSWindow) {
        guard let screen = source.screen ?? NSScreen.main else {
            if inlineHost == nil { close() }
            return
        }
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
        surface.removeFromSuperview()
        surface.autoresizingMask = [.width, .height]
        surface.frame = NSRect(origin:.zero, size:screen.frame.size)
        surface.bounds = NSRect(origin:.zero, size:screen.frame.size)
        exitTop.constant = 36
        controlsBottom.constant = -40
        for width in transportWidths { width.constant = 44 }
        stamp.isHidden = false
        volume.isHidden = false
        speed.isHidden = false
        icon(expand, "arrow.down.right.and.arrow.up.left", "Lämna helskärm")
        panel.contentView = surface
        source.addChildWindow(panel, ordered: .above)
        panel.makeKeyAndOrderFront(nil)
        panel.setFrame(screen.frame, display: false)
        panel.makeFirstResponder(surface)
        reveal()
    }

    @objc private func toggleScreen() {
        guard !audioOnly, let host = inlineHost, let source = browser, host.window === source else { return }
        if isInline {
            showFullscreen(from:source)
        } else {
            dismissPanel()
            source.makeKeyAndOrderFront(nil)
            showInline(in:host)
        }
    }

    /// Takes ownership of the app's temporary MP4, including on failure. The caller
    /// keeps this controller alive and calls close() before locking or terminating.
    func present(file: URL, from source: NSWindow, inlineIn host: NSView? = nil, frame: CGRect = .zero,
                 muted: Bool = false, progressive: ProgressiveMovie? = nil, audioOnly: Bool = false,
                 onStarted: ScriptedCompletion? = nil) {
        close()
        guard LocalMovie.temporaryFile(file), progressive?.matches(file) != false else {
            progressive?.cancel()
            onStarted?(false,false,true,0)
            return
        }
        self.file = file
        self.audioOnly = audioOnly
        progressiveMovie = progressive
        progressive?.onFailure = { [weak self, weak progressive] in
            guard self?.progressiveMovie === progressive else { return }
            self?.failed()
        }
        browser = source
        message.stringValue = audioOnly ? "Öppnar ljudet…" : "Öppnar videon…"
        message.isHidden = false
        surface.layer?.cornerRadius = audioOnly ? 12 : 0
        icon(exit, "xmark", audioOnly ? "Stäng ljudspelaren" : "Stäng videon")
        timeline.setAccessibilityLabel(audioOnly ? "Spola i ljudet" : "Spola i videon")
        volume.toolTip = audioOnly ? "Ljudspelarens volym" : "Videons volym"
        volume.setAccessibilityLabel(volume.toolTip)
        if let host {
            guard host.window === source, !frame.isEmpty else { onStarted?(false,false,true,0); close(); return }
            inlineHost = host
            inlineFrame = frame
            showInline(in:host)
        } else {
            guard !audioOnly else { onStarted?(false,false,true,0); close(); return }
            showFullscreen(from:source)
            guard window != nil else { onStarted?(false,false,true,0); return }
        }
        NotificationCenter.default.addObserver(self, selector: #selector(parentClosing(_:)),
            name: NSWindow.willCloseNotification, object: source)
        guard let asset = progressive?.asset ?? LocalMovie.asset(file) else {
            onStarted?(false,false,true,0); failed(); return
        }
        let item = AVPlayerItem(asset: asset)
        // AVFoundation can deliver these notifications off the main thread.
        let center = NotificationCenter.default
        observers = [
            center.addObserver(forName: AVPlayerItem.didPlayToEndTimeNotification, object: item,
                               queue: .main) { [weak self, weak item] _ in
                guard let self, let item, self.player.currentItem === item else { return }
                // A seek back can overtake the previous end notification.
                let end = item.duration.seconds
                if end.isFinite && self.playhead < end - 0.1 { return }
                self.finished = true
                self.updatePlayControl(notify: true)
                self.reveal()
                _ = self.completeScripted(false)
                self.reportScriptedState(.end)
            },
            center.addObserver(forName: AVPlayerItem.failedToPlayToEndTimeNotification, object: item,
                               queue: .main) { [weak self, weak item] _ in
                guard let self, let item, self.player.currentItem === item else { return }
                self.failed()
            }
        ]
        if player.status == .failed { replacePlayer() }
        speedIndex = Self.normalSpeed
        // A page may start this clip muted, but cannot undo the user's mute
        // or silently change the audio preference for the next clip.
        player.isMuted = userMuted || muted
        updateAudio(notify: false)
        timeline.doubleValue = 0
        timeline.maxValue = 1
        player.allowsExternalPlayback = false
        player.automaticallyWaitsToMinimizeStalling = progressive == nil
        picture.player = audioOnly ? nil : player
        finished = false
        player.replaceCurrentItem(with: item)
        if let onStarted { scriptedWait = .play(0,onStarted) }
        if progressive == nil { player.play() }
        else { player.playImmediately(atRate: 1) }
        updatePlayControl(playing: true)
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
        compactClock.isHidden = bar.isHidden || (!stamp.isHidden && lastInput >= feedbackUntil)
        exit.isHidden = false
        expand.isHidden = audioOnly || inlineHost == nil || file == nil
    }

    private func showFeedback(speed: Bool) {
        reveal()
        showingSpeed = speed
        feedbackUntil = lastInput + 1.4
    }

    private func updateClock() {
        let elapsed = LocalMovie.clock(timeline.doubleValue)
        let time = elapsed + " / " + LocalMovie.clock(timeline.maxValue)
        if stamp.stringValue != time {
            stamp.stringValue = time
            timeline.setAccessibilityValueDescription(time)
        }
        if ProcessInfo.processInfo.systemUptime < feedbackUntil {
            compactClock.isHidden = bar.isHidden
            let prefix = player.isMuted ? "Tyst " : (stamp.isHidden ? "" : "Volym ")
            let value = showingSpeed ? speeds[speedIndex].label : prefix + "\(volumePercent) %"
            if compactStamp.stringValue != value { compactStamp.stringValue = value }
            return
        }
        compactClock.isHidden = bar.isHidden || !stamp.isHidden
        guard stamp.isHidden, let font = compactStamp.font else { return }
        // Keep the seek strip intact and leave both 44 pt corner buttons clear.
        let width = (time as NSString).size(withAttributes: [.font: font]).width
        let available = surface.bounds.width - 2 * (8 + 44 + 4) - 16
        let value = width <= available ? time : elapsed
        if compactStamp.stringValue != value { compactStamp.stringValue = value }
    }

    @objc private func tick() {
        guard let item = player.currentItem else { return }
        guard let active = surface.window else { close(); return }
        let now = ProcessInfo.processInfo.systemUptime
        if player.status == .failed || item.status == .failed { failed(); return }
        let duration = item.duration.seconds
        guard item.status == .readyToPlay, duration > 0, duration.isFinite else {
            if now > deadline { failed() }
            return
        }
        if !message.isHidden {
            message.isHidden = true
            updateSpeedControl()
            reveal()
        }
        let playing = player.rate != 0 && !finished
        updatePlayControl(playing: playing)
        let current = LocalMovie.target(playhead, duration: duration) ?? 0
        if timeline.cell?.isHighlighted != true {
            timeline.maxValue = duration
            timeline.doubleValue = current
        }
        updateClock()
        // The slider can show a pending seek before a frame has actually played.
        let advancing = playing && pendingSeek == nil && player.timeControlStatus == .playing &&
            (audioOnly || (picture.isReadyForDisplay && !surface.visibleRect.isEmpty))
        if let wait = scriptedWait {
            switch wait {
            case .play(let baseline, _):
                if advancing && current > baseline + 0.01 { completeScripted(true) }
            case .pause:
                if !playing && player.timeControlStatus != .playing { completeScripted(true) }
            case .seek:
                break
            case .replay:
                break
            }
        }
        if let baseline = nativePlayBaseline, advancing && current > baseline + 0.01 {
            nativePlayBaseline = nil
            reportScriptedState(.play)
        }
        let point = surface.convert(active.mouseLocationOutsideOfEventStream, from:nil)
        let hide = !audioOnly && playing && now - lastInput > 2.8 && active.firstResponder === surface &&
                   !NSWorkspace.shared.isVoiceOverEnabled && !bar.frame.contains(point) && !exit.frame.contains(point)
                   && (inlineHost == nil || !expand.frame.contains(point))
        if hide != bar.isHidden {
            bar.isHidden = hide
            compactClock.isHidden = hide || !stamp.isHidden
            exit.isHidden = hide
            expand.isHidden = audioOnly || hide || inlineHost == nil
        }
    }

    func handleInlineKey(_ event: NSEvent) -> Bool {
        guard isInline, let source = browser, event.window === source,
              let focus = source.firstResponder as? NSView, focus === surface || focus.isDescendant(of:surface),
              event.modifierFlags.intersection([.command, .option, .control]).isEmpty else { return false }
        reveal()
        return shortcut(event)
    }

    fileprivate func shortcut(_ event: NSEvent) -> Bool {
        if event.keyCode == 53 {
            if window != nil && inlineHost?.window != nil { toggleScreen() } else { close() }
            return true
        }
        if event.modifierFlags.contains(.command) && event.charactersIgnoringModifiers == "w" {
            close()
            return true
        }
        guard event.modifierFlags.intersection([.command, .option, .control]).isEmpty else { return false }
        if event.characters == "=" { return event.isARepeat || setSpeed(Self.normalSpeed) }
        if let text = event.characters, text == "<" || text == ">" {
            return event.isARepeat || setSpeed(speedIndex + (text == ">" ? 1 : -1))
        }
        if let text = event.characters, text.utf8.count == 1, let digit = text.utf8.first,
           (48...57).contains(digit), let item = player.currentItem, item.status == .readyToPlay {
            if !event.isARepeat { seek(item.duration.seconds * (Double(digit - 48) / 10)) }
            return true
        }
        switch event.keyCode {
        case 3 where inlineHost != nil && !audioOnly:
            if !event.isARepeat { toggleScreen() }
        case 49 where !(surface.window?.firstResponder is NSButton):
            if !event.isARepeat { toggle() }
        case 115, 119:
            guard !event.modifierFlags.contains(.shift), surface.window?.firstResponder !== volume,
                  let item = player.currentItem, item.status == .readyToPlay,
                  item.duration.seconds.isFinite, item.duration.seconds > 0 else { return false }
            if !event.isARepeat { seek(event.keyCode == 115 ? 0 : item.duration.seconds) }
        case 123, 124:
            if surface.window?.firstResponder === volume { return false }
            if event.modifierFlags.contains(.shift) {
                return seek(playhead + (event.keyCode == 123 ? -1 : 1))
            }
            if event.keyCode == 123 { back() } else { forwardTen() }
        case 125, 126:
            return setVolume(volumePercent + (event.keyCode == 125 ? -10 : 10))
        case 46: if !event.isARepeat { mute() }
        default: return false
        }
        return true
    }

    @objc fileprivate func toggle() {
        guard let item = player.currentItem, item.status == .readyToPlay else { return }
        completeScripted(false)
        reveal()
        if player.rate != 0 {
            nativePlayBaseline = nil
            player.pause()
            updatePlayControl(playing: false, notify: true)
            reportScriptedState(.pause)
        }
        else {
            if finished {
                let accepted = seek(0,notify:false,scripted:true) { [weak self] ok,_ in
                    guard let self, !ok else { return }
                    self.nativePlayBaseline = nil
                    self.player.pause()
                    self.finished = true
                    self.timeline.doubleValue = self.timeline.maxValue
                    self.updatePlayControl(playing:false,notify:true)
                    self.updateClock()
                }
                if accepted {
                    nativePlayBaseline = scriptedStateObserver == nil ? nil : 0
                    player.rate = speeds[speedIndex].rate
                    updatePlayControl(playing:true,notify:true)
                } else { nativePlayBaseline = nil }
                return
            }
            let current = player.currentTime().seconds
            nativePlayBaseline = scriptedStateObserver == nil ? nil : (current.isFinite ? current : 0)
            player.rate = speeds[speedIndex].rate
            updatePlayControl(playing: true, notify: true)
        }
    }

    @objc private func showSpeeds() {
        guard let menu = play.menu, let current = menu.item(withTag: speedIndex) else { return }
        menu.popUp(positioning: current, at: NSPoint(x: 0, y: speed.bounds.midY), in: speed)
        reveal()
    }

    @objc private func pickSpeed(_ item: NSMenuItem) { setSpeed(item.tag) }

    @discardableResult private func setSpeed(_ index: Int) -> Bool {
        guard let item = player.currentItem, item.status == .readyToPlay, speeds.indices.contains(index),
              speeds[index].rate >= 1 || item.canPlaySlowForward else { return false }
        speedIndex = index
        if player.rate != 0 && !finished { player.rate = speeds[speedIndex].rate }
        showFeedback(speed: true)
        updateSpeedControl()
        updateClock()
        NSAccessibility.post(element: play, notification: .valueChanged)
        return true
    }

    private func updateSpeedControl() {
        let label = speeds[speedIndex].label
        speed.attributedTitle = NSAttributedString(string: label, attributes: [
            .foregroundColor: NSColor.white, .font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .semibold)
        ])
        speed.setAccessibilityValueDescription(label)
        play.setAccessibilityValueDescription("Hastighet " + label)
        for option in play.menu?.items ?? [] {
            option.state = option.tag == speedIndex ? .on : .off
            option.isEnabled = speeds[option.tag].rate >= 1 || player.currentItem?.canPlaySlowForward == true
        }
    }

    @objc private func slideVolume() { setVolume(Int(volume.doubleValue.rounded())) }
    @objc private func pickVolume(_ item: NSMenuItem) { setVolume(item.tag) }

    @discardableResult private func setVolume(_ level: Int) -> Bool {
        guard player.currentItem?.status == .readyToPlay else { return false }
        player.volume = Float(min(100, max(0, level))) / 100
        updateAudio()
        return true
    }

    private func updateAudio(notify: Bool = true) {
        let silent = player.isMuted || player.volume == 0
        icon(audio, silent ? "speaker.slash.fill" : "speaker.wave.2.fill",
             silent ? "Slå på ljud" : "Stäng av ljud")
        let percent = volumePercent
        let value = "\(percent) %" + (player.isMuted ? ", avstängt" : "")
        audio.setAccessibilityValueDescription("Volym " + value)
        volume.doubleValue = Double(percent)
        volume.setAccessibilityValueDescription(value)
        for item in audio.menu?.items ?? [] { item.state = item.tag == percent ? .on : .off }
        if notify {
            showFeedback(speed: false)
            updateClock()
            NSAccessibility.post(element: audio, notification: .valueChanged)
            if !volume.isHidden { NSAccessibility.post(element: volume, notification: .valueChanged) }
        }
    }

    @objc private func mute() {
        guard player.currentItem != nil else { return }
        if player.volume == 0 {
            player.volume = 0.1
            player.isMuted = false
        } else {
            player.isMuted.toggle()
        }
        userMuted = player.isMuted
        updateAudio()
    }

    @objc private func back() { seek(playhead - 10) }
    @objc private func forwardTen() { seek(playhead + 10) }
    @objc private func scrub() { seek(timeline.doubleValue) }

    @discardableResult private func seek(_ seconds: Double, notify: Bool = true,
                                         scripted: Bool = false,
                                         completion: ((Bool,Double)->Void)? = nil) -> Bool {
        guard let item = player.currentItem, item.status == .readyToPlay,
              let time = LocalMovie.target(seconds, duration: item.duration.seconds) else { return false }
        if !scripted { completeScripted(false) }
        feedbackUntil = 0
        finished = time >= item.duration.seconds
        // Replay can be pressed before AVPlayer completes the seek to the end.
        if finished { player.pause() }
        // A superseded seek can finish after the next keypress, even at the same target.
        let id = UUID()
        pendingSeek = (id, time)
        player.seek(to: CMTime(seconds: time, preferredTimescale: 600),
                    toleranceBefore: LocalMovie.seekTolerance,
                    toleranceAfter: LocalMovie.seekTolerance) { [weak self,weak item] finished in
            DispatchQueue.main.async { [weak self] in
                guard let self, let item, self.player.currentItem === item,
                      self.pendingSeek?.id == id else { return }
                self.pendingSeek = nil
                let actual = self.player.currentTime().seconds
                let accepted = finished && actual.isFinite && abs(actual-time) <= 0.1
                completion?(accepted,actual.isFinite && actual >= 0 ? actual : 0)
                if !scripted && accepted { self.reportScriptedState(.seek) }
            }
        }
        timeline.maxValue = item.duration.seconds
        timeline.doubleValue = time
        updatePlayControl(notify: notify)
        reveal()
        updateClock()
        if notify { NSAccessibility.post(element: timeline, notification: .valueChanged) }
        return true
    }

    func scriptedPlay(_ completion: @escaping ScriptedCompletion) -> Bool {
        guard scriptedWait == nil, let item = player.currentItem,
              item.status == .readyToPlay else { return false }
        if finished {
            scriptedWait = .replay(completion)
            let accepted = seek(0,notify:false,scripted:true) { [weak self] ok,current in
                guard let self, let wait = self.scriptedWait,
                      case .replay(let completion) = wait else { return }
                guard ok else { self.completeScripted(false); return }
                self.scriptedWait = .play(current,completion)
                self.player.rate = self.speeds[self.speedIndex].rate
                self.updatePlayControl(playing:true)
            }
            if !accepted { completeScripted(false) }
            return accepted
        }
        let baseline = player.currentTime().seconds
        scriptedWait = .play(baseline.isFinite ? baseline : 0,completion)
        player.rate = speeds[speedIndex].rate
        updatePlayControl(playing:true)
        return true
    }

    func scriptedPause(_ completion: @escaping ScriptedCompletion) -> Bool {
        guard scriptedWait == nil, player.currentItem?.status == .readyToPlay else { return false }
        scriptedWait = .pause(completion)
        player.pause()
        updatePlayControl(playing:false)
        return true
    }

    func scriptedSeek(_ seconds: Double, completion: @escaping ScriptedCompletion) -> Bool {
        guard scriptedWait == nil else { return false }
        scriptedWait = .seek(completion)
        let accepted = seek(seconds,notify:false,scripted:true) { [weak self] ok,_ in
            self?.completeScripted(ok)
        }
        if !accepted { completeScripted(false) }
        return accepted
    }

    @objc private func failed() {
        cleanup()
        bar.isHidden = true
        compactClock.isHidden = true
        exit.isHidden = false
        expand.isHidden = true
        message.stringValue = audioOnly ? "Ljudet kunde inte spelas. Stäng med Esc." : "Videon kunde inte spelas. Stäng med Esc."
        message.isHidden = false
        NSAccessibility.post(element: message, notification: .valueChanged)
    }

    private func replacePlayer() {
        let gain = player.volume
        player = AVPlayer()
        player.volume = gain
    }

    private func cleanup() {
        player.pause()
        let terminal = completeScripted(false,active:false)
        nativePlayBaseline = nil
        if !terminal { reportScriptedState(.close,active:false) }
        scriptedStateObserver = nil
        pendingSeek = nil
        feedbackUntil = 0
        timer?.invalidate()
        timer = nil
        for observation in observers { NotificationCenter.default.removeObserver(observation) }
        observers.removeAll()
        picture.player = nil
        player.replaceCurrentItem(with: nil)
        if let stream = progressiveMovie, stream.completedFile == nil {
            // Failed or cancelled range requests can outlive the current item.
            replacePlayer()
            stream.cancel()
        }
        progressiveMovie = nil
        if let file {
            try? FileManager.default.removeItem(at: file)
            self.file = nil
        }
    }

    @objc private func parentClosing(_ note: Notification) {
        browser = nil
        close()
    }

    private func dismissPanel() {
        guard let panel = window else { return }
        window = nil
        panel.delegate = nil
        panel.contentView = nil
        panel.parent?.removeChildWindow(panel)
        panel.close()
        restorePresentation()
    }

    @objc func close() {
        guard browser != nil || inlineHost != nil || window != nil || file != nil else { return }
        dismissPanel()
        finish()
    }

    func windowWillClose(_ notification: Notification) {
        if let window { window.parent?.removeChildWindow(window) }
        window = nil
        finish()
    }

    private func finish() {
        cleanup()
        restorePresentation()
        NotificationCenter.default.removeObserver(self)
        let refocus = surface.window?.firstResponder === surface
        surface.removeFromSuperview()
        if let browser, browser.isVisible {
            browser.makeKeyAndOrderFront(nil)
            if refocus, let inlineHost { browser.makeFirstResponder(inlineHost) }
        }
        inlineHost = nil
        browser = nil
    }
}
