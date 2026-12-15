import AppKit
@main struct Preview {
 static func main() throws {
    let dir = URL(fileURLWithPath:".build/visual")
    let pipe = CommandLine.arguments[2] == "-"
    let input: Data
    if pipe {
        input = FileHandle.standardInput.readDataToEndOfFile()
    } else {
        input = try Data(contentsOf:dir.appendingPathComponent(CommandLine.arguments[2]+".json"))
    }
    let page = try JSONDecoder().decode(Page.self,from:input)
    let w = Int(CommandLine.arguments[1])!
    let scroll = NSScrollView(frame:NSRect(x:0,y:0,width:CGFloat(w),height:800))
    let canvas = Canvas()
    scroll.documentView = canvas
    canvas.show(page.runs,images:page.images,frames:page.frames ?? [:],scale:1,
                controls:page.controls,submitTargets:page.submitTargets ?? [:])
    let image = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:w,pixelsHigh:800,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    let ctx = NSGraphicsContext(bitmapImageRep:image)!
    NSGraphicsContext.current = ctx
    ctx.cgContext.translateBy(x:0,y:800)
    ctx.cgContext.scaleBy(x:1,y:-1)
    canvas.draw(canvas.bounds)
    for field in canvas.subviews where field.frame.minY < 800 {
        ctx.cgContext.saveGState()
        ctx.cgContext.translateBy(x:field.frame.minX,y:field.frame.maxY)
        ctx.cgContext.scaleBy(x:1,y:-1)
        field.draw(field.bounds)
        ctx.cgContext.restoreGState()
    }
    let png = image.representation(using:.png,properties:[:])!
    if pipe {
        FileHandle.standardOutput.write(png)
    } else {
        try png.write(to:dir.appendingPathComponent(CommandLine.arguments[2]+".png"))
    }
 }
}
