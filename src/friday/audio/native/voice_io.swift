import AVFoundation
import AudioToolbox
import CoreAudio
import Foundation

// Framed binary protocol over stdin/stdout (little-endian):
//   Helper -> Python:
//     0x01 READY         uint32 json_len + utf8 json
//     0x02 MIC_FRAME     float64 capture_age_s + float64 adc_time_s + uint32 pcm_len + int16 mono 16kHz pcm
//     0x03 PLAY_STARTED  uint64 playback_id + float64 render_time_s
//     0x04 PLAY_FINISHED uint64 playback_id + uint8 cancelled
//     0x05 ERROR         uint32 msg_len + utf8 message
//     0x06 STOPPED       uint32 len(0)
//   Python -> Helper:
//     0x10 PLAY          uint64 playback_id + uint32 sample_rate + uint32 pcm_len + float32 mono pcm
//     0x11 CANCEL        uint64 playback_id
//     0x12 QUIT          uint32 len(0)

private enum OutTag: UInt8 {
    case ready = 0x01
    case micFrame = 0x02
    case playStarted = 0x03
    case playFinished = 0x04
    case error = 0x05
    case stopped = 0x06
}

private enum InTag: UInt8 {
    case play = 0x10
    case cancel = 0x11
    case quit = 0x12
}

private let targetSampleRate: Double = 16000.0
private let targetFrameSamples: Int = 320 // 20 ms at 16 kHz
private let targetFrameBytes: Int = targetFrameSamples * 2

private final class ProtocolWriter: @unchecked Sendable {
    private let lock = NSLock()
    private let stdout = FileHandle.standardOutput

    private func writeLocked(_ data: Data) {
        lock.lock()
        defer { lock.unlock() }
        do {
            try stdout.write(contentsOf: data)
        } catch {
            // Pipe closed; caller will tear down on EOF.
        }
    }

    func sendReady(_ json: String) {
        let payload = Data(json.utf8)
        var data = Data(capacity: 5 + payload.count)
        data.append(OutTag.ready.rawValue)
        var length = UInt32(payload.count).littleEndian
        data.append(Data(bytes: &length, count: 4))
        data.append(payload)
        writeLocked(data)
    }

    func sendError(_ message: String) {
        let payload = Data(message.utf8)
        var data = Data(capacity: 5 + payload.count)
        data.append(OutTag.error.rawValue)
        var length = UInt32(payload.count).littleEndian
        data.append(Data(bytes: &length, count: 4))
        data.append(payload)
        writeLocked(data)
    }

    func sendStopped() {
        var data = Data(capacity: 5)
        data.append(OutTag.stopped.rawValue)
        var length: UInt32 = 0
        data.append(Data(bytes: &length, count: 4))
        writeLocked(data)
    }

    func sendMicFrame(captureAge: Double, adcTime: Double, pcmBytes: Data) {
        var data = Data(capacity: 1 + 8 + 8 + 4 + pcmBytes.count)
        data.append(OutTag.micFrame.rawValue)
        var age = captureAge.bitPattern.littleEndian
        var adc = adcTime.bitPattern.littleEndian
        var length = UInt32(pcmBytes.count).littleEndian
        data.append(Data(bytes: &age, count: 8))
        data.append(Data(bytes: &adc, count: 8))
        data.append(Data(bytes: &length, count: 4))
        data.append(pcmBytes)
        writeLocked(data)
    }

    func sendPlayStarted(playbackId: UInt64, renderTime: Double) {
        var data = Data(capacity: 1 + 8 + 8)
        data.append(OutTag.playStarted.rawValue)
        var id = playbackId.littleEndian
        var ts = renderTime.bitPattern.littleEndian
        data.append(Data(bytes: &id, count: 8))
        data.append(Data(bytes: &ts, count: 8))
        writeLocked(data)
    }

    func sendPlayFinished(playbackId: UInt64, cancelled: Bool) {
        var data = Data(capacity: 1 + 8 + 1)
        data.append(OutTag.playFinished.rawValue)
        var id = playbackId.littleEndian
        let flag: UInt8 = cancelled ? 1 : 0
        data.append(Data(bytes: &id, count: 8))
        data.append(flag)
        writeLocked(data)
    }
}

private final class NativeVoiceController: @unchecked Sendable {
    private let writer = ProtocolWriter()
    private let engine = AVAudioEngine()
    private let player = AVAudioPlayerNode()
    private let stateLock = NSLock()

    private var activePlaybackId: UInt64 = 0
    private var cancelledId: UInt64 = 0
    private var renderedId: UInt64 = 0
    private let firstInput = DispatchSemaphore(value: 0)
    private var receivedInput = false
    private(set) var stage = "permission"
    private var tapped = false
    private var renderTapped = false
    private var stopped = false
    private var playerFormat: AVAudioFormat?
    private var accumulator = Data()
    private var lastAdcTime: Double = 0.0
    private var configObserver: NSObjectProtocol?

    private let outputFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: targetSampleRate,
        channels: 1,
        interleaved: true
    )!

    private(set) var formats = ""

    // Never export device IDs, process IDs, or device names.
    private func route(_ node: AVAudioIONode) -> (AudioDeviceID, Int) {
        var device = AudioDeviceID(0)
        var size = UInt32(MemoryLayout<AudioDeviceID>.size)
        guard let unit = node.audioUnit,
              AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
                                   kAudioUnitScope_Global, 0, &device, &size) == noErr,
              device != 0 else { return (0, -1) }
        var address = AudioObjectPropertyAddress(mSelector: kAudioDevicePropertyHogMode,
                                                  mScope: kAudioObjectPropertyScopeGlobal,
                                                  mElement: 0)
        var owner = pid_t(-1)
        size = UInt32(MemoryLayout<pid_t>.size)
        guard AudioObjectGetPropertyData(device, &address, 0, nil, &size, &owner) == noErr
        else { return (device, -1) }
        return (device, owner == -1 ? 0 : 1)
    }

    func start(probe: String? = nil) throws {
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            let decided = DispatchSemaphore(value: 0)
            AVCaptureDevice.requestAccess(for: .audio) { _ in decided.signal() }
            guard decided.wait(timeout: .now() + 30) == .success else {
                throw NSError(domain: "FridayNativeVoice", code: 10)
            }
        }
        guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            throw NSError(domain: "FridayNativeVoice", code: 11)
        }
        stage = "hardware"
        func valid(_ format: AVAudioFormat) -> Bool {
            format.sampleRate.isFinite && format.sampleRate > 0 && format.channelCount > 0
        }
        guard valid(engine.inputNode.inputFormat(forBus: 0)),
              valid(engine.outputNode.outputFormat(forBus: 0)) else {
            throw NSError(domain: "FridayNativeVoice", code: 12)
        }

        // Changing I/O mode can replace both nodes and their negotiated formats.
        stage = "enable_vp"
        let processing = probe != "basic"
        if processing { try engine.inputNode.setVoiceProcessingEnabled(true) }
        let inputNode = engine.inputNode
        let outputNode = engine.outputNode
        stage = "vp_formats"
        if processing {
            guard inputNode.isVoiceProcessingEnabled, outputNode.isVoiceProcessingEnabled else {
                throw NSError(domain: "FridayNativeVoice", code: 13)
            }
            inputNode.isVoiceProcessingBypassed = false
        }
        // Let AVAudioEngine establish its hardware-tracking mixer connection first.
        let mixer = engine.mainMixerNode
        let render = mixer.outputFormat(forBus: 0)
        let inputFormat = inputNode.outputFormat(forBus: 0)
        let outputHwFormat = outputNode.outputFormat(forBus: 0)
        let hardware = inputNode.inputFormat(forBus: 0)
        guard [hardware, inputFormat, outputHwFormat, render,
               outputNode.inputFormat(forBus: 0)].allSatisfy(valid) else {
            throw NSError(domain: "FridayNativeVoice", code: 13)
        }
        if probe != nil {
            let (mic, micHog) = route(inputNode)
            let (speaker, speakerHog) = route(outputNode)
            let same = mic == 0 || speaker == 0 ? -1 : (mic == speaker ? 1 : 0)
            func pair(_ f: AVAudioFormat) -> String { "\(Int(f.sampleRate))x\(f.channelCount)" }
            formats = " mic=\(pair(hardware)) tap=\(pair(inputFormat)) mixer=\(pair(render)) out=\(pair(outputHwFormat)) same=\(same) in_hog=\(micHog) out_hog=\(speakerHog)"
            stage = "install_taps"
            let signal = firstInput
            inputNode.installTap(onBus: 0, bufferSize: 512, format: nil) { buffer, _ in
                if buffer.frameLength > 0 { signal.signal() }
            }
            tapped = true
            stage = "engine_start"
            try engine.start()
            stage = "first_input"
            guard signal.wait(timeout: .now() + 3) == .success, engine.isRunning,
                  !processing || (inputNode.isVoiceProcessingEnabled && outputNode.isVoiceProcessingEnabled
                                  && !inputNode.isVoiceProcessingBypassed) else {
                throw NSError(domain: "FridayNativeVoice", code: 14)
            }
            return
        }
        engine.attach(player)

        if #available(macOS 14.0, *) {
            var ducking = AVAudioVoiceProcessingOtherAudioDuckingConfiguration()
            ducking.enableAdvancedDucking = false
            ducking.duckingLevel = .min
            inputNode.voiceProcessingOtherAudioDuckingConfiguration = ducking
        }

        stage = "connect_player"
        // Convert source PCM in play(), keeping the render tap at the mixer rate.
        guard let initialPlayerFormat = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: render.sampleRate,
            channels: 1,
            interleaved: false
        ) else {
            throw NSError(domain: "FridayNativeVoice", code: 1, userInfo: [
                NSLocalizedDescriptionKey: "Failed to create initial player format"
            ])
        }
        playerFormat = initialPlayerFormat
        engine.connect(player, to: mixer, format: initialPlayerFormat)

        stage = "converter"
        guard let converter = AVAudioConverter(from: inputFormat, to: outputFormat) else {
            throw NSError(domain: "FridayNativeVoice", code: 2, userInfo: [
                NSLocalizedDescriptionKey: "Failed to create AVAudioConverter for input format"
            ])
        }

        stage = "install_taps"
        let tapBufferSize: AVAudioFrameCount = 512
        inputNode.installTap(onBus: 0, bufferSize: tapBufferSize, format: nil) { [weak self] buffer, when in
            self?.handleInputBuffer(buffer, when: when, converter: converter)
        }

        tapped = true
        // Report the first non-silent rendered player buffer, never a schedule request.
        player.installTap(onBus: 0, bufferSize: 512, format: nil) { [weak self] buffer, when in
            guard let self, let channel = buffer.floatChannelData?[0],
                  (0..<Int(buffer.frameLength)).contains(where: { channel[$0] != 0 }) else { return }
            self.stateLock.lock()
            let id = self.activePlaybackId
            let notify = id != 0 && id != self.renderedId && self.cancelledId != id
            if notify { self.renderedId = id }
            self.stateLock.unlock()
            if notify {
                let host = when.isHostTimeValid ? when.hostTime : mach_absolute_time()
                self.writer.sendPlayStarted(playbackId: id, renderTime: AVAudioTime.seconds(forHostTime: host))
            }
        }
        renderTapped = true
        stage = "prepare"
        engine.prepare()
        stage = "engine_start"
        try engine.start()
        stage = "first_input"
        guard firstInput.wait(timeout: .now() + 3) == .success, engine.isRunning,
              inputNode.isVoiceProcessingEnabled, outputNode.isVoiceProcessingEnabled,
              !inputNode.isVoiceProcessingBypassed else {
            throw NSError(domain: "FridayNativeVoice", code: 14)
        }
        configObserver = NotificationCenter.default.addObserver(
            forName: .AVAudioEngineConfigurationChange,
            object: engine,
            queue: nil
        ) { [weak self] _ in
            self?.writer.sendError("Audio device configuration changed")
        }


        let meta = """
        {"backend":"avaudioengine_vp","voice_processing":\(inputNode.isVoiceProcessingEnabled),"input_sample_rate":\(inputFormat.sampleRate),"output_sample_rate":\(outputHwFormat.sampleRate),"input_channels":\(inputFormat.channelCount)}
        """
        writer.sendReady(meta)
    }

    private func handleInputBuffer(_ buffer: AVAudioPCMBuffer, when: AVAudioTime, converter: AVAudioConverter) {
        let ratio = targetSampleRate / buffer.format.sampleRate
        let maxOutFrames = AVAudioFrameCount(Double(buffer.frameLength) * ratio + 64.0)
        guard let outBuffer = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: maxOutFrames) else {
            return
        }

        var error: NSError?
        var consumed = false
        let status = converter.convert(to: outBuffer, error: &error) { _, outStatus in
            if consumed {
                outStatus.pointee = .noDataNow
                return nil
            }
            consumed = true
            outStatus.pointee = .haveData
            return buffer
        }

        guard status != .error, error == nil, outBuffer.frameLength > 0,
              let int16Ptr = outBuffer.int16ChannelData?[0] else {
            return
        }

        let nowSec = AVAudioTime.seconds(forHostTime: mach_absolute_time())
        let adcSec: Double
        if when.isHostTimeValid {
            adcSec = AVAudioTime.seconds(forHostTime: when.hostTime)
        } else {
            adcSec = nowSec
        }

        let byteCount = Int(outBuffer.frameLength) * 2
        let chunk = Data(bytes: int16Ptr, count: byteCount)

        var framesToSend: [(Double, Double, Data)] = []
        stateLock.lock()
        if stopped {
            stateLock.unlock()
            return
        }
        let start = adcSec - Double(accumulator.count / 2) / targetSampleRate
        var cursor = start
        accumulator.append(chunk)
        while accumulator.count >= targetFrameBytes {
            let frameData = accumulator.prefix(targetFrameBytes)
            accumulator.removeFirst(targetFrameBytes)
            if cursor > lastAdcTime {
                lastAdcTime = cursor
                framesToSend.append((max(0, nowSec - cursor), cursor, Data(frameData)))
            }
            cursor += Double(targetFrameSamples) / targetSampleRate
        }
        if !receivedInput && !framesToSend.isEmpty {
            receivedInput = true
            firstInput.signal()
        }
        stateLock.unlock()

        for (age, ts, data) in framesToSend {
            writer.sendMicFrame(captureAge: age, adcTime: ts, pcmBytes: data)
        }
    }

    func play(playbackId: UInt64, sampleRate: UInt32, pcmBytes: Data) {
        let sampleCount = pcmBytes.count / 4
        guard sampleCount > 0 else {
            writer.sendPlayFinished(playbackId: playbackId, cancelled: false)
            return
        }

        let requestedRate = Double(sampleRate)
        guard let fmt = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: requestedRate,
            channels: 1,
            interleaved: false
        ), let buffer = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(sampleCount)),
              let channelData = buffer.floatChannelData?[0] else {
            writer.sendError("Failed to allocate playback buffer")
            writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
            return
        }

        pcmBytes.withUnsafeBytes { raw in
            guard let base = raw.baseAddress?.assumingMemoryBound(to: Float.self) else { return }
            channelData.update(from: base, count: sampleCount)
        }
        buffer.frameLength = AVAudioFrameCount(sampleCount)

        let bufferToSchedule: AVAudioPCMBuffer
        if let pf = playerFormat, pf.sampleRate != requestedRate {
            guard let conv = AVAudioConverter(from: fmt, to: pf) else {
                writer.sendError("Playback converter unavailable")
                writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
                return
            }
            let ratio = pf.sampleRate / requestedRate
            let outCap = AVAudioFrameCount(Double(sampleCount) * ratio + 64.0)
            guard let converted = AVAudioPCMBuffer(pcmFormat: pf, frameCapacity: outCap) else {
                writer.sendError("Failed to allocate resampled playback buffer")
                writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
                return
            }
            var convErr: NSError?
            var consumed = false
            conv.convert(to: converted, error: &convErr) { _, outStatus in
                if consumed {
                    outStatus.pointee = .endOfStream
                    return nil
                }
                consumed = true
                outStatus.pointee = .haveData
                return buffer
            }
            if convErr != nil || converted.frameLength == 0 {
                writer.sendError("Playback resample failed")
                writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
                return
            }
            bufferToSchedule = converted
        } else {
            bufferToSchedule = buffer
        }

        stateLock.lock()
        activePlaybackId = playbackId
        cancelledId = 0
        stateLock.unlock()

        if !player.isPlaying {
            player.play()
        }


        player.scheduleBuffer(bufferToSchedule, completionCallbackType: .dataPlayedBack) { [weak self] _ in
            guard let self else { return }
            self.finishPlaybackOnce(playbackId: playbackId, cancelled: false)
        }
    }

    private func finishPlaybackOnce(playbackId: UInt64, cancelled: Bool) {
        stateLock.lock()
        guard activePlaybackId == playbackId else {
            stateLock.unlock()
            return
        }
        let wasCancelled = cancelled || cancelledId == playbackId
        activePlaybackId = 0
        stateLock.unlock()
        writer.sendPlayFinished(playbackId: playbackId, cancelled: wasCancelled)
    }

    func cancel(playbackId: UInt64) {
        stateLock.lock()
        let target = playbackId != 0 ? playbackId : activePlaybackId
        guard target != 0 && target == activePlaybackId else {
            stateLock.unlock()
            return
        }
        cancelledId = target
        stateLock.unlock()

        // Stop scheduled player buffers immediately while keeping the AVAudioEngine
        // running so Voice Processing AEC maintains filter lock.
        player.stop()
        if engine.isRunning {
            player.play()
        }
        if target != 0 {
            finishPlaybackOnce(playbackId: target, cancelled: true)
        }
    }

    func stop(report: Bool = true) {
        stateLock.lock()
        if stopped {
            stateLock.unlock()
            return
        }
        stopped = true
        stateLock.unlock()

        if let observer = configObserver {
            NotificationCenter.default.removeObserver(observer)
            configObserver = nil
        }
        if tapped { engine.inputNode.removeTap(onBus: 0) }
        if renderTapped { player.removeTap(onBus: 0) }
        if player.isPlaying { player.stop() }
        engine.stop()
        if report { writer.sendStopped() }
    }
}

private func readExact(_ count: Int, from handle: FileHandle) -> Data? {
    var buffer = Data(capacity: count)
    while buffer.count < count {
        do {
            guard let chunk = try handle.read(upToCount: count - buffer.count), !chunk.isEmpty else {
                return nil
            }
            buffer.append(chunk)
        } catch {
            return nil
        }
    }
    return buffer
}

private func readUInt32LE(_ data: Data, offset: Int = 0) -> UInt32 {
    return data.subdata(in: offset..<(offset + 4)).withUnsafeBytes {
        UInt32(littleEndian: $0.load(as: UInt32.self))
    }
}

private func readUInt64LE(_ data: Data, offset: Int = 0) -> UInt64 {
    return data.subdata(in: offset..<(offset + 8)).withUnsafeBytes {
        UInt64(littleEndian: $0.load(as: UInt64.self))
    }
}

if CommandLine.arguments.contains("--version") {
    print("friday-voice-io avaudioengine_vp protocol=1")
    exit(0)
}

if ProcessInfo.processInfo.environment["FRIDAY_TEST_MODE"] == "1" {
    exit(2)
}

// Initialization only. Never start a second device stream or fall back silently.
private func directProbe() -> OSStatus {
    var desc = AudioComponentDescription(componentType: kAudioUnitType_Output,
        componentSubType: kAudioUnitSubType_VoiceProcessingIO,
        componentManufacturer: kAudioUnitManufacturer_Apple, componentFlags: 0, componentFlagsMask: 0)
    guard let component = AudioComponentFindNext(nil, &desc) else { return kAudio_ParamError }
    var instance: AudioUnit?
    let created = AudioComponentInstanceNew(component, &instance)
    guard created == noErr, let unit = instance else { return created }
    defer { AudioComponentInstanceDispose(unit) }
    var enabled: UInt32 = 1
    let status = AudioUnitSetProperty(unit, kAudioOutputUnitProperty_EnableIO,
                                      kAudioUnitScope_Input, 1, &enabled, 4)
    guard status == noErr else { return status }
    let result = AudioUnitInitialize(unit)
    if result == noErr { AudioUnitUninitialize(unit) }
    return result
}

if CommandLine.arguments.contains("--probe-direct") {
    guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else { exit(2) }
    let code = directProbe()
    print("stage=direct_init code=\(code)")
    exit(code == noErr ? 0 : 1)
}

private let controller = NativeVoiceController()
if let probe = ["basic", "vp"].first(where: { CommandLine.arguments.contains("--probe-" + $0) }) {
    do {
        try controller.start(probe: probe)
        controller.stop(report: false)
        print("stage=ready code=0" + controller.formats)
        exit(0)
    } catch {
        controller.stop(report: false)
        print("stage=\(controller.stage) code=\((error as NSError).code)" + controller.formats)
        exit(1)
    }
}
do {
    try controller.start()
} catch {
    ProtocolWriter().sendError("stage=\(controller.stage) code=\((error as NSError).code)")
    controller.stop()
    exit(1)
}

let stdin = FileHandle.standardInput
while let tagData = readExact(1, from: stdin) {
    let tag = tagData[0]
    if tag == InTag.play.rawValue {
        guard let header = readExact(16, from: stdin) else { break }
        let playbackId = readUInt64LE(header, offset: 0)
        let sampleRate = readUInt32LE(header, offset: 8)
        let pcmLen = Int(readUInt32LE(header, offset: 12))
        guard let pcm = readExact(pcmLen, from: stdin) else { break }
        controller.play(playbackId: playbackId, sampleRate: sampleRate, pcmBytes: pcm)
    } else if tag == InTag.cancel.rawValue {
        guard let payload = readExact(8, from: stdin) else { break }
        let playbackId = readUInt64LE(payload, offset: 0)
        controller.cancel(playbackId: playbackId)
    } else if tag == InTag.quit.rawValue {
        _ = readExact(4, from: stdin)
        break
    } else {
        break
    }
}

controller.stop()
