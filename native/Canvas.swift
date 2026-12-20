import AppKit
import CoreText
import ImageIO

private final class InertFrameView: NSScrollView {
    override var acceptsFirstResponder: Bool { false }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

private let toggleKey = NSAttributedString.Key("HiveToggleIndex")
private let destinationKey = NSAttributedString.Key("HiveDestination")
private let inlineImageKey = NSAttributedString.Key("HiveInlineImage")
private let runDelegateKey = NSAttributedString.Key(kCTRunDelegateAttributeName as String)
let ink = NSColor(srgbRed: 0.16, green: 0.13, blue: 0.11, alpha: 1)
let amber = NSColor(srgbRed: 0.57, green: 0.28, blue: 0.10, alpha: 1)

private final class InlineImagePlacement: NSObject {
    let index: Int
    let size: CGSize
    let label: String

    init(index: Int, size: CGSize, label: String) {
        self.index = index; self.size = size; self.label = label
    }
}

private func inlineImageDelegate(_ placement: InlineImagePlacement) -> CTRunDelegate? {
    var callbacks = CTRunDelegateCallbacks(
        version:kCTRunDelegateVersion1,
        dealloc:{ ref in Unmanaged<InlineImagePlacement>.fromOpaque(ref).release() },
        getAscent:{ ref in Unmanaged<InlineImagePlacement>.fromOpaque(ref).takeUnretainedValue().size.height },
        getDescent:{ _ in 0 },
        getWidth:{ ref in Unmanaged<InlineImagePlacement>.fromOpaque(ref).takeUnretainedValue().size.width })
    let retained = Unmanaged.passRetained(placement)
    guard let delegate = CTRunDelegateCreate(&callbacks,retained.toOpaque()) else {
        retained.release()
        return nil
    }
    return delegate
}

private struct DrawLine {
    let line: CTLine
    let origin: CGPoint
    let bounds: CGRect
    let source: NSAttributedString
}

private func cssColor(_ value: String) -> NSColor? {
    let named = ["black":"000000", "white":"ffffff", "red":"ff0000", "green":"008000",
                 "blue":"0000ff", "gray":"808080", "grey":"808080", "purple":"800080", "navy":"000080"]
    var hex = value.hasPrefix("#") ? String(value.dropFirst()) : (named[value.lowercased()] ?? "")
    if hex.count == 3 { hex = hex.map { String(repeating: $0, count: 2) }.joined() }
    guard hex.count == 6, let n = UInt32(hex, radix: 16) else { return nil }
    return NSColor(srgbRed: CGFloat(n >> 16) / 255, green: CGFloat((n >> 8) & 255) / 255,
                   blue: CGFloat(n & 255) / 255, alpha: 1)
}

final class Canvas: NSView, NSTextFieldDelegate {
    override var isFlipped: Bool { true }
    private var inert = false
    override var acceptsFirstResponder: Bool { !inert }
    override func hitTest(_ point: NSPoint) -> NSView? { inert ? nil : super.hitTest(point) }
    var playVideo: (Int, String) -> Void = { _, _ in }
    var playAudio: (Int, String) -> Void = { _, _ in }
    var videoLayoutChanged: () -> Void = {}
    private var videoSurfaces: [Int:(url:String, frame:CGRect)] = [:]
    private var audioSurfaces: [Int:(url:String, frame:CGRect)] = [:]
    private(set) var imageBoxes: [Int:CGRect] = [:]
    func videoFrame(node: Int, url: String) -> CGRect? {
        guard let surface = videoSurfaces[node], surface.url == url else { return nil }
        return surface.frame
    }
    func audioFrame(node: Int, url: String) -> CGRect? {
        guard let surface = audioSurfaces[node], surface.url == url else { return nil }
        return surface.frame
    }
    func mediaFrame(_ target: MediaTarget) -> CGRect? {
        target.audioOnly ? audioFrame(node:target.node,url:target.url)
                         : videoFrame(node:target.node,url:target.url)
    }
    func mediaControl(_ target: MediaTarget, on page: Page?) -> (frame: CGRect, muted: Bool)? {
        guard let run = page?.runs.first(where:target.matches),
              let frame = mediaFrame(target) else { return nil }
        return (frame, target.audioOnly ? run.audioMuted == true : run.videoMuted == true)
    }
    var follow: (String) -> Void = { _ in }
    var clickNode: (Int, Bool) -> Void = { _, _ in }
    var edited: (Int, String) -> Void = { _, _ in }
    private var fields: [Int:NSTextField] = [:]
    private var toggles: [Int:NSButton] = [:]
    private var toggleActions = Set<String>()
    private var submitTargets: [String:Int] = [:]
    // Only set while dispatching a keyboard activation to the browser.
    private(set) var keyboardFilter: Int?

    private func stateOfToggle(_ run: Run) -> NSControl.StateValue {
        switch run.data {
        case "1": return .on
        case "mixed": return .mixed
        default: return .off
        }
    }

    @objc private func changeToggle(_ button: NSButton) {
        guard button.isEnabled, toggles.values.contains(where: { $0 === button }) else { return }
        // AppKit groups sibling radios by action. The DOM groups them by form
        // and name, and a handler may cancel the click. Await its actual state.
        for (index,view) in toggles { view.state = stateOfToggle(source[index]) }
        clickNode(button.tag, false)
    }

    private func placeToggle(_ index: Int, in box: CGRect) {
        let run = source[index]
        let button: NSButton
        if let old = toggles[index] {
            button = old
        } else {
            button = run.visual == "radio"
                ? NSButton(radioButtonWithTitle:"",target:self,action:#selector(changeToggle(_:)))
                : NSButton(checkboxWithTitle:"",target:self,action:#selector(changeToggle(_:)))
            toggles[index] = button
            addSubview(button)
        }
        button.tag = run.target
        button.isEnabled = run.target >= 0 && !waitingForImages
        button.allowsMixedState = run.data == "mixed"
        button.state = stateOfToggle(run)
        button.controlSize = scale > 1.15 ? .large : .regular
        button.setAccessibilityLabel(run.controlLabel ?? (run.visual == "radio" ? "Alternativ" : "Kryssruta"))
        button.frame = box.integral
        if button.isEnabled {
            let action = destination(run)
            toggleActions.insert(action)
            regions.append((action,box))
        }
    }
    private var controls: [String:Control] = [:]
    private var home = false
    private(set) var waitingForImages = false
    private var homeTint = NSColor.systemOrange
    var submitField: (Int) -> Void = { _ in }
    @objc private func commitField(_ field: NSTextField) { submitField(field.tag) }
    func value(_ id: Int) -> String { fields[id]?.stringValue ?? "" }
    func fill(_ id: Int, _ value: String) {
        guard let field = fields[id] else { return }
        field.stringValue = value
        edited(id,value)
        drafts[id] = value
    }
    private var drafts: [Int:String] = [:]

    func controlTextDidChange(_ notification: Notification) {
        guard let field = notification.object as? NSTextField else { return }
        drafts[field.tag] = field.stringValue
        edited(field.tag, field.stringValue)
    }

    var matchBounds: CGRect? { matches.indices.contains(matchIndex) ? matches[matchIndex] : nil }

    private func destination(_ run: Run) -> String {
        if run.videoURL != nil, let node = run.node { return "video:" + String(node) }
        if run.audioURL != nil, let node = run.node { return "audio:" + String(node) }
        return run.target >= 0 ? "node:" + String(run.target) : run.href
    }

    private func action(at point: CGPoint) -> String? {
        if let (_,box) = focusedLink, box.contains(point) { return regions[focused].0 }
        return regions.last(where: { $0.1.contains(point) })?.0
            ?? linkSurfaces.last(where: { $0.1.contains(point) })?.0
    }

    #if QH_SMOKE
    var focusedLinkTitle: String? { focusedLink?.0 }
    var hasKeyboardFocusRegion: Bool { regions.indices.contains(focused) }
    var posterBounds: CGRect? { regions.first(where: { $0.0.hasPrefix("video:") })?.1 }
    private(set) var contentExtentHeight: CGFloat = 0

    // Use the same target and hit order as mouseDown, including scripted anchors.
    func linkBounds(for run: Run, below y: CGFloat) -> CGRect? {
        guard !run.href.isEmpty else { return nil }
        let target = destination(run)
        // The text or image can be a scripted child with its own handler.
        // Verify each proposed point in normal paint order, including padding.
        for group in [regions,linkSurfaces] {
            for (_,box) in group.lazy.filter({ $0.0 == target && !$0.1.isEmpty && $0.1.minY >= y }).prefix(16) {
                if action(at:CGPoint(x:box.midX,y:box.midY)) == target { return box }
                guard min(box.width,box.height) > 8 else { continue }
                for x in [box.minX + 4,box.maxX - 4] {
                    for y in [box.minY + 4,box.maxY - 4] where action(at:CGPoint(x:x,y:y)) == target {
                        return CGRect(x:x-1,y:y-1,width:2,height:2)
                    }
                }
            }
        }
        return nil
    }
    #endif

    private func activate(_ action: String, pointer: Bool = false) {
        if action.hasPrefix("video:") {
            guard let node = Int(action.dropFirst(6)), let surface = videoSurfaces[node] else { return }
            playVideo(node, surface.url)
        } else if action.hasPrefix("audio:") {
            guard let node = Int(action.dropFirst(6)), let surface = audioSurfaces[node] else { return }
            playAudio(node, surface.url)
        } else if action.hasPrefix("menu:"), let i=Int(action.dropFirst(5)), menus.indices.contains(i) {
            let menu=NSMenu()
            for link in menus[i] {
                let item=menu.addItem(withTitle:link.label,action:#selector(choosePageLink(_:)),keyEquivalent:"")
                item.target=self; item.representedObject=link.url; item.toolTip=link.url
            }
            let rect=regions.first(where:{$0.0==action})?.1 ?? .zero
            menu.popUp(positioning:nil,at:CGPoint(x:rect.minX,y:rect.maxY),in:self)
        } else if action.hasPrefix("node:"), let node = Int(action.dropFirst(5)) { clickNode(node, pointer) }
        else { follow(action) }
    }
    private var lines: [DrawLine] = []
    private var dividers: [CGRect] = []
    private var anchors: [String: CGFloat] = [:]
    var requestedRun: Int?
    private(set) var requestedY: CGFloat?
    private var regions: [(String, CGRect)] = []
    private var focusLinks: [Int:String] = [:]
    private var focusedLink: (String, CGRect)? {
        guard window?.firstResponder === self, regions.indices.contains(focused),
              let label = focusLinks[focused] else { return nil }
        let font = NSFont.systemFont(ofSize:16*scale)
        let width = (label as NSString).size(withAttributes:[.font:font]).width + 24
        return (label, CGRect(x:visibleRect.minX+6,y:visibleRect.minY+6,
                              width:max(1,min(visibleRect.width-12,width)),height:24*scale+16))
    }

    override func resignFirstResponder() -> Bool {
        let resigned = super.resignFirstResponder()
        if resigned && focusLinks[focused] != nil { focused = -1; needsDisplay = true }
        return resigned
    }
    // Inner handlers win over the containing anchor. These mouse-only
    // fallbacks never add an extra Tab stop to scripted content.
    private var linkSurfaces: [(String, CGRect)] = []
    private struct OpenLink {
        let node: Int
        let tracks: [Track]
        let depth: Int
        let action: String
        let start: Int
        let x, y, width: CGFloat
        let padding: LinkInsets
        var left: CGFloat { x + padding.left }
        var available: CGFloat { max(1,width - padding.left - padding.right) }
    }
    private var focused = -1
    private var query = ""
    private var matches: [CGRect] = []
    private var matchIndex = -1
    private var source: [Run] = []
    private var imageLinks = Set<Int>()
    private var actionScope = NSObject()
    private var childFrames: [String:ChildFrame] = [:]
    private var frameViews: [NSScrollView] = []
    private var scale: CGFloat = 1

    private var pageColor: NSColor = .white
    private var backgrounds: [CGRect] = []
    private var paints: [(CGRect) -> Void] = []
    private var menus: [[PageLink]] = []

    @objc private func choosePageLink(_ item:NSMenuItem) {
        if let url = item.representedObject as? String { follow(url) }
    }

    private func imageBox(_ picture:CGImage, _ box:CGRect, mask: Bool = false, fit: Bool = false,
                          stretch: Bool = false) {
        paints.append { dirty in
            guard dirty.intersects(box), let ctx=NSGraphicsContext.current?.cgContext else { return }
            ctx.saveGState()
            ctx.clip(to:box)
            ctx.translateBy(x:box.midX,y:box.midY)
            ctx.scaleBy(x:1,y:-1)
            let x = box.width / CGFloat(picture.width), y = box.height / CGFloat(picture.height)
            let ratio = fit ? min(x,y) : max(x,y)
            let w=stretch ? box.width : CGFloat(picture.width)*ratio
            let h=stretch ? box.height : CGFloat(picture.height)*ratio
            let rect=CGRect(x:-w/2,y:-h/2,width:w,height:h)
            if mask {
                ctx.clip(to:rect,mask:picture)
                ctx.setFillColor(NSColor.white.cgColor)
                ctx.fill(rect)
            } else { ctx.draw(picture,in:rect) }
            ctx.restoreGState()
        }
    }

    private func drawVideoButton(_ box: CGRect, poster: CGImage?) {
        fill(box, NSColor(white:0.065,alpha:1), 0)
        if let poster { imageBox(poster, box, fit:true) }
        let radius = min(30 * scale, min(box.width, box.height) * 0.32)
        paints.append { _ in
            let x = box.midX, y = box.midY
            let disc = NSBezierPath(ovalIn:CGRect(x:x-radius,y:y-radius,width:2*radius,height:2*radius))
            NSColor(white:0.06,alpha:0.82).setFill()
            disc.fill()
            NSColor(white:1,alpha:0.55).setStroke()
            disc.stroke()
            let triangle = NSBezierPath()
            triangle.move(to:CGPoint(x:x-0.26*radius,y:y-0.41*radius))
            triangle.line(to:CGPoint(x:x+0.44*radius,y:y))
            triangle.line(to:CGPoint(x:x-0.26*radius,y:y+0.41*radius))
            triangle.close()
            NSColor.white.setFill()
            triangle.fill()
        }
    }

    private func drawAudioButton(_ box: CGRect, label: String) {
        let scale = min(1.5, self.scale)
        fill(box, NSColor(white:0.94,alpha:1), 12 * scale)
        paints.append { _ in
            let radius = min(19 * scale, box.height * 0.3)
            let center = CGPoint(x:box.minX + 30 * scale, y:box.midY)
            NSColor(white:0.12,alpha:1).setFill()
            NSBezierPath(ovalIn:CGRect(x:center.x-radius,y:center.y-radius,
                                       width:2*radius,height:2*radius)).fill()
            let triangle = NSBezierPath()
            triangle.move(to:CGPoint(x:center.x-0.22*radius,y:center.y-0.38*radius))
            triangle.line(to:CGPoint(x:center.x+0.42*radius,y:center.y))
            triangle.line(to:CGPoint(x:center.x-0.22*radius,y:center.y+0.38*radius))
            triangle.close(); NSColor.white.setFill(); triangle.fill()
            let font = NSFont.systemFont(ofSize:15*scale,weight:.medium)
            let text = NSAttributedString(string:label,attributes:[.font:font,.foregroundColor:ink])
            text.draw(in:CGRect(x:center.x+radius+12*scale,y:box.midY-10*scale,
                                width:max(1,box.maxX-center.x-radius-24*scale),height:22*scale))
        }
    }

    private func fill(_ box:CGRect, _ color:NSColor, _ radius:CGFloat) {
        paints.append { _ in
            color.setFill()
            NSBezierPath(roundedRect:box,xRadius:radius,yRadius:radius).fill()
        }
    }

    private func pill(_ title:String, rect:CGRect, background:NSColor, foreground:NSColor, action:String) {
        fill(rect,background,8*scale)
        let font=NSFont.systemFont(ofSize:15*scale,weight:.medium)
        paints.append { _ in
            let text = NSAttributedString(string:title,attributes:[.font:font,.foregroundColor:foreground])
            let size=text.size()
            guard let ctx=NSGraphicsContext.current?.cgContext else { return }
            let line=CTLineCreateWithAttributedString(text)
            var ascent:CGFloat=0, descent:CGFloat=0
            _=CTLineGetTypographicBounds(line,&ascent,&descent,nil)
            ctx.saveGState()
            ctx.translateBy(x:rect.midX-size.width/2,y:rect.midY+(ascent-descent)/2)
            ctx.scaleBy(x:1,y:-1); ctx.textMatrix = .identity; ctx.textPosition = .zero
            CTLineDraw(line,ctx)
            ctx.restoreGState()
        }
        if !action.isEmpty { regions.append((action,rect)) }
    }

    // Only collapse navigation bars composed entirely of logo, links and menu controls.
    private func banner(_ runs:[Run], width:CGFloat, top:CGFloat, plain:inout String) -> CGFloat? {
        guard let logo=runs.first(where:{$0.kind=="image"}), let picture=bitmaps[logo.image],
              picture.width > picture.height, runs.filter({$0.kind=="image"}).count==1,
              !runs.contains(where:{$0.kind=="input" || $0.kind=="toggle" || $0.videoURL != nil || $0.audioURL != nil}) else { return nil }
        let items=runs.filter { $0.kind=="text" && !$0.data.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty && $0.visual != "drawer" }
        guard !items.isEmpty, items.count<=10, items.allSatisfy({!destination($0).isEmpty || $0.menu != nil}),
              !runs.contains(where:{$0.visual=="drawer"}) || items.contains(where:{$0.menu != nil}) else { return nil }
        let pad=min(40*scale,width*0.032)
        let ratio=CGFloat(picture.width)/CGFloat(picture.height)
        let w=min(48*scale*ratio,width*0.42), h=w/ratio
        let box=CGRect(x:pad,y:top+max(0,(104*scale-h)/2),width:w,height:h)

        let font=NSFont.systemFont(ofSize:15*scale,weight:.medium)
        let actions=items.filter { !$0.href.contains("#") || !$0.tracks.isEmpty }
        let maxWidth=width-2*pad
        guard actions.allSatisfy({ ($0.data.trimmingCharacters(in:.whitespacesAndNewlines) as NSString).size(withAttributes:[.font:font]).width+36*scale < maxWidth }) else { return nil }
        imageBox(picture,box)
        if !destination(logo).isEmpty { regions.append((destination(logo),box)) }
        var x=width-pad, bottom=max(box.maxY+20*scale,top+104*scale)
        var y=top+30*scale
        for item in actions.reversed() {
            let label=item.data.trimmingCharacters(in:.whitespacesAndNewlines)
            let size=(label as NSString).size(withAttributes:[.font:font]).width+36*scale
            if x-size < (y==top+30*scale ? box.maxX+pad : pad) {
                y=bottom; x=width-pad; bottom=y+58*scale
            }
            x-=size
            let rect=CGRect(x:x,y:y,width:size,height:44*scale)
            var target=destination(item)
            if let links=item.menu {
                target="menu:"+String(menus.count)
                menus.append(links)
            }
            let primary=item.menu != nil
            pill(label,rect:rect,background:primary ? (cssColor(item.accent ?? "") ?? .systemBlue) : NSColor(white:0.93,alpha:1),
                 foreground:primary ? .white : .black,action:target)
            x-=14*scale
            plain+=label+"\n"
        }
        return bottom
    }

    private var bitmaps: [String:CGImage] = [:]
    private var encoded: [String:String] = [:]

    private func thumbnail(_ value: String) -> CGImage? {
        guard let data = Data(base64Encoded:value) else { return nil }
        if data.starts(with:"<svg ".utf8) {
            return NSImage(data:data)?.cgImage(forProposedRect:nil,context:nil,hints:nil)
        }
        guard
              let src = CGImageSourceCreateWithData(data as CFData, nil),
              let info = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString:Any],
              let w = info[kCGImagePropertyPixelWidth] as? Int, let h = info[kCGImagePropertyPixelHeight] as? Int,
              w > 0, h > 0, w <= 16384, h <= 16384, w*h <= 20000000 else { return nil }
        let options: [CFString:Any] = [kCGImageSourceCreateThumbnailFromImageAlways:true,
                                       kCGImageSourceCreateThumbnailWithTransform:true,
                                       kCGImageSourceShouldCacheImmediately:true,
                                       kCGImageSourceThumbnailMaxPixelSize:1400]
        return CGImageSourceCreateThumbnailAtIndex(src, 0, options as CFDictionary)
    }

    func show(_ runs: [Run], images: [String:String], frames: [String:ChildFrame] = [:], scale: CGFloat, edits: [Int:String] = [:], controls: [String:Control] = [:], home: Bool = false, tint: NSColor = .systemOrange, provisional: Bool = false, completing: Bool = false,
              submitTargets: [String:Int] = [:], restoringFilter: Int? = nil) {
        self.controls = controls; self.home = home; homeTint = tint
        childFrames = frames
        self.submitTargets = submitTargets
        let previous = regions.indices.contains(focused) ? regions[focused].0 : nil
        let restore = restoringFilter.map { "node:" + String($0) }
        // The second frame adds image data to the same document. Keep the field
        // editor, selection and any partially composed text attached to their views.
        for button in toggles.values { button.removeFromSuperview() }
        toggles.removeAll()
        if !completing {
            for field in fields.values { field.removeFromSuperview() }
            fields = [:]; drafts = edits
            focused = -1; query = ""; matches = []; matchIndex = -1
        }
        waitingForImages = provisional
        if images != encoded {
            var next = [String:CGImage]()
            for (url,bytes) in images {
                next[url] = encoded[url] == bytes ? bitmaps[url] : thumbnail(bytes)
            }
            encoded = images
            bitmaps = next
        }
        source = runs
        imageLinks = provisional || home ? [] : Run.missingImageLinks(runs) { bitmaps[$0] != nil }
        self.scale = scale
        reflow()
        if let previous, completing || (previous == restore && toggleActions.contains(previous)) {
            focused = regions.firstIndex { $0.0 == previous } ?? -1
        }
    }

    private func attributes(_ r: Run) -> [NSAttributedString.Key: Any] {
        let px = r.size.hasSuffix("px") ? Double(r.size.dropLast(2)) : nil
        let size = CGFloat(min(96, max(9, px ?? 16))) * scale
        let weight: NSFont.Weight = r.bold ? .bold : (r.medium == true ? .medium : .regular)
        var font = r.mono ? NSFont.monospacedSystemFont(ofSize: size, weight: weight)
                          : NSFont.systemFont(ofSize: size, weight: weight)
        if !r.mono && r.family == "serif", let descriptor = font.fontDescriptor.withDesign(.serif) {
            font = NSFont(descriptor: descriptor, size: size) ?? font
        }
        if r.italic { font = NSFontManager.shared.convert(font, toHaveTrait: .italicFontMask) }
        let action = destination(r)
        // A remaining inheritance keyword means no ancestor supplied a color.
        let color: NSColor
        switch r.color.lowercased() {
        case "inherit", "currentcolor": color = ink
        default: color = cssColor(r.color) ?? (action.isEmpty || r.visual == "filter-label" ? ink : amber)
        }
        var a: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: color]
        let lines = r.textLines ?? (action.isEmpty ? 0 : 1)
        if !home && r.visual != "description" && lines & 1 != 0 {
            a[.underlineStyle] = NSUnderlineStyle.single.rawValue
        }
        if lines & 2 != 0 { a[.strikethroughStyle] = NSUnderlineStyle.single.rawValue }
        if !action.isEmpty { a[destinationKey] = action }
        return a
    }

    func reflow() {
        guard let clip = enclosingScrollView?.contentView else { return }
        for view in frameViews { view.removeFromSuperview() }
        frameViews = []
        let width = max(1, clip.bounds.width)
        let outer = home ? max(20, (width - 528) / 2) : min(12, width * 0.02)
        let contentWidth = max(1, width - 2 * outer)
        var margin = outer, measure = contentWidth
        var flow = Flow()
        // A flex header can contain a whole drawer alongside one short button.
        // Stack those containers and let the drawer use the viewport for its own grid.
        var painted = [Int:Set<Int>]()
        var nested = Set<Int>()
        if !home {
            for run in source where run.kind == "input" || run.kind == "toggle" || run.kind == "image" || run.kind == "frame" ||
                (run.kind == "text" && !run.data.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty) {
                for track in run.tracks { painted[track.owner,default:[]].insert(track.child) }
            }
            // An unpainted icon or hidden flex sibling must not force the enclosing grid
            // to collapse. Count only the tracks that will actually claim horizontal space.
            for run in source where run.tracks.count > 1 {
                let active = run.tracks.filter { (painted[$0.owner]?.count ?? 0) > 1 }
                if let inner = active.last, inner.cols > 1 {
                    for outerTrack in active.dropLast() where outerTrack.cols * inner.cols > Int(contentWidth / (150 * scale)) {
                        nested.insert(outerTrack.owner)
                    }
                }
            }
        }
        func usableTracks(_ tracks: [Track]) -> [Track] {
            if home { return tracks }
            return tracks.filter { t in
                !nested.contains(t.owner) && (painted[t.owner]?.count ?? 0) > 1 &&
                    (t.cols <= 1 || CGFloat(t.cols) * 112 * scale <= contentWidth)
            }
        }
        var path: [Track] = []
        var y: CGFloat = home ? homeTop + 56 : (source.contains(where:{$0.banner != nil}) ? 0 : 12)
        var paragraph = NSMutableAttributedString(string: "")
        // An unavailable thumbnail may already have a clickable caption. Use
        // its painted line as the Back anchor without adding a second action.
        var captions: [(offset:Int, image:Int)] = []
        func markCaption(_ index: Int) {
            let label = source[index]
            guard !home, !waitingForImages, !label.href.isEmpty else { return }
            var i = index
            if label.kind == "text" {
                while i > 0 {
                    let prior = source[i-1]
                    if prior.kind != "space" {
                        guard prior.target == label.target, prior.href == label.href else { return }
                        if prior.kind != "block" && prior.kind != "line" &&
                            !(prior.kind == "text" && prior.data.allSatisfy({ $0.isWhitespace })) { break }
                    }
                    i -= 1
                }
                guard i > 0, source[i-1].data.isEmpty else { return }
                i -= 1
            }
            let image = source[i]
            guard image.canShowImageLink, bitmaps[image.image] == nil,
                  image.href == label.href, image.target == label.target, !imageLinks.contains(i),
                  mediaWidth(image.mediaWidth,intrinsic:180,available:measure,scale:scale) > 0 else { return }
            captions.append((paragraph.length,i))
        }
        var pendingSpace = false
        var indent: CGFloat = 0
        var align = "start"
        var plain = ""
        paints = []; menus = []
        // Reserve in opening order so an enclosing fill always precedes its
        // children. Unclosed and empty blocks keep a zero-height rectangle.
        pageColor = .white
        backgrounds.removeAll(keepingCapacity:true)
        var openBlocks: [(node: Int?, tracks: [Track], slot: Int)] = []
        var link: OpenLink?
        linkSurfaces.removeAll(keepingCapacity:true)
        videoSurfaces.removeAll(keepingCapacity:true)
        audioSurfaces.removeAll(keepingCapacity:true)
        imageBoxes.removeAll(keepingCapacity:true)
        toggleActions.removeAll()
        var hasToggle = false
        var hasInlineImage = false
        lines = []; dividers = []; regions = []; anchors = [:]
        focusLinks = [:]
        var focusSlots: [Int:Int] = [:]
        requestedY = nil

        func flush() {
            pendingSpace = false
            guard paragraph.length > 0 else { return }
            let text = NSAttributedString(attributedString: paragraph)
            let typesetter = CTTypesetterCreateWithAttributedString(text)
            let primary = home && (text.attribute(destinationKey, at:0, effectiveRange:nil) as? String) == "hive:open"
            let padding: CGFloat = primary ? 22 : 0
            if primary { y += 24 }
            let available = max(1, measure - indent - 2 * padding)
            var cursor = 0, caption = 0
            while cursor < text.length {
                var count = CTTypesetterSuggestLineBreak(typesetter, cursor, Double(available))
                if count == 0 { count = (text.string as NSString).rangeOfComposedCharacterSequence(at: cursor).length }
                let line = CTTypesetterCreateLine(typesetter, CFRange(location: cursor, length: count))
                var ascent: CGFloat = 0, descent: CGFloat = 0, leading: CGFloat = 0
                let length = CTLineGetTypographicBounds(line, &ascent, &descent, &leading)
                var inlineHeight: CGFloat = 0
                var fontHeight: CGFloat = 0
                if hasInlineImage {
                    let range = NSRange(location: cursor, length: count)
                    text.enumerateAttribute(inlineImageKey, in: range) { value, _, _ in
                        if let placement = value as? InlineImagePlacement {
                            inlineHeight = max(inlineHeight, placement.size.height)
                        }
                    }
                    if inlineHeight > 0 {
                        text.enumerateAttribute(.font, in: range) { value, _, _ in
                            if let font = value as? NSFont {
                                fontHeight = max(fontHeight, font.ascender - font.descender + max(font.leading, 2))
                            }
                        }
                    }
                }
                // Text benefits from generous leading, but scaling a tall replaced
                // element's ascent by the same factor creates artificial space below
                // the image. Keep the normal text rhythm for icons and use the exact
                // Core Text extent plus minimal leading when an image is taller.
                let baseHeight = ascent + descent + max(leading, 2)
                let height = inlineHeight > 0
                    ? ceil(baseHeight + fontHeight * 0.18)
                    : ceil(baseHeight * 1.18)
                let slack = max(0, available - CGFloat(length))
                let x = margin + indent + padding + (align == "center" ? slack / 2 : (["end", "right"].contains(align) ? slack : 0))
                let box = CGRect(x: x, y: y, width: CGFloat(length), height: height)
                lines.append(DrawLine(line: line, origin: CGPoint(x: x, y: y + ascent),
                                      bounds: box, source: text))
                var inlineAreas: [Int:CGRect] = [:]
                if hasToggle {
                    text.enumerateAttribute(toggleKey,in:NSRange(location:cursor,length:count)) { value,range,_ in
                        guard let index = value as? Int else { return }
                        let a = CTLineGetOffsetForStringIndex(line,range.location,nil)
                        let b = CTLineGetOffsetForStringIndex(line,NSMaxRange(range),nil)
                        let side = max(20,min(height,abs(b-a)))
                        self.placeToggle(index,in:CGRect(x:x+min(a,b),y:box.midY-side/2,width:side,height:side))
                    }
                }
                if hasInlineImage {
                    text.enumerateAttribute(inlineImageKey,in:NSRange(location:cursor,length:count)) { value,range,_ in
                        guard let placement = value as? InlineImagePlacement else { return }
                        let start = CTLineGetOffsetForStringIndex(line,range.location,nil)
                        let end = CTLineGetOffsetForStringIndex(line,NSMaxRange(range),nil)
                        let image = CGRect(x:x+min(start,end),y:y+ascent-placement.size.height,
                                           width:placement.size.width,height:placement.size.height)
                        inlineAreas[placement.index] = image
                        if let picture = bitmaps[source[placement.index].image] {
                            imageBox(picture,image,stretch:true)
                        }
                        if source[placement.index].canShowImageLink { imageBoxes[placement.index] = image }
                    }
                }
                if primary {
                    if cursor == 0 {
                        regions.append(("hive:open", CGRect(x:margin,y:y-14,width:measure,height:height+28)))
                    } else if let last = regions.indices.last {
                        regions[last].1.size.height += height
                    }
                } else {
                    text.enumerateAttribute(destinationKey, in: NSRange(location: cursor, length: count)) { v, range, _ in
                        guard let url = v as? String else { return }
                        let a = CTLineGetOffsetForStringIndex(line, range.location, nil)
                        let b = CTLineGetOffsetForStringIndex(line, NSMaxRange(range), nil)
                        let placement = range.length == 1
                            ? text.attribute(inlineImageKey,at:range.location,effectiveRange:nil) as? InlineImagePlacement
                            : nil
                        let area = placement.flatMap { inlineAreas[$0.index] }
                            ?? CGRect(x: x + min(a,b), y: y, width: abs(b-a), height: height)
                        regions.append((url, home ? area.insetBy(dx:-8,dy:-6) : area))
                        while caption < captions.count && captions[caption].offset < NSMaxRange(range) {
                            if captions[caption].offset >= range.location && !area.isEmpty {
                                imageBoxes[captions[caption].image] = area
                            }
                            caption += 1
                        }
                    }
                }
                y += height; cursor += count
            }
            let accessible = NSMutableString(string:text.string)
            var labels: [(NSRange,String)] = []
            text.enumerateAttribute(inlineImageKey,in:NSRange(location:0,length:text.length)) { value,range,_ in
                if let placement = value as? InlineImagePlacement { labels.append((range,placement.label)) }
            }
            for (range,label) in labels.reversed() { accessible.replaceCharacters(in:range,with:label) }
            plain += (accessible as String) + "\n"
            paragraph = NSMutableAttributedString(string: "")
            captions.removeAll(keepingCapacity:true)
            hasToggle = false
            hasInlineImage = false
            // Author-spaced cards supply their own vertical rhythm.
            if link == nil || link?.padding.top == 0 { y += 7 * scale }
            y += primary ? 33 : (home ? 5 : 0)
        }

        let banners=Dictionary(grouping:source.filter{$0.banner != nil},by:{$0.banner!})
        var drawn=Set<Int>(), attempted=Set<Int>()
        var cover:CGRect?
        var suppressButton:Int?
        actionScope = NSObject()
        var unavailable: [NSAccessibilityCustomAction] = []
        for (index,r) in source.enumerated() {
            if let color = r.canvasColor { pageColor = cssColor(color) ?? .white }
            if r.kind == "focusLink" {
                guard let node = r.node, !r.href.isEmpty, !inert else { continue }
                let title = r.data.split(whereSeparator: { $0.isWhitespace }).joined(separator:" ")
                guard !title.isEmpty else { continue }
                // A clipped anchor can span several runs. Give it one keyboard
                // stop and no pointer target until it receives focus.
                let slot = focusSlots[node] ?? regions.count
                if slot == regions.count {
                    focusSlots[node] = slot
                    regions.append((destination(r),.zero))
                }
                focusLinks[slot] = (focusLinks[slot].map { $0 + " " } ?? "") + title
                plain += title + "\n"
                continue
            }
            if let id=r.banner {
                if drawn.contains(id) { continue }
                if attempted.insert(id).inserted, let group=banners[id],
                   let end=banner(group,width:width,top:lines.isEmpty && y==12 ? 0 : y,plain:&plain) {
                    drawn.insert(id); y=end; continue
                }
            }
            if index==suppressButton { continue }
            // A playable element and its optional poster share one box and one Tab stop.
            if r.visual == "poster", index+1 < source.count,
               source[index+1].node == r.node, source[index+1].videoURL != nil { continue }
            // Compare original track paths even if reflow collapsed columns.
            // A missing end marker must never color a sibling's cell.
            while let last = openBlocks.last, !r.tracks.starts(with:last.tracks) {
                openBlocks.removeLast()
            }
            let tracks = usableTracks(r.tracks)
            if path != tracks {
                flush()
                if let current = link, !r.tracks.starts(with:current.tracks) { link = nil }
                (margin, measure) = flow.move(to: tracks, y: &y, left:link?.left ?? outer,
                                             width:link?.available ?? contentWidth, scale:scale,
                                             positionedDepth:link?.depth ?? 0)
                path = tracks
            }
            if r.visual=="tile" || r.visual=="description", tracks.count==1, let t=tracks.last {
                let cell=(width-min(48*scale,width*0.048))/CGFloat(t.cols)
                let inset=min(40*scale,width*0.04)+cell*CGFloat(t.column)
                let iconSize=min(60*scale,cell*0.19)
                margin=inset+iconSize+14*scale
                measure=max(1,cell-iconSize-34*scale)
                if r.visual=="tile" {
                    if t.row > 0 { y+=18*scale }
                    let icon=CGRect(x:inset,y:y,width:iconSize,height:iconSize)
                    if let picture=bitmaps[r.image] {
                        fill(icon,cssColor(r.accent ?? "") ?? .systemBlue,iconSize/2)
                        imageBox(picture,icon.insetBy(dx:iconSize/6,dy:iconSize/6),mask:true)
                        regions.append((destination(r),icon))
                    }
                }
            }
            if let gap = r.marginTop, gap.isFinite && gap != 0 {
                flush()
                y = max(0, y + max(-2048, min(2048, gap)) * scale)
            }
            if requestedRun == index { requestedY = max(0, y-16) }
            if !r.anchor.isEmpty && anchors[r.anchor] == nil { anchors[r.anchor] = y }
            if let url = r.videoURL, let node = r.node {
                flush()
                let prev = index > 0 ? source[index-1] : nil
                let poster = prev.flatMap { $0.visual == "poster" && $0.node == node ? bitmaps[$0.image] : nil }
                let size = videoSize(r, poster:poster.map { CGSize(width:$0.width,height:$0.height) },
                                     available:measure, scale:scale)
                guard size.width > 0, size.height > 0 else { continue }
                let box = CGRect(origin:CGPoint(x:margin,y:y),size:size)
                drawVideoButton(box,poster:poster)
                videoSurfaces[node] = (url,box)
                regions.append((destination(r),box))
                plain += r.data + "\n"
                y = box.maxY + 7 * scale
                continue
            }
            if let url = r.audioURL, let node = r.node {
                flush()
                let width = mediaWidth(r.mediaWidth, intrinsic:320, available:measure, scale:scale)
                guard width >= 204 else { continue }
                let box = CGRect(x:margin,y:y,width:width,height:116)
                drawAudioButton(box,label:r.data)
                audioSurfaces[node] = (url,box)
                regions.append((destination(r),box))
                plain += r.data + "\n"
                y = box.maxY + 7 * scale
                continue
            }
            switch r.kind {
            case "frame":
                flush()
                guard let key = r.frame, let child = childFrames[key],
                      (1...8192).contains(child.width), (1...8192).contains(child.height) else { continue }
                let frameWidth = min(measure, CGFloat(child.width) * scale)
                let frameHeight = CGFloat(child.height) * scale
                // Align without CGRect.integral expanding a fixed author width
                // when the parent margin starts on a fractional point.
                let box = CGRect(x:margin.rounded(), y:y.rounded(),
                                 width:max(1, frameWidth.rounded()),
                                 height:max(1, frameHeight.rounded()))
                let viewport = InertFrameView(frame:box)
                viewport.drawsBackground = true; viewport.backgroundColor = .white
                viewport.borderType = .noBorder
                viewport.hasHorizontalScroller = false; viewport.hasVerticalScroller = false
                let childCanvas = Canvas(frame:CGRect(origin:.zero, size:box.size))
                childCanvas.inert = true
                viewport.documentView = childCanvas
                addSubview(viewport)
                childCanvas.show(child.runs, images:child.images, scale:scale)
                frameViews.append(viewport)
                y = box.maxY + 7 * scale
            case "toggle":
                // Reserve one em inside the real paragraph. Core Text determines
                // the button position, including wraps and responsive columns.
                if pendingSpace && paragraph.length > 0 {
                    paragraph.append(NSAttributedString(string:" "))
                }
                pendingSpace = false
                hasToggle = true
                paragraph.append(NSAttributedString(string:"\u{2003}",attributes:[
                    .font:NSFont.systemFont(ofSize:max(22,24*scale)), toggleKey:index
                ]))
            case "input":
                flush()
                let control = controls[String(r.target)]
                let field = fields[r.target] ?? (control?.kind == "password" ? NSSecureTextField() : NSTextField())
                if fields[r.target] == nil {
                    field.tag = r.target; field.delegate = self
                    field.target = self; field.action = #selector(commitField(_:))
                    field.placeholderString = control?.placeholder
                    field.setAccessibilityLabel(control?.name ?? "")
                    field.stringValue = drafts[r.target] ?? r.data
                    field.font = NSFont.systemFont(ofSize: 16 * scale)
                    fields[r.target] = field; addSubview(field)
                }
                if r.visual=="search", let area=cover, abs(y-area.maxY)<5,
                   let next=source.indices.dropFirst(index+1).prefix(32).first(where:{source[$0].kind=="text" && !source[$0].data.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty}),
                   let form=control?.form, form>=0, source[next].visual != "filter-label",
                   source[next].target>=0, (source[next].submitTarget ?? source[next].target) == submitTargets[String(form)] {
                    let span=min(552*scale,area.width-40), h=min(area.height,64*scale)
                    let button=min(span/3,110*scale)
                    let rect=CGRect(x:area.midX-span/2,y:area.midY-h/2,width:span,height:h)
                    let base=NSColor(white:0.965,alpha:1)
                    fill(rect,base,h/2)
                    let submit=CGRect(x:rect.maxX-button,y:rect.minY,width:button,height:h)
                    pill(source[next].data.trimmingCharacters(in:.whitespacesAndNewlines),rect:submit,background:cssColor(r.accent ?? "") ?? .systemBlue,foreground:.white,action:destination(source[next]))
                    field.isBordered=false; field.drawsBackground=false; field.font = .systemFont(ofSize:16*scale)
                    field.frame=CGRect(x:rect.minX+24*scale,y:rect.midY-12*scale,width:span-button-34*scale,height:26*scale)
                    suppressButton=next
                    plain+=source[next].data+"\n"
                    y+=48*scale
                    cover=nil
                    continue
                }
                field.isBordered=true; field.drawsBackground=true
                let height = max(24, field.fittingSize.height)
                field.frame = CGRect(x: margin, y: y, width: min(measure, 230 * scale), height: height)
                y += height + 7 * scale
            case "image":
                if r.inlineImage == true && r.visual == nil, let picture = bitmaps[r.image] {
                    let natural = CGSize(width:picture.width,height:picture.height)
                    let size = imageSize(r,bitmap:natural,available:measure,scale:scale)
                    guard size.width > 0, size.height > 0 else { continue }
                    if paragraph.length == 0 {
                        indent = min(measure / 2, CGFloat(r.indent) * 20 * scale); align = r.align
                    }
                    let a = attributes(r)
                    if pendingSpace && paragraph.length > 0 {
                        paragraph.append(NSAttributedString(string:" ",attributes:a))
                    }
                    pendingSpace = false
                    let placement = InlineImagePlacement(index:index,size:size,label:r.data)
                    if let delegate = inlineImageDelegate(placement) {
                        var imageAttributes = a
                        imageAttributes.removeValue(forKey:.underlineStyle)
                        imageAttributes.removeValue(forKey:.strikethroughStyle)
                        imageAttributes[inlineImageKey] = placement
                        imageAttributes[runDelegateKey] = delegate
                        paragraph.append(NSAttributedString(string:"\u{fffc}",attributes:imageAttributes))
                        hasInlineImage = true
                        continue
                    }
                }
                if r.visual=="cover", waitingForImages || bitmaps[r.image] != nil {
                    flush()
                    let wide=tracks.isEmpty
                    let w=wide ? width : measure
                    let box=CGRect(x:wide ? 0 : margin,y:y,width:w,height:min(w*0.56,max(180*scale,w*0.25)))
                    if let picture = bitmaps[r.image] { imageBox(picture,box) }
                    else { fill(box, NSColor(white:0.9,alpha:1), 0) }
                    y=box.maxY
                    if wide { cover=box }
                    if !destination(r).isEmpty { regions.append((destination(r),box)) }
                    if !r.data.isEmpty { plain += r.data + "\n" }
                    continue
                }
                if let picture = bitmaps[r.image] {
                    flush()
                    let w = mediaWidth(r.mediaWidth, intrinsic: CGFloat(picture.width), available: measure, scale: scale)
                    guard w > 0 else { continue }
                    let h = w * CGFloat(picture.height) / CGFloat(picture.width)
                    let box = CGRect(x:margin, y:y, width:w, height:h)
                    imageBox(picture,box,fit:true)
                    if r.canShowImageLink { imageBoxes[index] = box }
                    let action = destination(r)
                    if !action.isEmpty { regions.append((action,box)) }
                    plain += r.data + "\n"; y += h + 7 * scale
                } else if imageLinks.contains(index) {
                    let requested = mediaWidth(r.mediaWidth,intrinsic:180,available:measure,scale:scale)
                    guard requested > 0 else { continue }
                    let w = min(measure,180*scale,max(44*scale,requested))
                    flush()
                    let box = CGRect(x:margin,y:y,width:w,height:44*scale)
                    imageBoxes[index] = box
                    let action = destination(r)
                    let label = w >= 140*scale ? "Bild saknas  ↗" : (w >= 66*scale ? "Länk  ↗" : "↗")
                    pill(label,rect:box,background:NSColor(white:0.94,alpha:1),
                         foreground:NSColor(white:0.20,alpha:1),action:action)
                    let host = URLComponents(string:r.href)?.host ?? ""
                    let name = "Öppna bildlänk \(unavailable.count+1), \(host)"
                    unavailable.append(NSAccessibilityCustomAction(name:name) { [weak self, weak scope = actionScope] in
                        guard let self, let scope, scope === self.actionScope, !self.inert,
                              self.action(at:CGPoint(x:box.midX,y:box.midY)) == action
                        else { return false }
                        self.scrollToVisible(box)
                        self.activate(action)
                        return true
                    })
                    y = box.maxY + 7*scale
                } else if !r.data.isEmpty {
                    markCaption(index)
                    paragraph.append(NSAttributedString(string:r.data, attributes:attributes(r)))
                }
            case "rule":
                flush(); y += 10
                dividers.append(CGRect(x: margin, y: y, width: measure, height: 1))
                y += 22
            case "block", "item":
                flush()
                if r.linkBox == "end", let current = link, current.node == r.node, current.tracks == r.tracks {
                    y += current.padding.bottom
                    margin = current.x
                    measure = current.width
                    link = nil
                    let box = CGRect(x:margin,y:current.y,width:measure,height:y-current.y)
                    if !box.isEmpty && regions.count > current.start {
                        // Only a painted link gets a larger target. Coalesce
                        // wrapped lines when they have one identical action.
                        if regions[current.start...].allSatisfy({ $0.0 == current.action }) {
                            regions.removeSubrange(current.start...)
                            regions.append((current.action,box))
                        } else {
                            linkSurfaces.append((current.action,box))
                        }
                    }
                }
                if r.backgroundEnd == true {
                    if let block = openBlocks.last, block.node == r.node, block.tracks == r.tracks {
                        openBlocks.removeLast()
                        let top = backgrounds[block.slot].minY
                        if y.isFinite && y > top {
                            backgrounds[block.slot].size.height = y - top
                        }
                    }
                } else if let value = r.background, !value.isEmpty {
                    // Use the current Flow bounds, clipped horizontally to the
                    // parent. The existing paragraph and grid metrics stay intact.
                    let parent = openBlocks.last.map { backgrounds[$0.slot] }
                    let left = max(margin, parent?.minX ?? 0)
                    let right = min(margin + measure, parent?.maxX ?? width)
                    let box = CGRect(x:left,y:y,width:max(0,right-left),height:0)
                    let valid = value.utf8.count == 7 && value.first == "#" && value.dropFirst().allSatisfy { $0.isHexDigit }
                    let slot = backgrounds.count
                    openBlocks.append((r.node,r.tracks,slot))
                    backgrounds.append(box)
                    // Keep the fill in document order with images. Its height
                    // is only known when we reach the closing block.
                    if valid, let color = cssColor(value) {
                        paints.append { [weak self] dirty in
                            guard let box = self?.backgrounds[slot], !box.isEmpty,
                                  dirty.intersects(box) else { return }
                            color.setFill()
                            box.fill()
                        }
                    }
                }
                if let spec = r.linkBox, spec.hasPrefix("start:"), let node = r.node,
                   link == nil, !home, !r.href.isEmpty, measure > 0 {
                    let inset = LinkInsets(spec.dropFirst(6),scale:scale,width:measure)
                    let current = OpenLink(node:node,tracks:r.tracks,depth:tracks.count,action:destination(r),
                                           start:regions.count,x:margin,y:y,width:measure,padding:inset)
                    link = current
                    margin = current.left
                    measure = current.available
                    y += inset.top
                }
                if r.kind == "item" {
                    indent = min(measure / 2, CGFloat(r.indent) * 20 * scale); align = r.align
                    paragraph.append(NSAttributedString(string: r.data + "  ", attributes: attributes(r)))
                }
            case "line":
                if paragraph.length == 0 { y += 18 * scale } else { flush() }
            case "space": pendingSpace = true
            case "text":
                if paragraph.length == 0 { indent = min(measure / 2, CGFloat(r.indent) * 20 * scale); align = r.align }
                let a = attributes(r)
                if r.pre {
                    let parts = r.data.components(separatedBy: "\n")
                    for (i, part) in parts.enumerated() {
                        if i > 0 { if paragraph.length == 0 { y += 18 * scale } else { flush() } }
                        if i == 0 && !part.isEmpty { markCaption(index) }
                        paragraph.append(NSAttributedString(string: part, attributes: a))
                    }
                } else {
                    let spaces = CharacterSet(charactersIn: " \t\r\n\u{000c}")
                    let words = r.data.components(separatedBy: spaces).filter { !$0.isEmpty }
                    if words.isEmpty { if !r.data.isEmpty { pendingSpace = true }; continue }
                    let leading = r.data.unicodeScalars.first.map(spaces.contains) ?? false
                    let prefix = paragraph.length > 0 && (leading || pendingSpace) ? " " : ""
                    markCaption(index)
                    paragraph.append(NSAttributedString(string: prefix + words.joined(separator: " "), attributes: a))
                    pendingSpace = r.data.unicodeScalars.last.map(spaces.contains) ?? false
                }
            default: break
            }
        }
        flush()
        _ = flow.move(to: [], y: &y, left: outer, width: contentWidth, scale: scale)
        let contentHeight = max(clip.bounds.height, y + 44)
        #if QH_SMOKE
        contentExtentHeight = contentHeight
        #endif
        setFrameSize(NSSize(width: width, height: contentHeight))
        videoLayoutChanged()
        setAccessibilityElement(true); setAccessibilityRole(.staticText); setAccessibilityValue(plain)
        let actions: [NSAccessibilityCustomAction] = home ? source.compactMap { run in
            guard run.href.hasPrefix("hive:"), !run.data.isEmpty else { return nil }
            return NSAccessibilityCustomAction(name:run.data) { [weak self] in
                guard let self, self.home, self.source.contains(where: { $0.href == run.href }) else { return false }
                self.follow(run.href)
                return true
            }
        } : source.compactMap { run in
            guard let node = run.node else { return nil }
            if let audio = run.audioURL, audioFrame(node:node,url:audio) != nil {
                return NSAccessibilityCustomAction(name:run.data) { [weak self] in
                    guard let self, let frame = self.audioFrame(node:node,url:audio) else { return false }
                    self.scrollToVisible(frame); self.playAudio(node,audio); return true
                }
            }
            guard let video = run.videoURL, videoFrame(node:node,url:video) != nil else { return nil }
            // Blob handles and node numbers can repeat in a new document.
            return NSAccessibilityCustomAction(name:run.data) { [weak self, weak scope = actionScope] in
                guard let self, !video.hasPrefix("blob:") || scope === self.actionScope,
                      let frame = self.videoFrame(node:node,url:video) else { return false }
                self.scrollToVisible(frame); self.playVideo(node,video); return true
            }
        }
        let jumps: [NSAccessibilityCustomAction] = focusLinks.keys.sorted().compactMap { slot in
            guard let name = focusLinks[slot], regions.indices.contains(slot) else { return nil }
            let target = regions[slot].0
            return NSAccessibilityCustomAction(name:name) { [weak self, weak scope = actionScope] in
                guard let self, let scope, scope === self.actionScope, self.focusLinks[slot] == name, self.regions.indices.contains(slot),
                      self.regions[slot].0 == target else { return false }
                self.activate(target)
                return true
            }
        }
        setAccessibilityCustomActions(jumps + actions + unavailable)
        if !query.isEmpty { indexMatches() }
        window?.invalidateCursorRects(for: self)
        needsDisplay = true
    }

    private var homeTop: CGFloat {
        max(18, ((enclosingScrollView?.contentSize.height ?? 600) - 282) / 2)
    }

    private func drawHome() {
        NSColor(srgbRed:0.978,green:0.976,blue:0.966,alpha:1).setFill()
        bounds.fill()
        hiveMark?.draw(in:CGRect(x:bounds.midX-21,y:homeTop,width:42,height:42),from:.zero,
                       operation:.sourceOver,fraction:1,respectFlipped:true,hints:nil)
        for (action,rect) in regions where action == "hive:open" {
            let shape = NSBezierPath(roundedRect:rect,xRadius:rect.height/2,yRadius:rect.height/2)
            NSGraphicsContext.saveGraphicsState()
            let shadow = NSShadow()
            shadow.shadowColor = NSColor.black.withAlphaComponent(0.09)
            shadow.shadowBlurRadius = 12; shadow.shadowOffset = NSSize(width:0,height:-3); shadow.set()
            NSColor.white.setFill(); shape.fill()
            NSGraphicsContext.restoreGraphicsState()
            NSColor.black.withAlphaComponent(0.10).setStroke(); shape.lineWidth=0.8; shape.stroke()
            if scale <= 1.15 && rect.width > 390 {
                let badge = NSRect(x:rect.maxX-60,y:rect.midY-12,width:44,height:24)
                homeTint.withAlphaComponent(0.22).setFill()
                NSBezierPath(roundedRect:badge,xRadius:6,yRadius:6).fill()
                let shortcut = NSAttributedString(string:"⌘L",
                    attributes:[.font:NSFont.systemFont(ofSize:12,weight:.medium),.foregroundColor:ink])
                let size = shortcut.size()
                shortcut.draw(at:NSPoint(x:badge.midX-size.width/2,y:badge.midY-size.height/2))
            }
        }
    }

    override func draw(_ dirty: NSRect) {
        if home { drawHome() } else { pageColor.setFill(); dirty.fill() }
        for paint in paints { paint(dirty) }
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        NSColor(white: 0.83, alpha: 1).setFill()
        for rect in dividers where dirty.intersects(rect) { rect.fill() }
        for (i, rect) in matches.enumerated() where dirty.intersects(rect) {
            (i == matchIndex ? NSColor.systemOrange.withAlphaComponent(0.65) : NSColor.systemYellow.withAlphaComponent(0.45)).setFill()
            rect.fill()
        }
        for row in lines where dirty.intersects(row.bounds.insetBy(dx: -2, dy: -4)) {
            ctx.saveGState()
            ctx.translateBy(x: row.origin.x, y: row.origin.y)
            ctx.scaleBy(x: 1, y: -1)
            ctx.textMatrix = .identity
            ctx.textPosition = .zero
            CTLineDraw(row.line, ctx)
            ctx.restoreGState()
        }
        if let (label,box) = focusedLink {
            NSColor.black.setFill()
            NSBezierPath(roundedRect:box,xRadius:5,yRadius:5).fill()
            (label as NSString).draw(in:box.insetBy(dx:10,dy:8),
                withAttributes:[.font:NSFont.systemFont(ofSize:16*scale),.foregroundColor:NSColor.white])
        } else if regions.indices.contains(focused) && focusLinks[focused] == nil {
            amber.setStroke()
            NSBezierPath(roundedRect: regions[focused].1.insetBy(dx: -3, dy: -1), xRadius: 3, yRadius: 3).stroke()
        }
    }

    private func indexMatches() {
        matches = []
        guard !query.isEmpty else { return }
        // Search each paragraph once. Keep hits that cross a soft line break.
        var cursor = 0
        while cursor < lines.count {
            let start = cursor
            let source = lines[start].source
            while cursor < lines.count && lines[cursor].source === source { cursor += 1 }
            let string = source.string as NSString
            var offset = 0, rowIndex = start
            while offset < string.length {
                let found = string.range(of: query, options: [.caseInsensitive, .diacriticInsensitive],
                                         range: NSRange(location: offset, length: string.length - offset))
                if found.location == NSNotFound || found.length == 0 { break }
                offset = NSMaxRange(found)
                while rowIndex < cursor {
                    let range = CTLineGetStringRange(lines[rowIndex].line)
                    if range.location + range.length > found.location { break }
                    rowIndex += 1
                }
                var i = rowIndex
                var box = CGRect.null
                while i < cursor {
                    let row = lines[i]
                    let range = CTLineGetStringRange(row.line)
                    let overlap = NSIntersectionRange(found, NSRange(location: range.location, length: range.length))
                    if overlap.length == 0 { break }
                    let a = CTLineGetOffsetForStringIndex(row.line, overlap.location, nil)
                    let b = CTLineGetOffsetForStringIndex(row.line, NSMaxRange(overlap), nil)
                    box = box.union(CGRect(x: row.origin.x + min(a,b), y:row.bounds.minY, width:abs(a-b), height:row.bounds.height))
                    i += 1
                }
                if !box.isNull { matches.append(box) }
            }
        }
        if matchIndex >= matches.count { matchIndex = -1 }
    }

    @discardableResult
    func find(_ term: String? = nil, reverse: Bool = false) -> Bool {
        if let term {
            query = term; matchIndex = -1
            indexMatches()
        }
        guard !matches.isEmpty else { needsDisplay = true; return false }
        if matchIndex < 0 { matchIndex = reverse ? matches.count-1 : 0 }
        else { matchIndex = (matchIndex + (reverse ? matches.count-1 : 1)) % matches.count }
        scrollToVisible(matches[matchIndex].insetBy(dx: -4, dy: -12)); needsDisplay = true
        return true
    }

    override func resetCursorRects() {
        for (_, rect) in regions where rect.intersects(visibleRect) { addCursorRect(rect, cursor: .pointingHand) }
        for (_, rect) in linkSurfaces where rect.intersects(visibleRect) { addCursorRect(rect, cursor: .pointingHand) }
    }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        let p = convert(event.locationInWindow, from: nil)
        if let hit = action(at:p) { activate(hit, pointer: true) }
    }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 48 && !regions.isEmpty {
            let backward = event.modifierFlags.contains(.shift)
            if !regions.indices.contains(focused) { focused = backward ? regions.count - 1 : 0 }
            else { focused = (focused + (backward ? regions.count - 1 : 1)) % regions.count }
            if focusLinks[focused] == nil { scrollToVisible(regions[focused].1) }
            needsDisplay = true
        } else if regions.indices.contains(focused) &&
                    (event.keyCode == 36 || (event.keyCode == 49 &&
                        (toggleActions.contains(regions[focused].0) || regions[focused].0.hasPrefix("video:") ||
                         regions[focused].0.hasPrefix("audio:")))) {
            let action = regions[focused].0
            if toggleActions.contains(action) { keyboardFilter = Int(action.dropFirst(5)) }
            defer { keyboardFilter = nil }
            activate(action)
        }
        else { super.keyDown(with: event) }
    }
    func reveal(_ fragment: String) {
        if let y = anchors[fragment] { scroll(NSPoint(x: 0, y: max(0,y-16))) }
    }
}
