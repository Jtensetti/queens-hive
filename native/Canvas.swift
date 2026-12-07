import AppKit
import CoreText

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

final class Canvas: NSView {
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }
    var follow: (String) -> Void = { _ in }
    private var lines: [DrawLine] = []
    private var dividers: [CGRect] = []
    private var anchors: [String: CGFloat] = [:]
    private var regions: [(String, CGRect)] = []
    private var focused = -1
    private var source: [Run] = []
    private var scale: CGFloat = 1

    func show(_ runs: [Run], scale: CGFloat) {
        source = runs
        self.scale = scale
        focused = -1
        reflow()
    }

    private func attributes(_ r: Run) -> [NSAttributedString.Key: Any] {
        let px = r.size.hasSuffix("px") ? Double(r.size.dropLast(2)) : nil
        let size = CGFloat(min(96, max(9, px ?? 16))) * scale
        let weight: NSFont.Weight = r.bold ? .bold : .regular
        var font = r.mono ? NSFont.monospacedSystemFont(ofSize: size, weight: weight)
                          : NSFont.systemFont(ofSize: size, weight: weight)
        if r.italic { font = NSFontManager.shared.convert(font, toHaveTrait: .italicFontMask) }
        let color = cssColor(r.color) ?? (r.href.isEmpty ? ink : amber)
        var a: [NSAttributedString.Key: Any] = [.font: font, .foregroundColor: color]
        if !r.href.isEmpty {
            a[.underlineStyle] = NSUnderlineStyle.single.rawValue
            a[destinationKey] = r.href
        }
        return a
    }

    func reflow() {
        guard let clip = enclosingScrollView?.contentView else { return }
        let width = max(1, clip.bounds.width)
        let margin = min(max(20, width * 0.084), 100)
        let measure = max(1, min(860, width - 2 * margin))
        var y: CGFloat = 44
        var paragraph = NSMutableAttributedString(string: "")
        var pendingSpace = false
        var plain = ""
        lines = []; dividers = []; regions = []; anchors = [:]

        func flush() {
            pendingSpace = false
            guard paragraph.length > 0 else { return }
            let text = NSAttributedString(attributedString: paragraph)
            let typesetter = CTTypesetterCreateWithAttributedString(text)
            var cursor = 0
            while cursor < text.length {
                var count = CTTypesetterSuggestLineBreak(typesetter, cursor, Double(measure))
                if count == 0 { count = (text.string as NSString).rangeOfComposedCharacterSequence(at: cursor).length }
                let line = CTTypesetterCreateLine(typesetter, CFRange(location: cursor, length: count))
                var ascent: CGFloat = 0, descent: CGFloat = 0, leading: CGFloat = 0
                let length = CTLineGetTypographicBounds(line, &ascent, &descent, &leading)
                let height = ceil((ascent + descent + max(leading, 2)) * 1.18)
                let box = CGRect(x: margin, y: y, width: CGFloat(length), height: height)
                lines.append(DrawLine(line: line, origin: CGPoint(x: margin, y: y + ascent),
                                      bounds: box, source: text))
                text.enumerateAttribute(destinationKey, in: NSRange(location: cursor, length: count)) { v, range, _ in
                    guard let url = v as? String else { return }
                    let a = CTLineGetOffsetForStringIndex(line, range.location, nil)
                    let b = CTLineGetOffsetForStringIndex(line, NSMaxRange(range), nil)
                    regions.append((url, CGRect(x: margin + min(a,b), y: y, width: abs(b-a), height: height)))
                }
                y += height; cursor += count
            }
            plain += text.string + "\n"
            paragraph = NSMutableAttributedString(string: "")
            y += 7 * scale
        }

        for r in source {
            if !r.anchor.isEmpty && anchors[r.anchor] == nil { anchors[r.anchor] = y }
            switch r.kind {
            case "rule":
                flush(); y += 10
                dividers.append(CGRect(x: margin, y: y, width: measure, height: 1))
                y += 22
            case "block", "item":
                flush()
                if r.kind == "item" { paragraph.append(NSAttributedString(string: "•  ", attributes: attributes(r))) }
            case "line":
                if paragraph.length == 0 { y += 18 * scale } else { flush() }
            case "space": pendingSpace = true
            case "text":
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
        setFrameSize(NSSize(width: width, height: max(clip.bounds.height, y + 44)))
        setAccessibilityElement(true); setAccessibilityRole(.staticText); setAccessibilityValue(plain)
        window?.invalidateCursorRects(for: self)
        needsDisplay = true
    }

    override func draw(_ dirty: NSRect) {
        paper.setFill(); dirty.fill()
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        NSColor(white: 0.83, alpha: 1).setFill()
        for rect in dividers where dirty.intersects(rect) { rect.fill() }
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

    override func resetCursorRects() {
        for (_, rect) in regions where rect.intersects(visibleRect) { addCursorRect(rect, cursor: .pointingHand) }
    }
    override func mouseDown(with event: NSEvent) {
        window?.makeFirstResponder(self)
        let p = convert(event.locationInWindow, from: nil)
        if let link = regions.first(where: { $0.1.contains(p) }) { follow(link.0) }
    }
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 48 && !regions.isEmpty {
            focused = (focused + (event.modifierFlags.contains(.shift) ? regions.count - 1 : 1) + regions.count) % regions.count
            scrollToVisible(regions[focused].1); needsDisplay = true
        } else if event.keyCode == 36 && regions.indices.contains(focused) { follow(regions[focused].0) }
        else { super.keyDown(with: event) }
    }
    func reveal(_ fragment: String) {
        if let y = anchors[fragment] { scroll(NSPoint(x: 0, y: max(0,y-16))) }
    }
}
