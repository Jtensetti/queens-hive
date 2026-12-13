import Foundation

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
                       scale: CGFloat) -> (CGFloat, CGFloat) {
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
        for t in path {
            let gaps = CGFloat(max(0, t.cols - 1))
            let g = gap(t.gap, scale: scale)
            let percent = w / 100
            let unit = max(0, w - percent * CGFloat(t.totalPercent) - gaps * g - CGFloat(t.totalPixels) * scale) / CGFloat(max(1, t.units))
            x += percent * CGFloat(t.beforePercent) + CGFloat(t.beforePixels) * scale + unit * CGFloat(t.offset) + g * CGFloat(t.column)
            w = percent * CGFloat(t.percent) + CGFloat(t.pixels) * scale + unit * CGFloat(t.weight)
        }
        return (x, w)
    }
}
