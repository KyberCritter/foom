// Copyright (c) 2026 Scott Ratchford. MIT; see LICENSE.
import Foundation
import CoreText
import CoreGraphics

guard (CommandLine.arguments.count == 2 || CommandLine.arguments.count == 4),
      let provider = CGDataProvider(filename: CommandLine.arguments[1]),
      let graphicsFont = CGFont(provider) else { fatalError("font path") }
let font = CTFontCreateWithGraphicsFont(graphicsFont, 512, nil, nil)
let width = 540, height = 280
func render(_ text: String) -> [UInt8] {
    var pixels = [UInt8](repeating: 0, count: width * height * 4)
    pixels.withUnsafeMutableBytes { raw in
        let ctx = CGContext(data: raw.baseAddress, width: width, height: height,
                            bitsPerComponent: 8, bytesPerRow: width * 4,
                            space: CGColorSpaceCreateDeviceRGB(),
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
        ctx.setFillColor(CGColor(gray: 1, alpha: 1))
        ctx.textPosition = CGPoint(x: 5, y: 5)
        let attr = NSAttributedString(string: text, attributes: [NSAttributedString.Key(kCTFontAttributeName as String): font])
        CTLineDraw(CTLineCreateWithAttributedString(attr), ctx)
    }
    return pixels
}
let first = CommandLine.arguments.count == 4 ? CommandLine.arguments[2] : "^w"
let second = CommandLine.arguments.count == 4 ? CommandLine.arguments[3] : "^w.."
let a = render(first), b = render(second)
var nonzeroA = 0, nonzeroB = 0, different = 0
var colors = Set<UInt32>()
for i in stride(from: 0, to: a.count, by: 4) {
    if a[i+3] != 0 { nonzeroA += 1 }
    if b[i+3] != 0 { nonzeroB += 1 }
    if a[i..<i+4] != b[i..<i+4] { different += 1 }
    if b[i+3] != 0 {
        colors.insert(UInt32(b[i]) << 24 | UInt32(b[i+1]) << 16 | UInt32(b[i+2]) << 8 | UInt32(b[i+3]))
    }
}
print("CoreText bitmap \(first)_nontransparent=\(nonzeroA) \(second)_nontransparent=\(nonzeroB) differing_pixels=\(different) \(second)_colors=\(colors.count)")
if nonzeroA == 0 || nonzeroB == 0 || different == 0 { exit(1) }
