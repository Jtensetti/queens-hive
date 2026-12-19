import Foundation
#if canImport(CoreGraphics)
import CoreGraphics
#endif

@main struct VideoGeometry {
    static func main() throws {
        let frame = """
        {"kind":"text","data":"Spela video","videoURL":"https://example.test/clip.mp4",
         "mediaWidth":"100%","mediaHeight":"0%","mediaAspect":"16/9",
         "target":-1,"tracks":[],"color":"","size":"16px","href":"","anchor":"",
         "align":"start","family":"","image":"","indent":0,"bold":false,
         "italic":false,"mono":false,"pre":false}
        """
        var run = try JSONDecoder().decode(Run.self, from: Data(frame.utf8))
        func size(_ width: CGFloat, _ zoom: CGFloat = 1, poster: CGSize? = nil) -> CGSize {
            videoSize(run, poster: poster, available: width, scale: zoom)
        }

        // A content-sized parent supplies a width but no percentage height basis.
        for height in ["0%", "0.0%", "50%"] {
            run.mediaHeight = height
            for width: CGFloat in [204, 608, 204] {
                let expected = CGSize(width: width, height: width * 9 / 16)
                precondition(size(width) == expected && size(width, 2) == expected)
            }
        }
        let poster = CGSize(width: 640, height: 480)
        run.mediaAspect = "auto 16/9"
        for width: CGFloat in [204, 320, 608] {
            precondition(size(width) == CGSize(width: width, height: width * 9 / 16))
            precondition(size(width, 2, poster: poster) == CGSize(width: width, height: width * 3 / 4))
        }
        run.mediaAspect = "16/9"
        precondition(size(320, poster: poster) == CGSize(width: 320, height: 180))
        run.mediaAspect = nil
        run.mediaHeight = "0%"
        precondition(size(240, poster: CGSize(width: 640, height: 480)) == CGSize(width: 240, height: 180))
        // CSS permits a unitless zero in any number spelling. None of these
        // may fall through to the natural video size and leave a visible box.
        for height in ["0", "0.0", ".0", "+0", "-0", "0e0", "0px"] {
            run.mediaHeight = height
            precondition(size(204) == .zero)
        }
        run.mediaHeight = "120px"
        for width in ["0", "0.0", ".0", "+0", "-0", "0e0", "0px", "0%"] {
            run.mediaWidth = width
            precondition(size(204) == .zero)
        }
        // Bee keeps DOM order but assigns row-reverse items to their visual columns.
        let primary = Track(owner:1, child:2, row:0, column:1, cols:2,
                            offset:1, weight:2, units:3, beforePixels:0, pixels:0,
                            totalPixels:0, beforePercent:0, percent:0, totalPercent:0,
                            minimumPixels:0,
                            gap:"12px", rowgap:"0")
        let secondary = Track(owner:1, child:3, row:0, column:0, cols:2,
                              offset:0, weight:1, units:3, beforePixels:0, pixels:0,
                              totalPixels:0, beforePercent:0, percent:0, totalPercent:0,
                              minimumPixels:0,
                              gap:"12px", rowgap:"0")
        var flow = Flow(), y: CGFloat = 0
        let first = flow.move(to:[primary], y:&y, left:0, width:300, scale:1)
        let second = flow.move(to:[secondary], y:&y, left:0, width:300, scale:1)
        precondition(first == (108,192) && second == (0,96))
        let content = Track(owner:4, child:5, row:0, column:0, cols:2,
                            offset:0, weight:0, units:1, beforePixels:0, pixels:0,
                            totalPixels:0, beforePercent:0, percent:70, totalPercent:100,
                            minimumPixels:0, gap:"0", rowgap:"0")
        let cover = Track(owner:4, child:6, row:0, column:1, cols:2,
                          offset:0, weight:0, units:1, beforePixels:0, pixels:0,
                          totalPixels:0, beforePercent:70, percent:30, totalPercent:100,
                          minimumPixels:128, gap:"0", rowgap:"0")
        var narrow = Flow(), narrowY: CGFloat = 0
        precondition(narrow.move(to:[content], y:&narrowY, left:0, width:390, scale:1) == (0,273))
        precondition(narrow.move(to:[cover], y:&narrowY, left:0, width:390, scale:1) == (273,128))
        var wide = Flow(), wideY: CGFloat = 0
        precondition(wide.move(to:[content], y:&wideY, left:0, width:1280, scale:1) == (0,896))
        precondition(wide.move(to:[cover], y:&wideY, left:0, width:1280, scale:1) == (896,384))
        print("PASS video geometry and weighted reverse-row tracks")
    }
}
