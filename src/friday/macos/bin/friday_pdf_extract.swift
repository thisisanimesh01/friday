import Foundation
import PDFKit
import CoreGraphics
import ImageIO

struct PageInfo: Codable {
    let page_number: Int
    let text: String
    let has_native_text: Bool
    let width: Double
    let height: Double
    let rendered_image_path: String?
}

struct PDFExtractResult: Codable {
    let status: String
    let page_count: Int
    let pages: [PageInfo]
    let total_native_text_length: Int
    let error: String?
}

func emitError(_ msg: String) -> Never {
    let err = PDFExtractResult(status: "error", page_count: 0, pages: [], total_native_text_length: 0, error: msg)
    if let d = try? JSONEncoder().encode(err), let s = String(data: d, encoding: .utf8) {
        print(s)
    }
    exit(1)
}

guard CommandLine.arguments.count == 4,
      let pageLimit = Int(CommandLine.arguments[3]),
      (1...50).contains(pageLimit) else {
    emitError("invalid_arguments")
}

let pdfPath = CommandLine.arguments[1]
let renderOutDir = CommandLine.arguments[2]

let url = URL(fileURLWithPath: pdfPath)
guard let doc = PDFDocument(url: url) else {
    emitError("cannot_open_pdf")
}

let count = doc.pageCount
guard count > 0 && count <= pageLimit else {
    emitError("unsupported_pdf_page_count")
}

var pages: [PageInfo] = []
var totalLen = 0
var renderedCount = 0

for i in 0..<count {
    guard let page = doc.page(at: i) else { continue }
    let bounds = page.bounds(for: .mediaBox)
    let w = Double(bounds.width)
    let h = Double(bounds.height)
    guard w.isFinite && h.isFinite && w > 0 && h > 0 && w <= 4096 && h <= 4096 else {
        emitError("unsupported_pdf_page_dimensions")
    }
    let text = (page.string ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    let hasText = !text.isEmpty
    totalLen += text.utf8.count
    guard totalLen <= 1_000_000 else { emitError("pdf_text_limit") }

    var renderedPath: String? = nil
    if !hasText {
        guard renderedCount < 8 else { emitError("pdf_render_page_limit") }
        renderedCount += 1
        let outImg = "\(renderOutDir)/page-\(i + 1).png"
        let scale = min(2.0, 2000 / max(w, h))
        let pxW = Int(w * scale)
        let pxH = Int(h * scale)

        if pxW > 0 && pxH > 0 {
            let colorSpace = CGColorSpaceCreateDeviceRGB()
            if let ctx = CGContext(data: nil, width: pxW, height: pxH, bitsPerComponent: 8, bytesPerRow: pxW * 4, space: colorSpace, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) {
                ctx.setFillColor(CGColor(red: 1.0, green: 1.0, blue: 1.0, alpha: 1.0))
                ctx.fill(CGRect(x: 0, y: 0, width: pxW, height: pxH))
                ctx.saveGState()
                ctx.scaleBy(x: scale, y: scale)
                page.draw(with: .mediaBox, to: ctx)
                ctx.restoreGState()

                if let img = ctx.makeImage() {
                    let outUrl = URL(fileURLWithPath: outImg) as CFURL
                    if let dest = CGImageDestinationCreateWithURL(outUrl, "public.png" as CFString, 1, nil) {
                        CGImageDestinationAddImage(dest, img, nil)
                        if CGImageDestinationFinalize(dest) {
                            renderedPath = outImg
                        }
                    }
                }
            }
        }
    }

    if !hasText && renderedPath == nil { emitError("pdf_render_failed") }

    pages.append(PageInfo(
        page_number: i + 1,
        text: text,
        has_native_text: hasText,
        width: w,
        height: h,
        rendered_image_path: renderedPath
    ))
}

let result = PDFExtractResult(
    status: "success",
    page_count: count,
    pages: pages,
    total_native_text_length: totalLen,
    error: nil
)

let encoder = JSONEncoder()
encoder.outputFormatting = .prettyPrinted
if let d = try? encoder.encode(result), let s = String(data: d, encoding: .utf8) {
    print(s)
}
