import AppKit
import CoreText
import ImageIO

private let destinationKey = NSAttributedString.Key("HiveDestination")
private let paper = NSColor(srgbRed: 0.991, green: 0.982, blue: 0.961, alpha: 1)
let ink = NSColor(srgbRed: 0.16, green: 0.13, blue: 0.11, alpha: 1)
let amber = NSColor(srgbRed: 0.57, green: 0.28, blue: 0.10, alpha: 1)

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
    override var acceptsFirstResponder: Bool { true }
    var follow: (String) -> Void = { _ in }
    var clickNode: (Int) -> Void = { _ in }
    var edited: (Int, String) -> Void = { _, _ in }
    private var fields: [Int:NSTextField] = [:]
    private var controls: [String:Control] = [:]
    private var home = false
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
        run.target >= 0 ? "node:" + String(run.target) : run.href
    }

    private func activate(_ action: String) {
        if action.hasPrefix("node:"), let node = Int(action.dropFirst(5)) { clickNode(node) }
        else { follow(action) }
    }
    private var lines: [DrawLine] = []
    private var dividers: [CGRect] = []
    private var anchors: [String: CGFloat] = [:]
    private var regions: [(String, CGRect)] = []
    private var focused = -1
    private var query = ""
    private var matches: [CGRect] = []
    private var matchIndex = -1
    private var source: [Run] = []
    private var scale: CGFloat = 1

    private var bitmaps: [String:CGImage] = [:]
    private var pictureBoxes: [(CGImage, CGRect)] = []
    private var encoded: [String:String] = [:]

    private func thumbnail(_ value: String) -> CGImage? {
        guard let data = Data(base64Encoded:value),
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

    func show(_ runs: [Run], images: [String:String], scale: CGFloat, edits: [Int:String] = [:], controls: [String:Control] = [:], home: Bool = false, tint: NSColor = .systemOrange) {
        self.controls = controls; self.home = home; homeTint = tint
        for field in fields.values { field.removeFromSuperview() }
        fields = [:]; drafts = edits
        if images != encoded {
            encoded = images
            bitmaps = images.compactMapValues(thumbnail)
        }
        source = runs
        self.scale = scale
        focused = -1; query = ""; matches = []; matchIndex = -1
        reflow()
    }

    private func attributes(_ r: Run) -> [NSAttributedString.Key: Any] {
        let px = r.size.hasSuffix("px") ? Double(r.size.dropLast(2)) : nil
        let size = CGFloat(min(96, max(9, px ?? 16))) * scale
        let weight: NSFont.Weight = r.bold ? .bold : .regular
        var font = r.mono ? NSFont.monospacedSystemFont(ofSize: size, weight: weight)
                          : NSFont.systemFont(ofSize: size, weight: weight)
        if !r.mono && r.family == "serif", let descriptor = font.fontDescriptor.withDesign(.serif) {
            font = NSFont(descriptor: descriptor, size: size) ?? font
        }
        if r.italic { font = NSFontManager.shared.convert(font, toHaveTrait: .italicFontMask) }
        let action = destination(r)
        let color = cssColor(r.color) ?? (action.isEmpty ? ink : amber)
        var a: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: color]
        if !action.isEmpty {
            if !home { a[.underlineStyle] = NSUnderlineStyle.single.rawValue }
            a[destinationKey] = action
        }
        return a
    }

    func reflow() {
        guard let clip = enclosingScrollView?.contentView else { return }
        let width = max(1, clip.bounds.width)
        let outer = home ? min(max(30, width * 0.10), 140) : min(20, width * 0.035)
        let contentWidth = home && width >= 820 ? width * 0.47 : max(1, width - 2 * outer)
        var margin = outer, measure = contentWidth
        var flow = Flow()
        var path: [Track] = []
        var y: CGFloat = home ? homeTop + 88 : 22
        var paragraph = NSMutableAttributedString(string: "")
        var pendingSpace = false
        var indent: CGFloat = 0
        var align = "start"
        var plain = ""
        lines = []; dividers = []; regions = []; anchors = [:]; pictureBoxes = []

        func flush() {
            pendingSpace = false
            guard paragraph.length > 0 else { return }
            let text = NSAttributedString(attributedString: paragraph)
            let typesetter = CTTypesetterCreateWithAttributedString(text)
            let primary = home && (text.attribute(destinationKey, at:0, effectiveRange:nil) as? String) == "hive:open"
            let padding: CGFloat = primary ? 16 : 0
            let available = max(1, measure - indent - 2 * padding)
            var cursor = 0
            while cursor < text.length {
                var count = CTTypesetterSuggestLineBreak(typesetter, cursor, Double(available))
                if count == 0 { count = (text.string as NSString).rangeOfComposedCharacterSequence(at: cursor).length }
                let line = CTTypesetterCreateLine(typesetter, CFRange(location: cursor, length: count))
                var ascent: CGFloat = 0, descent: CGFloat = 0, leading: CGFloat = 0
                let length = CTLineGetTypographicBounds(line, &ascent, &descent, &leading)
                let height = ceil((ascent + descent + max(leading, 2)) * 1.18)
                let slack = max(0, available - CGFloat(length))
                let x = margin + indent + padding + (align == "center" ? slack / 2 : (["end", "right"].contains(align) ? slack : 0))
                let box = CGRect(x: x, y: y, width: CGFloat(length), height: height)
                lines.append(DrawLine(line: line, origin: CGPoint(x: x, y: y + ascent),
                                      bounds: box, source: text))
                if primary {
                    regions.append(("hive:open", box.insetBy(dx:-padding,dy:-max(7,(44-height)/2))))
                } else {
                    text.enumerateAttribute(destinationKey, in: NSRange(location: cursor, length: count)) { v, range, _ in
                        guard let url = v as? String else { return }
                        let a = CTLineGetOffsetForStringIndex(line, range.location, nil)
                        let b = CTLineGetOffsetForStringIndex(line, NSMaxRange(range), nil)
                        regions.append((url, CGRect(x: x + min(a,b), y: y, width: abs(b-a), height: height)))
                    }
                }
                y += height; cursor += count
            }
            plain += text.string + "\n"
            paragraph = NSMutableAttributedString(string: "")
            y += 7 * scale + (primary ? 14 : 0)
        }

        for r in source {
            if path != r.tracks {
                flush()
                (margin, measure) = flow.move(to: r.tracks, y: &y, left: outer, width: contentWidth, scale: scale)
                path = r.tracks
            }
            if !r.anchor.isEmpty && anchors[r.anchor] == nil { anchors[r.anchor] = y }
            switch r.kind {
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
                let height = max(24, field.fittingSize.height)
                field.frame = CGRect(x: margin, y: y, width: min(measure, 230 * scale), height: height)
                y += height + 7 * scale
            case "image":
                if let picture = bitmaps[r.image] {
                    flush()
                    let w = min(measure, CGFloat(picture.width) * scale)
                    let h = w * CGFloat(picture.height) / CGFloat(picture.width)
                    let box = CGRect(x:margin, y:y, width:w, height:h)
                    pictureBoxes.append((picture,box))
                    let action = destination(r)
                    if !action.isEmpty { regions.append((action,box)) }
                    plain += r.data + "\n"; y += h + 7 * scale
                } else if !r.data.isEmpty {
                    paragraph.append(NSAttributedString(string:r.data, attributes:attributes(r)))
                }
            case "rule":
                flush(); y += 10
                dividers.append(CGRect(x: margin, y: y, width: measure, height: 1))
                y += 22
            case "block", "item":
                flush()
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
                        paragraph.append(NSAttributedString(string: part, attributes: a))
                    }
                } else {
                    let spaces = CharacterSet(charactersIn: " \t\r\n\u{000c}")
                    let words = r.data.components(separatedBy: spaces).filter { !$0.isEmpty }
                    if words.isEmpty { if !r.data.isEmpty { pendingSpace = true }; continue }
                    let leading = r.data.unicodeScalars.first.map(spaces.contains) ?? false
                    let prefix = paragraph.length > 0 && (leading || pendingSpace) ? " " : ""
                    paragraph.append(NSAttributedString(string: prefix + words.joined(separator: " "), attributes: a))
                    pendingSpace = r.data.unicodeScalars.last.map(spaces.contains) ?? false
                }
            default: break
            }
        }
        flush()
        _ = flow.move(to: [], y: &y, left: outer, width: contentWidth, scale: scale)
        setFrameSize(NSSize(width: width, height: max(clip.bounds.height, y + 44)))
        setAccessibilityElement(true); setAccessibilityRole(.staticText); setAccessibilityValue(plain)
        let actions: [NSAccessibilityCustomAction] = home ? source.compactMap { run in
            guard run.href.hasPrefix("hive:"), !run.data.isEmpty else { return nil }
            return NSAccessibilityCustomAction(name:run.data) { [weak self] in
                guard let self, self.home, self.source.contains(where: { $0.href == run.href }) else { return false }
                self.follow(run.href)
                return true
            }
        } : []
        setAccessibilityCustomActions(actions)
        if !query.isEmpty { indexMatches() }
        window?.invalidateCursorRects(for: self)
        needsDisplay = true
    }

    private var homeTop: CGFloat {
        min(150, max(64, ((enclosingScrollView?.contentSize.height ?? 600) - 480) / 2))
    }

    private func drawHome() {
        let w = bounds.width
        let x = min(max(30, w * 0.10), 140)
        let linen = NSColor(srgbRed:0.961, green:0.949, blue:0.922, alpha:1)
        linen.setFill()
        bounds.fill()
        hiveMark?.draw(in: CGRect(x:x-4,y:homeTop,width:62,height:62), from:.zero,
                       operation:.sourceOver, fraction:1, respectFlipped:true, hints:nil)
        homeTint.setFill()
        for (action, rect) in regions where action == "hive:open" {
            NSBezierPath(roundedRect:rect, xRadius:10, yRadius:10).fill()
        }
        guard w >= 820 else { return }
        // Sixfold contour lines, drawn directly at the display's resolution.
        let radius = min(w * 0.17, 295)
        let center = CGPoint(x:w * 0.782, y:homeTop + 207)
        let tone = homeTint.blended(withFraction:0.55, of:ink) ?? ink
        for i in 0..<42 {
            let t = CGFloat(i) / 41
            let path = NSBezierPath()
            for j in 0..<6 {
                let a = CGFloat(j) * .pi / 3 + t * 1.15
                let r = radius * (0.18 + t * 0.82)
                let point = CGPoint(x:center.x + cos(a)*r, y:center.y + sin(a)*r)
                if j == 0 { path.move(to:point) } else { path.line(to:point) }
            }
            path.close()
            if i == 0 { homeTint.setFill(); path.fill() }
            tone.withAlphaComponent(0.94 - t * 0.58).setStroke()
            path.lineWidth = 1.1
            path.stroke()
        }
    }

    override func draw(_ dirty: NSRect) {
        if home { drawHome() } else { paper.setFill(); dirty.fill() }
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        NSColor(white: 0.83, alpha: 1).setFill()
        for rect in dividers where dirty.intersects(rect) { rect.fill() }
        for (picture, rect) in pictureBoxes where dirty.intersects(rect) {
            ctx.saveGState(); ctx.translateBy(x:rect.minX, y:rect.maxY); ctx.scaleBy(x:1, y:-1)
            ctx.draw(picture,in:CGRect(origin:.zero,size:rect.size)); ctx.restoreGState()
        }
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
        if regions.indices.contains(focused) {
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
    }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        let p = convert(event.locationInWindow, from: nil)
        if let link = regions.first(where: { $0.1.contains(p) }) { activate(link.0) }
    }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 48 && !regions.isEmpty {
            focused = (focused + (event.modifierFlags.contains(.shift) ? regions.count - 1 : 1) + regions.count) % regions.count
            scrollToVisible(regions[focused].1); needsDisplay = true
        } else if event.keyCode == 36 && regions.indices.contains(focused) { activate(regions[focused].0) }
        else { super.keyDown(with: event) }
    }
    func reveal(_ fragment: String) {
        if let y = anchors[fragment] { scroll(NSPoint(x: 0, y: max(0,y-16))) }
    }
}
