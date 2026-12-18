import AppKit
import AVFoundation

// Offline synthetic H.264 fixture. Regenerate with ffmpeg -f lavfi -i color=black:s=64x64:r=1
// -t 25 -c:v libx264 -g 1 -bsf:v filter_units=remove_types=6 -map_metadata -1 sample.mp4
private let movie = Data(base64Encoded: """
AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAAIZnJlZQAAA6RtZGF0AAAAIGWIhAS//vet34FNwys1a7pXOLSV
reQDky2wRNRWni73AAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIQF//731LfMsu4HIrYLqPei
nIyB7gwZUaJ8gb17Rs0AAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIhAX//vfUt8yy7gcitguo
96KcjIHuDBlRonyBvXtGzQAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0AAAAhZYiEBf/+99S3zLLuByK2
C6j3opyMge4MGVGifIG9e0bNAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIQF//731LfMsu4H
IrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIhAX//vfUt8yy
7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiEBf/+99S3
zLLuByK2C6j3opyMge4MGVGifIG9e0bMAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzQAAACFliIQF//73
1LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0AAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAAIWWIhAX/
/vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiE
Bf/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAAIWWIggF//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFl
iIQF//731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17RswAAAAhZYiCAX/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAAA
IWWIhAX//vfUt8yy7gcitguo96KcjIHuDBlRonyBvXtGzAAAACFliIIBf/731LfMsu4HIrYLqPeinIyB7gwZUaJ8gb17Rs0A
AAAhZYiEBf/+99S3zLLuByK2C6j3opyMge4MGVGifIG9e0bNAAADdG1vb3YAAABsbXZoZAAAAAAAAAAAAAAAAAAAA+gAAGGo
AAEAAAEAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAAAAAAIAAAKfdHJhawAAAFx0a2hkAAAAAwAAAAAAAAAAAAAAAQAAAAAAAGGoAAAAAAAAAAAAAAAAAAAAAAABAAAAAAAA
AAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAQAAAAABAAAAAQAAAAAAAJGVkdHMAAAAcZWxzdAAAAAAAAAABAABhqAAAAAAAAQAA
AAACF21kaWEAAAAgbWRoZAAAAAAAAAAAAAAAAAAAQAAABkAAVcQAAAAAAC1oZGxyAAAAAAAAAAB2aWRlAAAAAAAAAAAAAAAA
VmlkZW9IYW5kbGVyAAAAAcJtaW5mAAAAFHZtaGQAAAABAAAAAAAAAAAAAAAkZGluZgAAABxkcmVmAAAAAAAAAAEAAAAMdXJs
IAAAAAEAAAGCc3RibAAAALpzdHNkAAAAAAAAAAEAAACqYXZjMQAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAABAAEAASAAAAEgA
AAAAAAAAARVMYXZjNjEuMTkuMTAwIGxpYngyNjQAAAAAAAAAAAAAABj//wAAADBhdmNDAWQQCv/hABRnZBAKrLiE2AiAAAAD
AIAAAAMBAgEABWjuDyyL/fj4AAAAABBwYXNwAAAAAQAAAAEAAAAUYnRydAAAAAAAAAEnAAABJwAAABhzdHRzAAAAAAAAAAEA
AAAZAABAAAAAABxzdHNjAAAAAAAAAAEAAAABAAAAGQAAAAEAAAB4c3RzegAAAAAAAAAAAAAAGQAAACQAAAAlAAAAJQAAACUA
AAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUAAAAlAAAAJQAAACUA
AAAlAAAAJQAAACUAAAAUc3RjbwAAAAAAAAABAAAAMAAAAGF1ZHRhAAAAWW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAG1kaXJh
cHBsAAAAAAAAAAAAAAAALGlsc3QAAAAkqXRvbwAAABxkYXRhAAAAAQAAAABMYXZmNjEuNy4xMDA=

""", options: .ignoreUnknownCharacters)!

#if QH_SMOKE
let transportFixture = movie

// Generate locally so the moving-frame test needs neither a network nor a bundled film.
func movingFixture() async throws -> Data {
    let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".mp4")
    defer { try? FileManager.default.removeItem(at:url) }
    let writer = try AVAssetWriter(outputURL:url,fileType:.mp4)
    writer.shouldOptimizeForNetworkUse = true
    let input = AVAssetWriterInput(mediaType:.video,outputSettings:[
        AVVideoCodecKey:AVVideoCodecType.h264, AVVideoWidthKey:320, AVVideoHeightKey:192,
        AVVideoCompressionPropertiesKey:[AVVideoAverageBitRateKey:640000, AVVideoMaxKeyFrameIntervalKey:6]
    ])
    let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput:input,sourcePixelBufferAttributes:[
        kCVPixelBufferPixelFormatTypeKey as String:kCVPixelFormatType_32BGRA,
        kCVPixelBufferWidthKey as String:320, kCVPixelBufferHeightKey as String:192
    ])
    writer.add(input)
    guard writer.startWriting() else { fatalError("Cannot write the motion fixture") }
    writer.startSession(atSourceTime:.zero)
    guard let pool = adaptor.pixelBufferPool else { fatalError("Missing video buffer pool") }
    let deadline = Date().addingTimeInterval(10)
    for frame in 0..<96 {
        while !input.isReadyForMoreMediaData {
            precondition(writer.status == .writing && Date() < deadline)
            try await Task.sleep(nanoseconds:5_000_000)
        }
        var buffer: CVPixelBuffer?
        let status = CVPixelBufferPoolCreatePixelBuffer(nil,pool,&buffer)
        guard status == kCVReturnSuccess, let buffer else { fatalError("Missing video buffer") }
        CVPixelBufferLockBaseAddress(buffer,[])
        let pixels = CVPixelBufferGetBaseAddress(buffer)!.assumingMemoryBound(to:UInt32.self)
        let stride = CVPixelBufferGetBytesPerRow(buffer)/4
        for y in 0..<192 {
            for x in 0..<320 {
                let phase = (x + frame*7 + y*y/128) % 128
                let tint = UInt32((x*13 + y*31 + frame) % 32) * 0x010101
                pixels[y*stride+x] = (phase < 64 ? 0xff163348 : 0xffde9c23) + tint
            }
        }
        CVPixelBufferUnlockBaseAddress(buffer,[])
        let appended = adaptor.append(buffer,withPresentationTime:CMTime(value:Int64(frame),timescale:12))
        precondition(appended)
    }
    input.markAsFinished()
    await writer.finishWriting()
    precondition(writer.status == .completed)
    return try Data(contentsOf:url)
}
#else
// One-second H.264/AAC fixture. Regenerate with:
// ffmpeg -f lavfi -i color=black:s=32x32:r=1:d=1 -f lavfi -i sine=frequency=440:sample_rate=44100:duration=1
// -c:v libx264 -g 1 -pix_fmt yuv420p -c:a aac -b:a 24k -movflags +faststart -map_metadata -1 -shortest av.mp4
private let movieWithAudio = Data(base64Encoded: """
AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAYObW9vdgAAAGxtdmhkAAAAAAAAAAAAAAAAAAAD6AAAA+gAAQAA
AQAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
AAAAAwAAAjx0cmFrAAAAXHRraGQAAAADAAAAAAAAAAAAAAABAAAAAAAAA+gAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAA
AAAAAAABAAAAAAAAAAAAAAAAAABAAAAAACAAAAAgAAAAAAAkZWR0cwAAABxlbHN0AAAAAAAAAAEAAAPoAAAAAAABAAAAAAG0
bWRpYQAAACBtZGhkAAAAAAAAAAAAAAAAAABAAAAAQABVxAAAAAAALWhkbHIAAAAAAAAAAHZpZGUAAAAAAAAAAAAAAABWaWRl
b0hhbmRsZXIAAAABX21pbmYAAAAUdm1oZAAAAAEAAAAAAAAAAAAAACRkaW5mAAAAHGRyZWYAAAAAAAAAAQAAAAx1cmwgAAAA
AQAAAR9zdGJsAAAAu3N0c2QAAAAAAAAAAQAAAKthdmMxAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAACAAIABIAAAASAAAAAAA
AAABFUxhdmM2MS4xOS4xMDEgbGlieDI2NAAAAAAAAAAAAAAAGP//AAAAMWF2Y0MBZBAK/+EAFGdkEAqsuS2AiAAAAwAIAAAD
ABAgAQAGaO4PEyEw/fj4AAAAABBwYXNwAAAAAQAAAAEAAAAUYnRydAAAAAAAABPwAAAAAAAAABhzdHRzAAAAAAAAAAEAAAAB
AABAAAAAABxzdHNjAAAAAAAAAAEAAAABAAAAAQAAAAEAAAAUc3RzegAAAAAAAAJ+AAAAAQAAABRzdGNvAAAAAAAAAAEAAAa6
AAAC/XRyYWsAAABcdGtoZAAAAAMAAAAAAAAAAAAAAAIAAAAAAAAD6AAAAAAAAAAAAAAAAQEAAAAAAQAAAAAAAAAAAAAAAAAA
AAEAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAACRlZHRzAAAAHGVsc3QAAAAAAAAAAQAAA+gAAAQAAAEAAAAAAnVtZGlh
AAAAIG1kaGQAAAAAAAAAAAAAAAAAAKxEAACwRFXEAAAAAAAtaGRscgAAAAAAAAAAc291bgAAAAAAAAAAAAAAAFNvdW5kSGFu
ZGxlcgAAAAIgbWluZgAAABBzbWhkAAAAAAAAAAAAAAAkZGluZgAAABxkcmVmAAAAAAAAAAEAAAAMdXJsIAAAAAEAAAHkc3Ri
bAAAAH5zdHNkAAAAAAAAAAEAAABubXA0YQAAAAAAAAABAAAAAAAAAAAAAQAQAAAAAKxEAAAAAAA2ZXNkcwAAAAADgICAJQAC
AASAgIAXQBUAAAAAAF3AAABalQWAgIAFEghW5QAGgICAAQIAAAAUYnRydAAAAAAAAF3AAABalQAAACBzdHRzAAAAAAAAAAIA
AAAsAAAEAAAAAAEAAABEAAAAKHN0c2MAAAAAAAAAAgAAAAEAAAABAAAAAQAAAAIAAAAsAAAAAQAAAMhzdHN6AAAAAAAAAAAA
AAAtAAAAfAAAAHkAAAA4AAAAOwAAADoAAAA6AAAAOAAAAEYAAAA7AAAAOAAAADUAAAA4AAAANQAAADkAAAA7AAAAOwAAADwA
AAA9AAAAOQAAADwAAAA7AAAAQAAAADwAAABBAAAAQwAAAEQAAABEAAAAQAAAAEUAAABGAAAASgAAAEMAAABJAAAARwAAAEcA
AABGAAAAQwAAAEYAAABHAAAARQAAAEQAAABGAAAAVAAAAFoAAAAFAAAAGHN0Y28AAAAAAAAAAgAABj4AAAk4AAAAGnNncGQB
AAAAcm9sbAAAAAIAAAAB//8AAAAcc2JncAAAAAByb2xsAAAAAQAAAC0AAAABAAAAYXVkdGEAAABZbWV0YQAAAAAAAAAhaGRs
cgAAAAAAAAAAbWRpcmFwcGwAAAAAAAAAAAAAAAAsaWxzdAAAACSpdG9vAAAAHGRhdGEAAAABAAAAAExhdmY2MS43LjEwMwAA
AAhmcmVlAAAOHG1kYXTeAgBMYXZjNjEuMTkuMTAxAAJgnlHSOjsOiXnr1Ouc+rvJIkuLPKT/5sNu4H4L1XsXfaK0wV4/x6Xg
6v/br/Bvq31b6toYGNgwMDIkSI2bNm0VChKbNmzaJEillxNm5UUssuONAg/DSqH7VLovtUyh9m9B8u9JloPxMvA4AAACYQYF
//9d3EXpvebZSLeWLNgg2SPu73gyNjQgLSBjb3JlIDE2NCByMzEwOCAzMWUxOWY5IC0gSC4yNjQvTVBFRy00IEFWQyBjb2Rl
YyAtIENvcHlsZWZ0IDIwMDMtMjAyMyAtIGh0dHA6Ly93d3cudmlkZW9sYW4ub3JnL3gyNjQuaHRtbCAtIG9wdGlvbnM6IGNh
YmFjPTEgcmVmPTEgZGVibG9jaz0xOi0zOi0zIGFuYWx5c2U9MHgzOjB4MTMzIG1lPXVtaCBzdWJtZT0xMCBwc3k9MSBwc3lf
cmQ9Mi4wMDowLjcwIG1peGVkX3JlZj0wIG1lX3JhbmdlPTI0IGNocm9tYV9tZT0xIHRyZWxsaXM9MiA4eDhkY3Q9MSBjcW09
MCBkZWFkem9uZT0yMSwxMSBmYXN0X3Bza2lwPTEgY2hyb21hX3FwX29mZnNldD0tNCB0aHJlYWRzPTEgbG9va2FoZWFkX3Ro
cmVhZHM9MSBzbGljZWRfdGhyZWFkcz0wIG5yPTAgZGVjaW1hdGU9MSBpbnRlcmxhY2VkPTAgYmx1cmF5X2NvbXBhdD0wIGNv
bnN0cmFpbmVkX2ludHJhPTAgYmZyYW1lcz0wIHdlaWdodHA9MCBrZXlpbnQ9MSBrZXlpbnRfbWluPTEgc2NlbmVjdXQ9NDAg
aW50cmFfcmVmcmVzaD0wIHJjPWNyZiBtYnRyZWU9MCBjcmY9MjMuMCBxY29tcD0wLjYwIHFwbWluPTAgcXBtYXg9NjkgcXBz
dGVwPTQgaXBfcmF0aW89MS40MCBhcT0xOjEuMjAAgAAAABVliIQFc5/+98nvwKbr2961v2ABAPkBOJDayN1UU4spxZLhz/Pt
rhs8f/Wv3641xr/6eP588a41/6e/8+eNdaDf62jo9kYhdAmWELP1Os3lMbc4DOcBgZ3CZgYGdwkJBgZ3CQmE2Eu/whVhup85
cr0pW9KE3szcoSVJZg0oSEkrwNKEhLHLxDUUUUGoooo4AUDvCxpnfO/2fv7ebnThqtXV3DgkkgS67nTdmzGd9yGT4Az+4GTM
Bn94RkzAZ/cDh8AZ/cDJmA4BBC8J4p0zK/P/9n+P/X/3u9XNVM9vt8Pf8cu+iUNdFCMCKiiiiiiihhl0GtGw9eYlMfmuUzbf
+O3U4AEELwoifTMr5//v3/+v66mtax7bzv4zn25eArQ+U85zqKeeeeec86hOc6ooal6XHnzp+V4BzxZGKZwBCC8KAo0xn2//
ufn/1/97u9SW69d/Wevvt3VeSx8vlEs5jRRRRRRRRVRIJERWqvWJTTVSqYpQ7ZjgAQIvCYLNMx9v/77/1/8tXems6nffxznk
8KlAS886lsz2l7SxLybPNu7VymXMI5yzYRih30/eWXgBCC8Rot0Ih0IhK+f/6vf/r/73erheM6nz96qnduuAEhITHapQSEhI
SEhISEzPVFl6cIrLkrJuS4RhrjupJZrvQNIqFQOAAP4vCgKNMzP0//qd/+v/rNal3w51+fx3vzTyoQL6aEHIv10dHRRQYK6b
7P1MuNLWRJfQnZU6pTXwJcABCC8Rgs0xXz//yf/P/e5q11a/f2v5++3bmuZoAwMDQWNrBiRIkSBs973aaKQg5zlAoxFUwQuu
cAEELwoCjTKz8//2/0/9f/e71q5FbziZo78ukHGKJchjRRRRRRBAiUREiopcVL2bCiR3wUlwAQQvCcKtMyvn/+/f//nzer1L
qSe/tPXxTwq93B9HnkpZc88888l555LtpSPXPX0iSCa4lK0+tTgBBi8Jor0yq/P/9r9v/X/3mr4lqTvpWsd1XiD6UUIdIqKK
KKKKKG4sNrJkZZiQWec6LdHclwEALwmivTN18//35/6/97u+jiszPZ68x41NzQnnnfPCU8888/VPOq9F6L71aXKW9sL+RjBH
n3nSfAEGLxHinTKr7f/0/H/r/7zWrllX48368x3VKQAwMDYWLWDGzYMbNgxsGlUDY1pWisolB7bJlFFek358APwvEWLdMyv2
//q9//P/vervVS8v5+HfmnlkxoWiwOG1awMDAwOjmrLHCVUqxq0ygMdWPE9hFRsvsS4BCC8SAo0ynv//fr/5/8r1NaIc9T3+
Nu6olAJCQmO1hQSEhISJCSoSlKrONJbr4G25Kctlv5LklJoxS4ABAC8LGmbr9P/7v2/9f/Wavq7pl+/1nPxTv3MaGuihByKi
iiiiiiha+qhddBkhfkYBakBSBEARvbRpajFnAQgvCeKdMp8//8p/+f+L1fF3Q9fF/b8cu5KQfKec51GnnnnnnnnPzIJ+l/cp
dApe99WtMpC+A+JwAQQvCiJ9Myvz//Z/j/1/97vWuK1uPHxnPR3bvJY+UUS0GNFFFFFxii+XyiyzAimqpcxRqnibBzQvvq78
AQQvCxpmV8//8p/9/+bmtTS5nr4r3/B31MWOd55KWzPPPPMeYxjAljzGgn6SNgJDQGIUAk1hSfY3l6cBCC8J4p0Ih0in2//p
e//z/7y7vV3mt+PqeOMdu6IPp9PohJF9NevXRRrgbgo3a7RyrWywP5dUb4moilNSaQOHAPovCWLdGIdE5ft//W3/6/++ru7l
XM59t+vvj0ld5Ynn9XzkX6/X6/UdzevQj/XunS5RkJJjF3OagVHAAQgvEgKNCIdIp7//8t//P/tepxJdSe/xmdcuzKyWAYGB
oLFrBgYGBgYGvEkVc3mSBqF61heJv+PnKPUZzsoAZOAA/C8LGjEOic1+n/9j3/9//ma1q7qtV8/jfj749M1uoOMUS0mNFFFF
FFFEEXFEC+sIQkgEoUFWBQAn6I6ZvdboypOAAQYvCxoRDpB8//8p/9v9r1eolSb4d+1O/cyw+n0+iU3E89z8/08/pzu87GMe
ggWbnr62BK0rScVAYMw62eOit2UTZp4BAi8k5IFOjEOiZX5/+Of5/63q9XLqVz7b37U78c1YyxmJhLQ/gbNiiiiiiiijW2b6
QI8BLCMtozk8Ay/tG9sFco8qTgECLxTEgVaEQ6RT5//vZ/8/6W6vVJWvf2d+2PGpkgxm6ulP094p5555555551b1CkNN4FF7
v3TM9ac0/QkmWx8BCC8R4p0Ih0Ih0S6/P/975/9f/e71qLZN9ZnVOzdZUAMDA2Fi1mzYMDG5QaU3EzKbhDnBemg1Y6Lyr7BK
hLVScgxio4AA/i8IlCQ4r0Ih0hX5//D3/7/8zV6qxVdZ4+tvOpUB57vdd/j1o/1gYGBgZG6LtFzrZya5ISwoSz5DyrlLU1tf
5JJnz9XAAQgvEJAkUKNCIdCIdEPf/+1v/T/2u9aurmX6+M37bdm1bsBISExrscwygkJCQkJCQkJSlcsCqVpw9dtkC19qetqM
Mm5lmA4Cw4AA/C8LGjEOiM/T/+n4/9f/Wa0uVdXz1Xr6x6Ve1CjpofORfr9fr9dFFFCqFwChnOMPueMA62mL6QwBK8WmY+B5
BU18AQQvEHJCjoRDpB3//cf9/5vTWrZGcOfO3duslgGBgZqV6d+X5818vl8ubZ8vl8vlFzP8X55z5RI2QfonKeQUBCjY5Y3g
gUgMnAECLwsaEQ6EQ6Jlfn/+z/H/r/56mtaiSfn9c9/qnhyZB8oolyGNFFFFFFFEqKKLKervh7maiAxJYi8AoA49EK9FSoQF
xlI8AQAvFMUtCIdIp8//2M//d51fmy6l89OeseO5zdjOM4q1vw4m3nnnnud7ze8wnz53m0r8/GMxt37XL5944hjzE/Tb5xrF
A08BBi8QljKOjEOiVX2/6d/8/zd64Wvc79nr6x3HOWAkJmxFm3fC6/BRRRRRu10a930oHPekB5LYBjblGvDAEmsbMmCAIKEe
AP4vEYLNCIdI5v1//Wf/P+dTXVSVb5+s35p5cs1QJXr3fez+76gwMGXrxYZe/7tHPy3gStA36Lr1v6i1HbRPlG8ArwEGLxHk
nQiHSKe//9Xv/1/97mruLyb6ePY7u25YBgYGgsWsGBgYGBgY2DSg0RIGyz8coRljAUS+PsQaAnfnr/1vCaGgY+AA/C8cyGF2
kM/T/+2/x/73d6RdN+3PPtTl5ZdBOGeGbFx/2pWBgYGBygbGacHgV+sKUrL7I6/vdOrSStS8/rhvaNd9uaInwAEILxiosUaM
Q6Inv//Y9f+v/ld3NSTL+fq++Kdm77ywzs7OEByYUEhISEhISJCbalpUqE5dJy0TgHCfms8ApR3+0VhYcAD+LwsaEQ6EQ6Jz
X6f/3Pz/6/+93rjSuK55/Hfj748+4B9KKEHIqKKKF0UUBZjDz6KIADxgdJjGFoYBg9TcD7mLBYVHAQAvEHIyloRDpFV8//2P
r/z+r4nBJV88VvrHjk5lgGBhynO+h3HPPPPPPzc0882yp9/eDz9zYBZFhjQ6ABh/SZkUgQD2cAE6TxCwRH6EQ6IRJvr/pz/3
6ePqtOK0uRI4rtwAeHh5+y+7d1ft7vHnn6QAAGHDw9twAAYcPD23AABhw8PbcAAFPGHu4gAU49tn+JQ4/0JaC2YvwAEskabJ
XShsjxZLgOX7fz54tz/H9P9frzd9T/8v+gWHRN1BcNqQ+lrTCCComTxc88X0nERfRl68DAwSE8Z4FgCI3UAKMUX9W833PPqN
UPwX1Xneeeee/fKKLgEYgbRw
""", options: .ignoreUnknownCharacters)!

// Four seconds of silent AAC-LC in MP4, with no video track.
private let soundOnly = Data(base64Encoded: """
AAAAHGZ0eXBpc29tAAACAGlzb21pc28ybXA0MQAAAuptb292AAAAbG12aGQAAAAAAAAAAAAAAAAA
AAPoAAAPoAABAAABAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAEAA
AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAAACOXRyYWsAAABcdGtoZAAAAAMAAAAAAAAA
AAAAAAEAAAAAAAAPoAAAAAAAAAAAAAAAAQEAAAAAAQAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAA
AAAAAEAAAAAAAAAAAAAAAAAAACRlZHRzAAAAHGVsc3QAAAAAAAAAAQAAD6AAAAQAAAEAAAAAAbFt
ZGlhAAAAIG1kaGQAAAAAAAAAAAAAAAAAAD6AAAD+AFXEAAAAAAAtaGRscgAAAAAAAAAAc291bgAA
AAAAAAAAAAAAAFNvdW5kSGFuZGxlcgAAAAFcbWluZgAAABBzbWhkAAAAAAAAAAAAAAAkZGluZgAA
ABxkcmVmAAAAAAAAAAEAAAAMdXJsIAAAAAEAAAEgc3RibAAAAH5zdHNkAAAAAAAAAAEAAABubXA0
YQAAAAAAAAABAAAAAAAAAAAAAQAQAAAAAD6AAAAAAAA2ZXNkcwAAAAADgICAJQABAASAgIAXQBUA
AAAAAQ2IAAAB9wWAgIAFFAhW5QAGgICAAQIAAAAUYnRydAAAAAAAAQ2IAAAB9wAAACBzdHRzAAAA
AAAAAAIAAAA/AAAEAAAAAAEAAAIAAAAAHHN0c2MAAAAAAAAAAQAAAAEAAABAAAAAAQAAABRzdHN6
AAAAAAAAAAQAAABAAAAAFHN0Y28AAAAAAAAAAQAAAxYAAAAac2dwZAEAAAByb2xsAAAAAgAAAAH/
/wAAABxzYmdwAAAAAHJvbGwAAAABAAAAQAAAAAEAAAA9dWR0YQAAADVtZXRhAAAAAAAAACFoZGxy
AAAAAAAAAABtZGlyYXBwbAAAAAAAAAAAAAAAAAhpbHN0AAAACGZyZWUAAAEIbWRhdAEYIAcBGCAH
ARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcB
GCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEY
IAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARgg
BwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAHARggBwEYIAcBGCAH
ARggBwEYIAcBGCAHARggBwEYIAc=
""", options: .ignoreUnknownCharacters)!

private final class VideoPage: NSView {
    override var isFlipped: Bool { true }
    override var acceptsFirstResponder: Bool { true }
}

@main
struct VideoSmoke {
    @MainActor static func main() throws {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? fm.removeItem(at: dir) }
        let file = dir.appendingPathComponent("clip.mp4")
        let audioFile = dir.appendingPathComponent("audio.mp4")
        let alias = dir.appendingPathComponent("alias.mp4")
        let invalid = dir.appendingPathComponent("bad.mp4")
        let progressiveFile = dir.appendingPathComponent("progressive.mp4")
        let cancelledFile = dir.appendingPathComponent("cancelled.mp4")
        let failedFile = dir.appendingPathComponent("failed.mp4")
        try movie.write(to: file)
        try fm.createSymbolicLink(at: alias, withDestinationURL: file)
        try Data("#EXTM3U\nhttps://example.invalid/video.ts".utf8).write(to: invalid)
        precondition(LocalMovie.asset(URL(string:"https://example.invalid/clip.mp4")!) == nil)
        precondition(LocalMovie.asset(alias) == nil && LocalMovie.asset(invalid) == nil)
        precondition(LocalMovie.asset(file)?.referenceRestrictions == .forbidAll)
        precondition(LocalMovie.target(-5, duration: 25) == 0)
        precondition(LocalMovie.target(29, duration: 25) == 25)
        precondition(LocalMovie.target(.nan, duration: 10) == nil)
        precondition(LocalMovie.target(1, duration: .infinity) == nil)
        precondition(LocalMovie.clock(3661.9) == "1:01:01")
        precondition(LocalMovie.seekTolerance.seconds > 0 && LocalMovie.seekTolerance.seconds <= 0.1)
        print("PASS local MP4 policy, reference restrictions and seek bounds")
        if CommandLine.arguments.contains("--headless") { return }

        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.finishLaunching()
        let source = NSWindow(contentRect: NSRect(x:0,y:0,width:640,height:400),
                              styleMask: [.titled,.closable], backing: .buffered, defer: false)
        source.center()
        source.makeKeyAndOrderFront(nil)
        app.activate(ignoringOtherApps: true)
        let controller = VideoPlayerController()
        controller.present(file: file, from: source)
        guard let panel = controller.window, let root = panel.contentView, let screen = panel.screen,
              let initialPlayer = root.subviews.compactMap({ $0.layer as? AVPlayerLayer }).first?.player,
              let controls = root.subviews.first(where: { $0 is NSStackView }) as? NSStackView,
              let timeline = controls.arrangedSubviews.first(where: { $0.identifier?.rawValue == "QueenHiveTimeline" }) as? NSSlider,
              let volume = controls.arrangedSubviews.first(where: { $0.identifier?.rawValue == "QueenHiveVolume" }) as? NSSlider,
              let speed = controls.arrangedSubviews.first(where: { $0.identifier?.rawValue == "QueenHiveSpeed" }) as? NSButton,
              let slide = volume.action else {
            fatalError("Missing video player controls (screen available: \(source.screen != nil))")
        }
        precondition(controls.layer?.cornerRadius == CGFloat(12),
                     "Video controls should read as one compact control group, not a pill")
        precondition(panel.frame == screen.frame, "Video frame \(panel.frame) does not match screen \(screen.frame)")
        func wait(_ reason: String, startup: AVPlayer? = nil, _ condition: () -> Bool) {
            let attached = root.subviews.compactMap { ($0.layer as? AVPlayerLayer)?.player }.first
            let observed = startup ?? attached ?? initialPlayer
            let observedItem = observed.currentItem
            let deadline = Date().addingTimeInterval(startup == nil ? 15 : 20)
            while !condition() && Date() < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.05))
            }
            if !condition() {
                let ranges = observedItem?.loadedTimeRanges.map { $0.timeRangeValue.duration.seconds } ?? []
                let waiting = observed.reasonForWaitingToPlay?.rawValue ?? "-"
                let labels = root.subviews.compactMap { ($0 as? NSTextField)?.stringValue }
                fatalError("\(reason), timeline \(timeline.doubleValue)/\(timeline.maxValue), \(labels), " +
                           "player \(observed.status.rawValue), item \(observedItem?.status.rawValue ?? -1), " +
                           "time \(observed.currentTime().seconds), rate \(observed.rate), " +
                           "clock \(observed.timeControlStatus.rawValue), waiting \(waiting), buffers \(ranges)")
            }
        }
        func waitForSeek(_ reason: String, _ player: AVPlayer, _ target: Double, tolerance: Double = 0.1) {
            wait(reason) {
                abs(timeline.doubleValue - target) < tolerance && abs(player.currentTime().seconds - target) < tolerance
            }
        }
        func event(_ code: UInt16, in window: NSWindow, text: String = "", flags: NSEvent.ModifierFlags = []) -> NSEvent {
            NSEvent.keyEvent(with:.keyDown, location:.zero, modifierFlags:flags, timestamp:0,
                windowNumber:window.windowNumber, context:nil, characters:text, charactersIgnoringModifiers:text,
                isARepeat:false, keyCode:code)!
        }
        func key(_ code: UInt16) { panel.sendEvent(event(code, in:panel)) }
        // The local timing clip is deliberately black. Record the actual UI
        // and timestamps separately from the public film in AppSmoke.
        func captureControls(_ name: String) throws {
            root.layoutSubtreeIfNeeded()
            guard let bitmap = root.bitmapImageRepForCachingDisplay(in: root.bounds) else {
                fatalError("Missing video controls snapshot")
            }
            root.cacheDisplay(in: root.bounds, to: bitmap)
            let folder = URL(fileURLWithPath: ".build/screens", isDirectory: true)
            try fm.createDirectory(at: folder, withIntermediateDirectories: true)
            guard let png = bitmap.representation(using: .png, properties: [:]) else {
                fatalError("Video controls encoding failed")
            }
            try png.write(to: folder.appendingPathComponent("seek-" + name + ".png"), options: .atomic)
        }
        wait("Video did not play", startup:initialPlayer) { timeline.maxValue == 25 && timeline.doubleValue > 0 }
        key(49)
        precondition(controls.arrangedSubviews.contains { $0.toolTip == "Spela" },
                     "Pause control did not update synchronously")
        let paused = timeline.doubleValue
        try captureControls("paused")
        key(124)
        waitForSeek("Forward failed", initialPlayer, paused + 10, tolerance: 0.3)
        try captureControls("forward")
        key(123)
        waitForSeek("Back failed", initialPlayer, paused, tolerance: 0.3)
        key(46)
        precondition(controls.arrangedSubviews.contains { $0.toolTip == "Slå på ljud" })
        try captureControls("back-muted")
        guard let scrub = timeline.action else { fatalError("Missing timeline action") }
        timeline.doubleValue = timeline.maxValue
        precondition(timeline.sendAction(scrub, to: timeline.target))
        guard let repeatButton = controls.arrangedSubviews.compactMap({ $0 as? NSButton }).first(where: {
            $0.toolTip == "Spela igen"
        }) else { fatalError("Finished playback did not offer an immediate replay") }
        precondition(repeatButton.accessibilityLabel() == "Spela igen")
        key(123)
        NotificationCenter.default.post(name: AVPlayerItem.didPlayToEndTimeNotification, object: initialPlayer.currentItem)
        precondition(repeatButton.toolTip == "Spela", "Late end notification replaced the pending seek")
        waitForSeek("Seek back from the end failed", initialPlayer, 15)
        timeline.doubleValue = timeline.maxValue
        precondition(timeline.sendAction(scrub, to: timeline.target))
        key(49)
        precondition(repeatButton.toolTip == "Pausa", "Replay control did not update synchronously")
        key(49)
        precondition(repeatButton.toolTip == "Spela", "Pause control did not update synchronously")
        key(49)
        wait("Replay never advanced") { initialPlayer.rate > 0 && timeline.doubleValue > 0 && timeline.doubleValue < 5 }
        key(119)
        precondition(initialPlayer.rate == 0 && timeline.doubleValue == 25)
        precondition(repeatButton.accessibilityLabel() == "Spela igen")
        precondition(timeline.accessibilityValueDescription() == "0:25 / 0:25")
        key(49)
        precondition(repeatButton.toolTip == "Pausa" && timeline.doubleValue == 0)
        wait("Immediate replay after End failed") {
            initialPlayer.rate > 0 && timeline.doubleValue > 0 && timeline.doubleValue < 5 &&
                abs(initialPlayer.currentTime().seconds - timeline.doubleValue) < 0.3
        }
        print("PASS End during playback, immediate replay and accessible end position")
        key(53)
        precondition(controller.window == nil && !fm.fileExists(atPath: file.path))
        controller.present(file: invalid, from: source)
        precondition(!fm.fileExists(atPath: invalid.path))
        precondition(controller.window?.contentView?.subviews.contains {
            ($0 as? NSTextField)?.stringValue.contains("kunde inte spelas") == true && !$0.isHidden
        } == true)
        guard let failedPanel = controller.window else { fatalError("Missing video error") }
        failedPanel.sendEvent(event(46,in:failedPanel))
        precondition(initialPlayer.isMuted, "A failed video changed the mute preference")
        controller.close()
        controller.close()
        precondition(controller.window == nil)
        print("PASS fullscreen playback, pause, ±10s, mute, Escape, failure and file cleanup")

        try movieWithAudio.write(to:audioFile)
        controller.present(file:audioFile,from:source)
        guard let audioPanel = controller.window, let audioRoot = audioPanel.contentView,
              let audioLayer = audioRoot.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              let audioPlayer = audioLayer.player, let audioItem = audioPlayer.currentItem,
              let audioControls = audioRoot.subviews.compactMap({$0 as? NSStackView}).first else {
            fatalError("Missing audio player")
        }
        wait("Audio clip did not become playable", startup:audioPlayer) { audioItem.status == .readyToPlay }
        precondition(audioItem.asset.tracks(withMediaType:.audio).count == 1)
        let initialMute = audioPlayer.isMuted
        precondition(initialMute, "A new clip must respect the user's earlier mute")
        let audioEvent = event(46,in:audioPanel)
        audioPanel.sendEvent(event(125,in:audioPanel))
        precondition(abs(audioPlayer.volume - 0.9) < 0.001 && audioPlayer.isMuted == initialMute)
        audioPanel.sendEvent(audioEvent)
        precondition(audioPlayer.isMuted != initialMute && audioControls.arrangedSubviews.contains {
            $0.toolTip == (audioPlayer.isMuted ? "Slå på ljud" : "Stäng av ljud")
        })
        audioPanel.sendEvent(audioEvent)
        precondition(audioPlayer.isMuted == initialMute && audioControls.arrangedSubviews.contains {
            $0.toolTip == (audioPlayer.isMuted ? "Slå på ljud" : "Stäng av ljud")
        })
        precondition(abs(audioPlayer.volume - 0.9) < 0.001)
        for _ in 0..<2 { audioPanel.sendEvent(event(126,in:audioPanel)) }
        precondition(audioPlayer.volume == 1 && audioPlayer.isMuted == initialMute)
        controller.close()
        precondition(audioPlayer.currentItem == nil && !fm.fileExists(atPath:audioFile.path))
        print("PASS AAC track and mute round trip")

        let held = 128
        let initial = movieWithAudio.count - held
        try Data(movieWithAudio.prefix(initial)).write(to:progressiveFile)
        try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:progressiveFile.path)
        guard let progressive = ProgressiveMovie(file:progressiveFile,length:movieWithAudio.count) else {
            fatalError("Rejected private progressive MP4")
        }
        var progressiveCancelled = 0
        progressive.onCancel = { progressiveCancelled += 1 }
        progressive.advance(to:initial)
        controller.present(file:progressiveFile,from:source,progressive:progressive)
        guard let progressiveRoot = controller.window?.contentView,
              let progressiveLayer = progressiveRoot.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              let progressivePlayer = progressiveLayer.player,
              let progressiveItem = progressivePlayer.currentItem else { fatalError("Missing progressive player") }
        precondition(!progressivePlayer.automaticallyWaitsToMinimizeStalling)
        func displaying() -> Bool {
            progressiveItem.status == .readyToPlay && progressiveLayer.isReadyForDisplay &&
                progressivePlayer.currentTime().seconds > 0.02
        }
        // The network path never publishes a file this small before EOF.
        // Keep the sub-threshold result separate from the growing movie in AppSmoke.
        let cutoff = Date().addingTimeInterval(15)
        while !displaying() && Date() < cutoff {
            RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        }
        print("OBSERVE sub-64 KiB frame before final 128 bytes:", displaying())
        let partialAttributes = try fm.attributesOfItem(atPath:progressiveFile.path)
        let partialSize = partialAttributes[.size] as? NSNumber
        precondition(partialSize?.intValue == initial)
        precondition(progressive.completedFile == nil && controller.completedFile(for:progressiveItem) == nil)
        let output = try FileHandle(forWritingTo:progressiveFile)
        _ = try output.seekToEnd()
        try output.write(contentsOf:movieWithAudio.suffix(held))
        try output.close()
        precondition(progressive.completedFile == nil)
        progressive.finish(success:true)
        precondition(progressive.completedFile == progressiveFile &&
                     controller.completedFile(for:progressiveItem) == progressiveFile)
        wait("Small movie failed to play after completion", startup:progressivePlayer, displaying)
        precondition(progressive.completedFile(for:AVURLAsset(url:progressiveFile)) == nil)
        controller.close()
        precondition(progressiveCancelled == 0)

        try Data(movieWithAudio.prefix(initial)).write(to:cancelledFile)
        try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:cancelledFile.path)
        guard let cancelled = ProgressiveMovie(file:cancelledFile,length:movieWithAudio.count) else {
            fatalError("Rejected cancellable progressive MP4")
        }
        var cancellations = 0
        cancelled.onCancel = { cancellations += 1 }
        controller.present(file:cancelledFile,from:source,progressive:cancelled)
        guard let cancelling = progressiveLayer.player else { fatalError("Missing cancellable player") }
        cancelling.volume = 0.75
        controller.close()
        precondition(cancellations == 1 && cancelled.completedFile == nil &&
                     !fm.fileExists(atPath:cancelledFile.path))

        try Data(movieWithAudio.prefix(initial)).write(to:failedFile)
        try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:failedFile.path)
        guard let failed = ProgressiveMovie(file:failedFile,length:movieWithAudio.count) else {
            fatalError("Rejected failing progressive MP4")
        }
        var failures = 0
        failed.onCancel = { failures += 1 }
        controller.present(file:failedFile,from:source,progressive:failed)
        precondition(progressiveLayer.player !== cancelling && progressiveLayer.player?.volume == 0.75)
        progressiveLayer.player?.volume = 1
        failed.finish(success:false)
        precondition(failures == 1 && failed.completedFile == nil &&
                     !fm.fileExists(atPath:failedFile.path) && controller.window?.contentView?.subviews.contains {
                         ($0 as? NSTextField)?.stringValue.contains("kunde inte spelas") == true && !$0.isHidden
                     } == true)
        controller.close()

        try Data(movieWithAudio.prefix(initial)).write(to:failedFile)
        try fm.setAttributes([.posixPermissions:0o600],ofItemAtPath:failedFile.path)
        guard let short = ProgressiveMovie(file:failedFile,length:movieWithAudio.count) else {
            fatalError("Rejected short progressive MP4")
        }
        var shortFailures = 0
        short.onCancel = { shortFailures += 1 }
        controller.present(file:failedFile,from:source,progressive:short)
        guard let shortPlayer = progressiveLayer.player else { fatalError("Missing short player") }
        short.finish(success:true)
        precondition(shortFailures == 1 && short.completedFile == nil &&
                     !fm.fileExists(atPath:failedFile.path) && controller.window?.contentView?.subviews.contains {
                         ($0 as? NSTextField)?.stringValue.contains("kunde inte spelas") == true && !$0.isHidden
                     } == true)
        controller.close()
        print("PASS small H.264/AAC playback, completion, cancellation and failure")

        try movie.write(to:file)
        let host = VideoPage(frame:source.contentView!.bounds)
        source.contentView = host
        let rect = CGRect(x:37,y:56,width:260,height:146)
        var videoAck: (Bool,Bool,Bool,Double)?
        controller.present(file:file, from:source, inlineIn:host, frame:rect) {
            videoAck = ($0,$1,$2,$3)
        }
        precondition(videoAck == nil)
        guard let surface = host.subviews.first(where:{ $0.identifier?.rawValue == "QueenHiveMovieSurface" }),
              let layer = surface.subviews.compactMap({$0.layer as? AVPlayerLayer}).first,
              let player = layer.player, let item = player.currentItem,
              let expand = surface.subviews.compactMap({$0 as? NSButton}).first(where:{$0.toolTip == "Helskärm"})
              else { fatalError("Missing embedded player") }
        precondition(player.automaticallyWaitsToMinimizeStalling)
        precondition(controller.isInline && controller.window == nil && surface.frame == rect)
        precondition(player !== shortPlayer && shortPlayer.currentItem == nil && player.isMuted == initialMute)
        wait("Embedded clip did not start", startup:player) {
            videoAck != nil && timeline.maxValue == 25 && timeline.doubleValue > 0 && layer.isReadyForDisplay
        }
        precondition(videoAck!.0 && videoAck!.1 && !videoAck!.2 && videoAck!.3 > 0)
        videoAck = nil
        precondition(controller.scriptedPause { videoAck = ($0,$1,$2,$3) })
        wait("Video pause was not acknowledged") { videoAck != nil }
        precondition(videoAck!.0 && videoAck!.1 && videoAck!.2 && player.rate == 0)
        videoAck = nil
        precondition(controller.scriptedSeek(0) { videoAck = ($0,$1,$2,$3) })
        wait("Video seek was not acknowledged") { videoAck != nil }
        precondition(videoAck!.0 && videoAck!.1 && videoAck!.2 && abs(videoAck!.3) <= 0.1)
        let videoPosition = videoAck!.3
        videoAck = nil
        precondition(controller.scriptedPlay { videoAck = ($0,$1,$2,$3) })
        wait("Video resume was not acknowledged") { videoAck != nil }
        precondition(videoAck!.0 && videoAck!.1 && !videoAck!.2 && videoAck!.3 > videoPosition)
        var videoPaused = false
        controller.observeScriptedState { reason,active,paused,time in
            if reason == .pause && active && paused && time > videoPosition { videoPaused = true }
        }
        precondition(source.makeFirstResponder(host))
        precondition(!controller.handleInlineKey(event(49,in:source)) && player.rate > 0)
        precondition(!controller.handleInlineKey(event(125,in:source)) && player.volume == 1)
        precondition(!controller.handleInlineKey(event(23,in:source,text:"5")))
        precondition(!controller.handleInlineKey(event(29,in:source,text:"=",flags:.shift)))
        precondition(!controller.handleInlineKey(event(124,in:source,flags:.shift)))
        precondition(!controller.handleInlineKey(event(119,in:source)) && player.rate > 0)
        precondition(source.makeFirstResponder(surface))
        precondition(controller.handleInlineKey(event(49,in:source)))
        wait("Embedded pause") { player.rate == 0 && controls.arrangedSubviews.contains { $0.toolTip == "Spela" } }
        precondition(videoPaused && player.isMuted == initialMute)
        print("PASS inline video script play, pause, seek, resume, native pause and mute retention")
        precondition(controller.handleInlineKey(event(124,in:source)))
        wait("Embedded seek") { timeline.doubleValue >= 10 && player.currentTime().seconds >= 10 }
        let position = player.currentTime().seconds
        let muted = player.isMuted
        try captureControls("inline-260")
        func checkStrip(_ minSeekWidth: CGFloat) {
            let buttons = controls.arrangedSubviews.compactMap { $0 as? NSButton }.filter { $0 !== speed }
            precondition(speed.isHidden == (surface.bounds.width < 600))
            if !speed.isHidden {
                let point = surface.convert(NSPoint(x:speed.bounds.midX, y:speed.bounds.midY), from:speed)
                precondition(controls.hitTest(point) === speed && speed.action != nil)
                precondition(speed.accessibilityLabel() == "Uppspelningshastighet")
                precondition(speed.attributedTitle.size().width < speed.bounds.width)
                precondition(abs(speed.frame.width - 44) < 0.01 && !speed.frame.intersects(timeline.frame))
            }
            precondition(surface.bounds.contains(controls.frame) && timeline.frame.width >= minSeekWidth,
                         "Player \(surface.bounds), strip \(controls.frame), seek \(timeline.frame)")
            precondition(buttons.count == 4 && buttons.allSatisfy { !$0.isHidden && $0.frame.width >= 28 })
            precondition(volume.isHidden == (surface.bounds.width < 544))
            if !volume.isHidden {
                let point = surface.convert(NSPoint(x: volume.bounds.midX, y: volume.bounds.midY), from: volume)
                let target = controls.hitTest(point)
                precondition(target === volume || target?.isDescendant(of: volume) == true)
                precondition(volume.frame.width >= 84 && !volume.frame.intersects(timeline.frame))
            }
            guard let clock = surface.subviews.first(where: { $0.identifier?.rawValue == "QueenHiveCompactClock" }) as? NSStackView,
                  let label = clock.arrangedSubviews.first as? NSTextField else {
                fatalError("Missing video time")
            }
            let compact = surface.bounds.width < 416
            let stamp = controls.arrangedSubviews.compactMap({ $0 as? NSTextField }).first
            precondition(clock.isHidden != compact && (stamp?.isHidden ?? true) == compact)
            let elapsed = LocalMovie.clock(timeline.doubleValue)
            if compact {
                precondition(label.stringValue == elapsed + " / 0:25" || label.stringValue == elapsed)
                precondition(clock.frame.width > 0 && surface.bounds.contains(clock.frame))
                precondition(!clock.frame.intersects(controls.frame))
                for button in surface.subviews.compactMap({ $0 as? NSButton }) {
                    precondition(!clock.frame.intersects(button.frame))
                }
            } else {
                precondition(stamp?.stringValue == elapsed + " / 0:25")
            }
        }
        checkStrip(44)
        expand.performClick(nil)
        guard let full = controller.window, let display = full.screen else { fatalError("No fullscreen window") }
        precondition(!controller.isInline && full.frame == display.frame && full.contentView === surface)
        precondition(expand.toolTip == "Lämna helskärm" && layer.player === player && player.currentItem === item)
        let resized = CGRect(x:10,y:15,width:608,height:342)
        controller.updateInlineFrame(resized)
        full.sendEvent(event(53,in:full))
        precondition(controller.isInline && surface.superview === host && surface.frame == resized)
        precondition(layer.player === player && player.currentItem === item && player.rate == 0 && player.isMuted == muted)
        precondition(abs(player.currentTime().seconds - position) < 0.1 && fm.fileExists(atPath:file.path))
        try captureControls("inline-returned")
        checkStrip(100)
        controller.updateInlineFrame(CGRect(x:10,y:10,width:204,height:115))
        try captureControls("inline-small")
        checkStrip(44)
        precondition(!controller.handleInlineKey(event(125,in:source,flags:.option)) && player.volume == 1)
        precondition(controller.handleInlineKey(event(125,in:source)))
        precondition(abs(player.volume - 0.9) < 0.001 && player.rate == 0 && player.isMuted == muted)
        guard let badge = surface.subviews.first(where: { $0.identifier?.rawValue == "QueenHiveCompactClock" }) as? NSStackView,
              let label = badge.arrangedSubviews.first as? NSTextField,
              let audio = controls.arrangedSubviews.compactMap({ $0 as? NSButton }).last else { fatalError("Missing volume controls") }
        precondition(!badge.isHidden && label.stringValue.contains("90 %"))
        precondition(audio.accessibilityValueDescription()?.contains("90 %") == true)
        try captureControls("inline-volume")
        wait("Volume should give way to elapsed time") { label.stringValue.contains(":") }
        precondition(controller.handleInlineKey(event(46,in:source)))
        precondition(!player.isMuted && !badge.isHidden && label.stringValue == "90 %")
        precondition(controller.handleInlineKey(event(46,in:source)))
        precondition(player.isMuted && label.stringValue == "Tyst 90 %")
        precondition(!controller.handleInlineKey(event(23,in:source,text:"5",flags:.command)))
        precondition(controller.handleInlineKey(event(23,in:source,text:"5")))
        precondition(timeline.doubleValue == 12.5 && label.stringValue.hasPrefix("0:12"))
        precondition(timeline.accessibilityValueDescription() == "0:12 / 0:25")
        waitForSeek("Embedded half seek", player, 12.5)
        precondition(player.rate == 0 && player.isMuted == muted)
        precondition(!controller.handleInlineKey(event(115,in:source,flags:.command)))
        precondition(!controller.handleInlineKey(event(119,in:source,flags:.shift)))
        precondition(timeline.doubleValue == 12.5 && timeline.accessibilityHelp()?.contains("Home") == true)
        guard let earlier = timeline.accessibilityCustomActions()?.first(where: { $0.name == "Spola tillbaka 1 sekund" })?.handler,
              let later = timeline.accessibilityCustomActions()?.first(where: { $0.name == "Spola fram 1 sekund" })?.handler else {
            fatalError("Missing timeline accessibility actions")
        }
        precondition(timeline.accessibilityHelp()?.contains("Skift") == true)
        precondition(!controller.handleInlineKey(event(124,in:source,flags:[.option,.shift])))
        precondition(controller.handleInlineKey(event(124,in:source,flags:.shift)))
        precondition(label.stringValue.hasPrefix("0:13"))
        precondition(earlier() && timeline.accessibilityValueDescription() == "0:12 / 0:25")
        precondition(later() && timeline.accessibilityValueDescription() == "0:13 / 0:25")
        waitForSeek("Compact one-second seek", player, 13.5)
        precondition(player.rate == 0 && player.isMuted == muted && volume.doubleValue == 90)
        try captureControls("inline-fine")
        guard let speeds = repeatButton.menu,
              let normal = speeds.items.firstIndex(where: { $0.title == "Hastighet 1×" }),
              let slower = repeatButton.accessibilityCustomActions()?.first(where: { $0.name == "Spela långsammare" })?.handler,
              let faster = repeatButton.accessibilityCustomActions()?.first(where: { $0.name == "Spela snabbare" })?.handler else {
            fatalError("Missing playback speed menu or accessibility actions")
        }
        precondition(speeds.items[normal].state == .on)
        precondition(!controller.handleInlineKey(event(47,in:source,text:">",flags:[.command,.shift])))
        precondition(controller.handleInlineKey(event(47,in:source,text:">",flags:.shift)))
        precondition(player.rate == 0 && abs(player.currentTime().seconds - 13.5) < 0.1)
        precondition(!badge.isHidden && label.stringValue == "1,25×" && speeds.items[normal].state == .off)
        precondition(repeatButton.accessibilityValueDescription() == "Hastighet 1,25×")
        try captureControls("inline-speed")
        precondition(!controller.handleInlineKey(event(29,in:source,text:"=",flags:[.command,.shift])))
        precondition(controller.handleInlineKey(event(29,in:source,text:"=",flags:.shift)))
        precondition(speeds.items[normal].state == .on && label.stringValue == "1×")
        precondition(abs(timeline.doubleValue - 13.5) < 0.1 && player.rate == 0 && player.isMuted == muted)
        precondition(controller.handleInlineKey(event(10,in:source,text:">",flags:.shift)))
        precondition(controller.handleInlineKey(event(119,in:source)))
        precondition(repeatButton.toolTip == "Spela igen" && label.stringValue.hasPrefix("0:25"))
        precondition(controller.handleInlineKey(event(115,in:source)))
        precondition(repeatButton.toolTip == "Spela" && label.stringValue.hasPrefix("0:00"))
        waitForSeek("Embedded Home after End", player, 0)
        precondition(player.rate == 0 && player.isMuted == muted)
        precondition(controller.handleInlineKey(event(3,in:source)))
        guard let again = controller.window else { fatalError("Fullscreen shortcut") }
        precondition(abs(player.volume - 0.9) < 0.001)
        surface.layoutSubtreeIfNeeded()
        checkStrip(100)
        precondition(speed.attributedTitle.string == "1,25×" && speed.accessibilityValueDescription() == "1,25×")
        try captureControls("fullscreen-speed")
        let fullscreenButtons = controls.arrangedSubviews.compactMap { $0 as? NSButton }
        again.sendEvent(event(49,in:again))
        wait("Fullscreen did not resume at the chosen speed") { player.rate == 1.25 && player.currentTime().seconds > 0.1 }
        precondition(faster() && player.rate == 1.5 && speed.attributedTitle.string == "1,5×")
        again.sendEvent(event(43,in:again,text:"<",flags:.shift))
        precondition(player.rate == 1.25 && player.isMuted == muted && volume.doubleValue == 90)
        again.sendEvent(event(49,in:again))
        precondition(player.rate == 0 && slower() && speeds.items[normal].state == .on)
        precondition(faster() && player.rate == 0)
        speeds.performActionForItem(at: normal)
        precondition(player.rate == 0 && speeds.items[normal].state == .on && label.stringValue == "1×")
        print("PASS playback speed at 204 pt, fullscreen, keyboard, menu and accessibility")
        again.sendEvent(event(25,in:again,text:"9"))
        waitForSeek("Fullscreen 90 percent", player, 22.5)
        again.sendEvent(event(29,in:again,text:"0"))
        for (code, target) in [(124, 10), (124, 20), (123, 10)] {
            again.sendEvent(event(UInt16(code),in:again))
            precondition(timeline.doubleValue == Double(target))
            precondition(timeline.accessibilityValueDescription() == "0:\(target) / 0:25")
        }
        waitForSeek("Rapid seeks lost their target", player, 10)
        again.sendEvent(event(123,in:again,flags:.shift))
        again.sendEvent(event(123,in:again,flags:.shift))
        again.sendEvent(event(124,in:again,flags:.shift))
        precondition(earlier() && abs(timeline.doubleValue - 8) < 0.1)
        precondition(later() && abs(timeline.doubleValue - 9) < 0.1)
        waitForSeek("Fullscreen one-second seeks", player, 9)
        print("PASS one-second keyboard and accessibility seeks in compact and fullscreen controls")
        again.sendEvent(event(29,in:again,text:"0"))
        waitForSeek("Fullscreen start", player, 0)
        precondition(player.rate == 0 && player.isMuted == muted)
        again.sendEvent(event(46,in:again))
        precondition(!player.isMuted && !badge.isHidden && label.stringValue == "Volym 90 %")
        again.sendEvent(event(46,in:again))
        precondition(player.isMuted && label.stringValue == "Tyst 90 %")
        print("PASS focused numeric seeking, paused audio state and shortcut isolation")
        precondition(fullscreenButtons.allSatisfy { abs($0.frame.width - 44) < 0.01 },
                     "Fullscreen button frames \(fullscreenButtons.map { $0.frame.width }); " +
                     "alignment insets \(fullscreenButtons.map { $0.alignmentRectInsets })")
        precondition(volume.isContinuous && volume.doubleValue == 90 && volume.accessibilityLabel() == "Videons volym")
        volume.doubleValue = 37
        precondition(volume.sendAction(slide, to: volume.target))
        precondition(abs(player.volume - 0.37) < 0.001 && player.rate == 0 && player.isMuted == muted)
        precondition(volume.accessibilityValueDescription()?.contains("37 %") == true)
        try captureControls("fullscreen-volume")
        volume.doubleValue = 90
        precondition(volume.sendAction(slide, to: volume.target))
        again.sendEvent(event(125,in:again))
        precondition(volume.doubleValue == 80 && abs(player.volume - 0.8) < 0.001 && !badge.isHidden && label.stringValue.contains("80 %"))
        again.sendEvent(event(3,in:again))
        precondition(controller.isInline && surface.superview === host && player.currentItem === item)
        precondition(abs(player.volume - 0.8) < 0.001 && player.isMuted == muted && player.rate == 0)
        guard volume.isHidden, let menu = audio.menu, let half = menu.items.firstIndex(where: { $0.tag == 50 }),
              let louder = audio.accessibilityCustomActions()?.first(where: { $0.name == "Höj volymen" })?.handler else {
            fatalError("Missing compact volume menu or accessibility action")
        }
        menu.performActionForItem(at: half)
        precondition(player.volume == 0.5 && menu.items[half].state == .on && player.isMuted == muted)
        precondition(louder() && abs(player.volume - 0.6) < 0.001 && menu.items[half].state == .off)
        precondition(player.rate == 0 && player.currentTime().seconds < 0.1)
        for _ in 0..<9 { precondition(controller.handleInlineKey(event(125,in:source))) }
        precondition(player.volume == 0 && audio.toolTip == "Slå på ljud")
        audio.performClick(nil)
        precondition(!player.isMuted && abs(player.volume - 0.1) < 0.001 && audio.toolTip == "Stäng av ljud")
        print("PASS volume bounds, focus, accessible feedback and inline/fullscreen round trip")
        precondition(controller.handleInlineKey(event(53,in:source)))
        precondition(!controller.isInline && surface.superview == nil && !fm.fileExists(atPath:file.path))
        precondition(!louder())
        precondition(!earlier() && !later() && !slower() && !faster())
        print("PASS volume slider, compact speaker menu, accessibility action and playback position")
        print("PASS embedded player, focus, seek, fullscreen round trips and file lifetime")

        try movieWithAudio.write(to:audioFile)
        controller.present(file:audioFile,from:source,inlineIn:host,frame:rect,muted:true)
        precondition(layer.player === player && player.isMuted && audio.toolTip == "Slå på ljud")
        wait("Muted AAC clip did not start", startup:player) {
            player.currentItem?.status == .readyToPlay && !expand.isHidden
        }
        expand.performClick(nil)
        guard let mutedPanel = controller.window else { fatalError("Missing muted fullscreen window") }
        precondition(player.isMuted && abs(player.volume - 0.1) < 0.001)
        mutedPanel.sendEvent(event(53,in:mutedPanel))
        precondition(controller.isInline && player.isMuted)
        controller.close()
        try movie.write(to:file)
        controller.present(file:file,from:source)
        precondition(layer.player === player && !player.isMuted && abs(player.volume - 0.1) < 0.001)
        controller.close()
        print("PASS initial muted attribute, fullscreen and independent user audio settings")

        try soundOnly.write(to:audioFile)
        let strip = CGRect(x:0,y:0,width:204,height:116)
        var playAck: (Bool,Bool,Bool,Double)?
        controller.present(file:audioFile,from:source,inlineIn:host,frame:strip,audioOnly:true) {
            playAck = ($0,$1,$2,$3)
        }
        precondition(playAck == nil)
        wait("Scripted AAC play was not acknowledged", startup:player) { playAck != nil }
        precondition(playAck!.0 && playAck!.1 && !playAck!.2 && playAck!.3 > 0 &&
                     timeline.doubleValue > 0 && player.rate > 0 && !controls.isHidden)
        precondition(controller.isInline && layer.player == nil && expand.isHidden && surface.frame == strip)
        precondition(timeline.accessibilityLabel() == "Spola i ljudet")
        precondition(!controller.handleInlineKey(event(3,in:source)) && controller.window == nil)

        var pauseAck: (Bool,Bool,Bool,Double)?
        let acceptedPause = controller.scriptedPause { pauseAck = ($0,$1,$2,$3) }
        precondition(acceptedPause && pauseAck == nil)
        wait("Scripted AAC pause was not acknowledged") { pauseAck != nil }
        precondition(pauseAck!.0 && pauseAck!.1 && pauseAck!.2 && player.rate == 0)
        var seekAck: (Bool,Bool,Bool,Double)?
        let acceptedSeek = controller.scriptedSeek(2) { seekAck = ($0,$1,$2,$3) }
        precondition(acceptedSeek && seekAck == nil)
        wait("Scripted AAC seek was not acknowledged") { seekAck != nil }
        precondition(seekAck!.0 && seekAck!.1 && seekAck!.2 && abs(seekAck!.3 - 2) <= 0.1)
        var resumed: (Bool,Bool,Bool,Double)?
        let acceptedPlay = controller.scriptedPlay { resumed = ($0,$1,$2,$3) }
        precondition(acceptedPlay && resumed == nil)
        wait("Scripted AAC resume was not acknowledged") { resumed != nil }
        precondition(resumed!.0 && resumed!.1 && !resumed!.2 && resumed!.3 > seekAck!.3)

        var states = [(VideoPlayerController.MediaStateReason,Bool,Bool,Double)]()
        controller.observeScriptedState { states.append(($0,$1,$2,$3)) }
        precondition(controller.handleInlineKey(event(49,in:source)) && player.rate == 0)
        precondition(states.count == 1 && states[0].0 == .pause && states[0].1 && states[0].2)
        precondition(controller.handleInlineKey(event(23,in:source,text:"5")))
        waitForSeek("Audio seek failed",player,timeline.maxValue / 2,tolerance:0.1)
        wait("Native audio seek was not reported") { states.count == 2 }
        precondition(states[1].0 == .seek && states[1].1 && states[1].2)
        let baseline = states.count
        precondition(controller.handleInlineKey(event(49,in:source)))
        precondition(states.count == baseline)
        wait("Native audio resume was not reported",startup:player) { states.count == baseline + 1 }
        precondition(states.last!.0 == .play && states.last!.1 && !states.last!.2)
        precondition(controller.handleInlineKey(event(126,in:source)) && abs(player.volume - 0.2) < 0.001)
        try captureControls("local-audio")

        var cancelledAcks = [(Bool,Bool,Bool,Double)]()
        var cleanupOrder = [String]()
        let stateCount = states.count
        precondition(controller.scriptedPlay { cancelledAcks.append(($0,$1,$2,$3)); cleanupOrder.append("ack") })
        precondition(controller.handleInlineKey(event(53,in:source)))
        precondition(cancelledAcks.count == 1 && !cancelledAcks[0].0 && !cancelledAcks[0].1 && cancelledAcks[0].2)
        precondition(states.count == stateCount && cleanupOrder == ["ack"])
        RunLoop.current.run(until:Date().addingTimeInterval(0.3))
        precondition(cancelledAcks.count == 1)
        precondition(!controller.isInline && !fm.fileExists(atPath:audioFile.path))
        print("PASS local AAC script and native play, pause, seek, terminal ack and close")
    }
}
#endif
