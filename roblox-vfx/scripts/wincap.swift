// wincap: record one macOS window at native (Retina) resolution with ScreenCaptureKit.
//
//   swiftc -O wincap.swift -o wincap
//   ./wincap --list [filter]                 list on-screen windows: id, app, size, title
//   ./wincap <windowID> <seconds> <out.mov>  record that window for <seconds>
//   ./wincap --help
//
// Why this instead of a screen recorder: it captures only the window you name, without the
// cursor, at the window's real pixel size (point size times the display scale), and it keeps
// recording while other windows cover it. Frames are requested at up to 60 per second; only
// complete frames are written, so the file can have fewer frames than seconds times 60 when
// the app renders slower. Retime the result with retime.py.
//
// Needs macOS 13 or later and the Screen Recording permission for the app that runs it
// (System Settings, Privacy and Security, Screen Recording). Output: H.264 .mov, 120 Mbit/s.
import AppKit
import AVFoundation
import CoreMedia
import Foundation
import ScreenCaptureKit

let usage = """
usage: wincap --list [filter]
       wincap <windowID> <seconds> <out.mov>
       wincap --help
Records one window at native resolution, no cursor, up to 60 fps, H.264 .mov.
"""

final class Recorder: NSObject, SCStreamOutput {
    let writer: AVAssetWriter
    let input: AVAssetWriterInput
    var started = false
    var frames = 0
    let lock = NSLock()

    func snapshot() -> (frames: Int, started: Bool) {
        lock.lock(); defer { lock.unlock() }
        return (frames, started)
    }

    init(url: URL, width: Int, height: Int) throws {
        try? FileManager.default.removeItem(at: url)
        writer = try AVAssetWriter(outputURL: url, fileType: .mov)
        input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.h264,
            AVVideoWidthKey: width,
            AVVideoHeightKey: height,
            AVVideoCompressionPropertiesKey: [AVVideoAverageBitRateKey: 120_000_000],
        ])
        input.expectsMediaDataInRealTime = true
        writer.add(input)
        super.init()
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sb: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, sb.isValid else { return }
        // keep only complete frames (idle, blank and suspended frames carry no new picture)
        guard let atts = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: false) as? [[SCStreamFrameInfo: Any]],
              let raw = atts.first?[.status] as? Int, let status = SCFrameStatus(rawValue: raw), status == .complete else { return }
        lock.lock(); defer { lock.unlock() }
        if !started {
            writer.startWriting()
            writer.startSession(atSourceTime: CMSampleBufferGetPresentationTimeStamp(sb))
            started = true
        }
        if input.isReadyForMoreMediaData, input.append(sb) { frames += 1 }
    }
}

func run() async -> Int32 {
    let args = Array(CommandLine.arguments.dropFirst())
    if args.isEmpty || args[0] == "--help" || args[0] == "-h" {
        print(usage); return args.isEmpty ? 2 : 0
    }
    let content: SCShareableContent
    do { content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true) } catch {
        FileHandle.standardError.write("cannot list windows (Screen Recording permission?): \(error)\n".data(using: .utf8)!)
        return 1
    }
    if args[0] == "--list" {
        let f = args.count > 1 ? args[1].lowercased() : ""
        for w in content.windows {
            let app = w.owningApplication?.applicationName ?? "?"
            let title = w.title ?? ""
            if f.isEmpty || app.lowercased().contains(f) || title.lowercased().contains(f) {
                print("\(w.windowID)\t\(app)\t\(Int(w.frame.width))x\(Int(w.frame.height))\t\(title)")
            }
        }
        return 0
    }
    guard args.count == 3, let wid = UInt32(args[0]), let secs = Double(args[1]) else {
        print(usage); return 2
    }
    guard let win = content.windows.first(where: { $0.windowID == wid }) else {
        FileHandle.standardError.write("no on-screen window with id \(wid); run wincap --list\n".data(using: .utf8)!)
        return 1
    }
    let filter = SCContentFilter(desktopIndependentWindow: win)
    let scale = CGFloat(filter.pointPixelScale)
    let w = Int(filter.contentRect.width * scale) / 2 * 2
    let h = Int(filter.contentRect.height * scale) / 2 * 2
    let cfg = SCStreamConfiguration()
    cfg.width = w
    cfg.height = h
    cfg.showsCursor = false
    cfg.minimumFrameInterval = CMTime(value: 1, timescale: 60)
    cfg.queueDepth = 8
    cfg.pixelFormat = kCVPixelFormatType_32BGRA
    do {
        let rec = try Recorder(url: URL(fileURLWithPath: args[2]), width: w, height: h)
        let stream = SCStream(filter: filter, configuration: cfg, delegate: nil)
        try stream.addStreamOutput(rec, type: .screen, sampleHandlerQueue: DispatchQueue(label: "wincap"))
        try await stream.startCapture()
        try await Task.sleep(nanoseconds: UInt64(secs * 1_000_000_000))
        try await stream.stopCapture()
        let (got, started) = rec.snapshot()
        guard started else {
            FileHandle.standardError.write("no complete frames arrived (is the window visible on a display?)\n".data(using: .utf8)!)
            return 1
        }
        rec.input.markAsFinished()
        await rec.writer.finishWriting()
        print("{\"window\": \(wid), \"size\": \"\(w)x\(h)\", \"seconds\": \(secs), \"frames\": \(got), \"out\": \"\(args[2])\"}")
        return rec.writer.status == .completed ? 0 : 1
    } catch {
        FileHandle.standardError.write("capture failed: \(error)\n".data(using: .utf8)!)
        return 1
    }
}

_ = NSApplication.shared  // starts the window-server connection that ScreenCaptureKit needs from a command-line tool
let sem = DispatchSemaphore(value: 0)
var code: Int32 = 0
Task { code = await run(); sem.signal() }
sem.wait()
exit(code)
