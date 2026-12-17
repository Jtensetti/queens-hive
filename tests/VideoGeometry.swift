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
        print("PASS video percentage heights, resize, zoom, poster and explicit zero sizes")
    }
}
