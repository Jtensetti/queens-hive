import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

// Draw at each icon size so the Finder and Dock use smooth native edges.
let output = URL(fileURLWithPath: CommandLine.arguments[1])
func chunk(_ type: String, _ payload: Data) -> Data {
    var length = UInt32(payload.count + 8).bigEndian
    return Data(type.utf8) + Data(bytes: &length, count: 4) + payload
}
var icons = Data()
let rgb = CGColorSpaceCreateDeviceRGB()
func color(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat) -> CGColor {
    CGColor(srgbRed:r, green:g, blue:b, alpha:1)
}
for (pixels, type) in [(16,"icp4"), (32,"icp5"), (64,"icp6"), (128,"ic07"), (256,"ic08"), (512,"ic09"), (1024,"ic10")] {
    let ctx = CGContext(data:nil, width:pixels, height:pixels, bitsPerComponent:8, bytesPerRow:pixels*4,
                        space:rgb, bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.scaleBy(x:CGFloat(pixels)/1024, y:CGFloat(pixels)/1024)
    let back = CGPath(roundedRect:CGRect(x:54,y:54,width:916,height:916),
                      cornerWidth:206,cornerHeight:206,transform:nil)
    ctx.addPath(back); ctx.clip()
    let bg = CGGradient(colorsSpace:rgb, colors:[color(0.27,0.18,0.14),color(0.10,0.08,0.07)] as CFArray,
                        locations:[0,1])!
    ctx.drawLinearGradient(bg, start:CGPoint(x:120,y:980), end:CGPoint(x:820,y:0), options:[])
    let points = [(512,826),(785,669),(785,354),(512,196),(239,354),(239,669)]
    ctx.setLineJoin(.round); ctx.setLineWidth(44); ctx.setStrokeColor(color(0.99,0.75,0.35))
    ctx.move(to:CGPoint(x:points[0].0,y:points[0].1))
    for (x,y) in points.dropFirst() { ctx.addLine(to:CGPoint(x:x,y:y)) }
    ctx.closePath(); ctx.strokePath()
    let crown = [(345,590),(446,526),(512,644),(578,526),(679,590),(627,421),(397,421)]
    ctx.setFillColor(color(1,0.79,0.41))
    ctx.move(to:CGPoint(x:crown[0].0,y:crown[0].1))
    for (x,y) in crown.dropFirst() { ctx.addLine(to:CGPoint(x:x,y:y)) }
    ctx.closePath(); ctx.fillPath()
    ctx.fill(CGRect(x:405,y:368,width:214,height:25))
    let png = NSMutableData()
    let dest = CGImageDestinationCreateWithData(png, UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, nil)
    precondition(CGImageDestinationFinalize(dest))
    if pixels == 128 {
        let mark = output.deletingLastPathComponent().appendingPathComponent("HiveMark.png")
        try (png as Data).write(to: mark)
    }
    icons.append(chunk(type, png as Data))
}
try chunk("icns", icons).write(to: output)
