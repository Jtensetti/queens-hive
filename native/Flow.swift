import Foundation
#if canImport(CoreGraphics)
import CoreGraphics
#endif

// Bee resolves the cascade. The final track width and zoom are known only at reflow.
func mediaWidth(_ value: String?, intrinsic: CGFloat, available: CGFloat, scale: CGFloat) -> CGFloat {
    min(available, mediaLength(value, basis: available, scale: scale) ?? intrinsic * scale)
}

func imageSize(_ run: Run, bitmap: CGSize, available: CGFloat, scale: CGFloat) -> CGSize {
    guard available > 0, scale > 0, bitmap.width > 0, bitmap.height > 0 else { return .zero }
    let width = mediaWidth(run.mediaWidth,intrinsic:bitmap.width,available:available,scale:scale)
    let height = width * bitmap.height / bitmap.width
    guard width.isFinite, height.isFinite, width > 0, height > 0 else { return .zero }
    let fit = min(1, 16384 * scale / height)
    return CGSize(width:width * fit,height:height * fit)
}

private func mediaLength(_ value: String?, basis: CGFloat?, scale: CGFloat) -> CGFloat? {
    guard let value else { return nil }
    let percent = value.hasSuffix("%")
    let pixels = value.hasSuffix("px")
    if !percent && !pixels {
        guard let n = Double(value), n.isFinite, n == 0 else { return nil }
        return 0
    }
    guard let n = Double(value.dropLast(percent ? 1 : 2)), n.isFinite, n >= 0, n <= 16384 else { return nil }
    // Even 0% needs a definite basis. An unresolved height behaves as auto.
    if percent { return basis.map { CGFloat(n) * ($0 / 100) } }
    return CGFloat(n) * scale
}

private func videoAspect(_ value: String?) -> CGFloat? {
    guard let value, value.utf8.count <= 32 else { return nil }
    let parts = value.split(separator: "/", omittingEmptySubsequences: false)
    guard (1...2).contains(parts.count), let w = Double(parts[0]), w > 0, w <= 16384,
          let h = Double(parts.count == 2 ? parts[1] : "1"), h > 0, h <= 16384,
          (w / h).isFinite else { return nil }
    return CGFloat(w / h)
}

func videoSize(_ run: Run, poster: CGSize?, available: CGFloat, scale: CGFloat) -> CGSize {
    guard available > 0, scale > 0 else { return .zero }
    let width = mediaLength(run.mediaWidth, basis: available, scale: scale)
    let height = mediaLength(run.mediaHeight, basis: nil, scale: scale)
    if width == 0 || height == 0 { return .zero }
    let natural = poster.flatMap { $0.width > 0 && $0.height > 0 ? $0 : nil }
    let naturalRatio = natural.map { $0.width / $0.height }
    let ratio: CGFloat?
    if let value = run.mediaAspect, value.hasPrefix("auto ") {
        ratio = naturalRatio ?? videoAspect(String(value.dropFirst(5)))
    } else {
        ratio = videoAspect(run.mediaAspect) ?? naturalRatio
    }
    let w = width ?? height.flatMap { h in ratio.map { h * $0 } } ?? (natural?.width ?? 300) * scale
    let h = height ?? ratio.map { w / $0 } ?? 150 * scale
    guard w.isFinite, h.isFinite, w > 0, h > 0 else { return .zero }
    let fit = min(1, available / w, 16384 * scale / h)
    return CGSize(width: w * fit, height: h * fit)
}

// Bee assigns each item to tracks. Core Text supplies its measured height at the current width.
struct Flow {
    private struct Frame {
        var track: Track
        var top, bottom: CGFloat
    }
    private var stack: [Frame] = []

    private func gap(_ value: String, scale: CGFloat) -> CGFloat {
        guard value.hasSuffix("px"), let n = Double(value.dropLast(2)), n.isFinite else { return 0 }
        return CGFloat(max(0, min(2048, n))) * scale
    }

    mutating func move(to path: [Track], y: inout CGFloat, left: CGFloat, width: CGFloat,
                       scale: CGFloat, positionedDepth: Int = 0) -> (CGFloat, CGFloat) {
        var same = 0
        while same < min(path.count, stack.count) && path[same] == stack[same].track { same += 1 }
        let sibling = same < path.count && same < stack.count && path[same].owner == stack[same].track.owner
        while stack.count > same + (sibling ? 1 : 0) {
            let frame = stack.removeLast()
            y = max(y, frame.bottom)
        }
        if sibling {
            let new = path[same]
            stack[same].bottom = max(stack[same].bottom, y)
            if new.row != stack[same].track.row {
                let top = stack[same].bottom + gap(new.rowgap, scale: scale)
                stack[same].top = top
                stack[same].bottom = top
            }
            stack[same].track = new
            y = stack[same].top
            same += 1
        }
        for track in path.dropFirst(same) { stack.append(Frame(track: track, top: y, bottom: y)) }
        var x = left, w = width
        // The caller can supply the inner rectangle of an already positioned
        // block link. Track heights still include the complete ancestor path.
        for t in path.dropFirst(positionedDepth) {
            let gaps = CGFloat(max(0, t.cols - 1))
            let g = gap(t.gap, scale: scale)
            let percent = w / 100
            let unit = max(0, w - percent * CGFloat(t.totalPercent) - gaps * g - CGFloat(t.totalPixels) * scale) / CGFloat(max(1, t.units))
            x += percent * CGFloat(t.beforePercent) + CGFloat(t.beforePixels) * scale + unit * CGFloat(t.offset) + g * CGFloat(t.column)
            let declared = percent * CGFloat(t.percent) + CGFloat(t.pixels) * scale + unit * CGFloat(t.weight)
            w = max(declared, CGFloat(t.minimumPixels ?? 0) * scale)
        }
        return (x, w)
    }
}

// CSS padding shorthand at the current page scale. Keep a positive line
// width on narrow displays even when author padding exceeds the whole cell.
struct LinkInsets {
    var top: CGFloat = 0
    var right: CGFloat = 0
    var bottom: CGFloat = 0
    var left: CGFloat = 0

    init(_ raw: Substring, scale: CGFloat, width: CGFloat) {
        guard raw.utf8.count <= 80 else { return }
        let tokens = raw.lowercased().split(whereSeparator: { $0.isWhitespace })
        guard (1...4).contains(tokens.count) else { return }
        var values: [CGFloat] = []
        for token in tokens {
            let rem = token.hasSuffix("rem")
            guard rem || token.hasSuffix("px") || token == "0" else { return }
            let number = token.dropLast(rem ? 3 : (token == "0" ? 0 : 2))
            guard let n = Double(number), n.isFinite, n >= 0, n <= (rem ? 128 : 2048) else { return }
            values.append(CGFloat(n) * scale * (rem ? 16 : 1))
        }
        top = values[0]
        right = values.count > 1 ? values[1] : top
        bottom = values.count > 2 ? values[2] : top
        left = values.count > 3 ? values[3] : right
        if left + right > max(0,width-1) {
            let factor = max(0,width-1) / (left + right)
            left *= factor
            right *= factor
        }
    }
}
