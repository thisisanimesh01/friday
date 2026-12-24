import AVFoundation
import AudioToolbox
import CoreAudio
import Foundation
import os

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
private let directInputBus: AudioUnitElement = 1
private let directOutputBus: AudioUnitElement = 0
private let maxSliceFrames: UInt32 = 4096
private let inputRingCapacity: Int = 48000 * 2 // 2s at 48 kHz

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

private func isValidASBD(_ asbd: AudioStreamBasicDescription) -> Bool {
    return asbd.mSampleRate.isFinite && asbd.mSampleRate > 0 && asbd.mChannelsPerFrame > 0
}

private func formatPair(_ asbd: AudioStreamBasicDescription) -> String {
    return "\(Int(asbd.mSampleRate))x\(asbd.mChannelsPerFrame)"
}

private func requestAudioPermissionIfNeeded() throws {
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
}

// Never export device IDs, process IDs, or device names.
private func hogStatus(unit: AudioUnit) -> (AudioDeviceID, Int) {
    var device = AudioDeviceID(0)
    var size = UInt32(MemoryLayout<AudioDeviceID>.size)
    guard AudioUnitGetProperty(unit, kAudioOutputUnitProperty_CurrentDevice,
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

// MARK: - Direct CoreAudio Voice Processing I/O Backend

private final class DirectVoiceIOController: @unchecked Sendable {
    private let writer = ProtocolWriter()
    private let ioQueue = DispatchQueue(label: "friday.vpio.worker", qos: .userInteractive)
    private let firstInput = DispatchSemaphore(value: 0)

    // Real-time lock protecting ring buffer and active playback slice.
    // Never perform allocations, Objective-C calls, or blocking I/O while held.
    private var rtLock = os_unfair_lock()
    private var stopped = false
    private var probeOnly = false

    // Audio unit & negotiated formats
    private var audioUnit: AudioUnit?
    private var streamSampleRate: Double = 48000.0
    private var inputClientFormat: AVAudioFormat?
    private var converter: AVAudioConverter?
    private var deviceListeners: [AudioObjectPropertySelector] = []
    private var currentDevice: AudioDeviceID = 0

    // Preallocated input scratch buffer for AudioUnitRender (real-time thread only)
    private let renderScratch: UnsafeMutablePointer<Float>
    // Preallocated lock-guarded ring buffer for echo-cancelled mic samples
    private let inputRing: UnsafeMutablePointer<Float>
    private let drainScratch = UnsafeMutablePointer<Float>.allocate(capacity: inputRingCapacity)
    private var ringRead: Int = 0
    private var ringWrite: Int = 0
    private var ringCount: Int = 0
    private var ringLastAdcSec: Double = 0.0
    private var drainScheduled: Bool = false

    // Worker-thread resampling accumulator (never touched by RT callbacks)
    private var accumulator = Data()
    private var lastAdcTime: Double = 0.0
    private var receivedInput = false

    // Playback state guarded by rtLock
    private var activePlaybackId: UInt64 = 0
    private var cancelledId: UInt64 = 0
    private var renderedId: UInt64 = 0
    private var playbackBuffer: UnsafeMutablePointer<Float>?
    private var playbackLength: Int = 0
    private var playbackOffset: Int = 0
    // Old playback buffers retired off-thread so RT callback never calls deallocate
    private let stateLock = NSLock()

    private let outputFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: targetSampleRate,
        channels: 1,
        interleaved: true
    )!

    private(set) var stage = "permission"
    private(set) var formats = ""

    init() {
        renderScratch = UnsafeMutablePointer<Float>.allocate(capacity: Int(maxSliceFrames))
        renderScratch.initialize(repeating: 0, count: Int(maxSliceFrames))
        inputRing = UnsafeMutablePointer<Float>.allocate(capacity: inputRingCapacity)
        inputRing.initialize(repeating: 0, count: inputRingCapacity)
    }

    deinit {
        stop(report: false)
        renderScratch.deallocate()
        inputRing.deallocate()
        drainScratch.deallocate()
        if let pb = playbackBuffer {
            pb.deallocate()
            playbackBuffer = nil
        }
    }

    private func throwStatus(_ status: OSStatus) throws -> Never {
        throw NSError(domain: "FridayNativeVoice", code: Int(status))
    }

    func start(probe: Bool = false) throws {
        probeOnly = probe
        stage = "permission"
        try requestAudioPermissionIfNeeded()

        stage = "direct_init"
        var desc = AudioComponentDescription(
            componentType: kAudioUnitType_Output,
            componentSubType: kAudioUnitSubType_VoiceProcessingIO,
            componentManufacturer: kAudioUnitManufacturer_Apple,
            componentFlags: 0,
            componentFlagsMask: 0
        )
        guard let component = AudioComponentFindNext(nil, &desc) else {
            try throwStatus(kAudio_ParamError)
        }
        var instance: AudioUnit?
        let created = AudioComponentInstanceNew(component, &instance)
        guard created == noErr, let unit = instance else {
            try throwStatus(created)
        }
        audioUnit = unit

        stage = "direct_enable_io"
        var enableFlag: UInt32 = 1
        var status = AudioUnitSetProperty(
            unit,
            kAudioOutputUnitProperty_EnableIO,
            kAudioUnitScope_Input,
            directInputBus,
            &enableFlag,
            UInt32(MemoryLayout<UInt32>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        status = AudioUnitSetProperty(
            unit,
            kAudioOutputUnitProperty_EnableIO,
            kAudioUnitScope_Output,
            directOutputBus,
            &enableFlag,
            UInt32(MemoryLayout<UInt32>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        // Ensure voice processing (AEC/NS) is active and not bypassed.
        stage = "direct_bypass"
        var bypass: UInt32 = 0
        status = AudioUnitSetProperty(
            unit,
            kAUVoiceIOProperty_BypassVoiceProcessing,
            kAudioUnitScope_Global,
            0,
            &bypass,
            UInt32(MemoryLayout<UInt32>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        var bypassVerify: UInt32 = 1
        var bypassSize = UInt32(MemoryLayout<UInt32>.size)
        status = AudioUnitGetProperty(
            unit,
            kAUVoiceIOProperty_BypassVoiceProcessing,
            kAudioUnitScope_Global,
            0,
            &bypassVerify,
            &bypassSize
        )
        guard status == noErr, bypassVerify == 0 else {
            try throwStatus(status == noErr ? kAudio_ParamError : status)
        }

        // Negotiate formats from hardware input & output scopes.
        stage = "direct_formats"
        var hwIn = AudioStreamBasicDescription()
        var hwOut = AudioStreamBasicDescription()
        var asbdSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let inStatus = AudioUnitGetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Input,
            directInputBus,
            &hwIn,
            &asbdSize
        )
        asbdSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let outStatus = AudioUnitGetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Output,
            directOutputBus,
            &hwOut,
            &asbdSize
        )

        if outStatus == noErr && isValidASBD(hwOut) {
            streamSampleRate = hwOut.mSampleRate
        } else if inStatus == noErr && isValidASBD(hwIn) {
            streamSampleRate = hwIn.mSampleRate
        } else {
            streamSampleRate = 48000.0
        }

        var clientASBD = AudioStreamBasicDescription(
            mSampleRate: streamSampleRate,
            mFormatID: kAudioFormatLinearPCM,
            mFormatFlags: kAudioFormatFlagIsFloat | kAudioFormatFlagIsPacked | kAudioFormatFlagIsNonInterleaved,
            mBytesPerPacket: 4,
            mFramesPerPacket: 1,
            mBytesPerFrame: 4,
            mChannelsPerFrame: 1,
            mBitsPerChannel: 32,
            mReserved: 0
        )

        status = AudioUnitSetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Output,
            directInputBus,
            &clientASBD,
            UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        status = AudioUnitSetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Input,
            directOutputBus,
            &clientASBD,
            UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        var maxFrames = maxSliceFrames
        status = AudioUnitSetProperty(
            unit,
            kAudioUnitProperty_MaximumFramesPerSlice,
            kAudioUnitScope_Global,
            0,
            &maxFrames,
            UInt32(MemoryLayout<UInt32>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        // Read back negotiated client formats to validate.
        var negotiatedIn = AudioStreamBasicDescription()
        asbdSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        status = AudioUnitGetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Output,
            directInputBus,
            &negotiatedIn,
            &asbdSize
        )
        guard status == noErr, isValidASBD(negotiatedIn) else {
            try throwStatus(status == noErr ? kAudio_ParamError : status)
        }

        var negotiatedOut = AudioStreamBasicDescription()
        asbdSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        status = AudioUnitGetProperty(
            unit,
            kAudioUnitProperty_StreamFormat,
            kAudioUnitScope_Input,
            directOutputBus,
            &negotiatedOut,
            &asbdSize
        )
        guard status == noErr, isValidASBD(negotiatedOut) else {
            try throwStatus(status == noErr ? kAudio_ParamError : status)
        }

        let (devId, hog) = hogStatus(unit: unit)
        currentDevice = devId
        let inPair = (inStatus == noErr && isValidASBD(hwIn)) ? formatPair(hwIn) : formatPair(negotiatedIn)
        let outPair = (outStatus == noErr && isValidASBD(hwOut)) ? formatPair(hwOut) : formatPair(negotiatedOut)
        formats = " mic=\(inPair) tap=\(formatPair(negotiatedIn)) mixer=\(formatPair(negotiatedOut)) out=\(outPair) same=1 in_hog=\(hog) out_hog=\(hog)"

        stage = "direct_converter"
        guard let inFmt = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: negotiatedIn.mSampleRate,
            channels: 1,
            interleaved: false
        ), let conv = AVAudioConverter(from: inFmt, to: outputFormat) else {
            throw NSError(domain: "FridayNativeVoice", code: 2)
        }
        inputClientFormat = inFmt
        converter = conv

        stage = "direct_callbacks"
        let selfPtr = Unmanaged.passUnretained(self).toOpaque()
        var inputCallback = AURenderCallbackStruct(
            inputProc: directInputRenderCallback,
            inputProcRefCon: selfPtr
        )
        status = AudioUnitSetProperty(
            unit,
            kAudioOutputUnitProperty_SetInputCallback,
            kAudioUnitScope_Global,
            directInputBus,
            &inputCallback,
            UInt32(MemoryLayout<AURenderCallbackStruct>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        var outputCallback = AURenderCallbackStruct(
            inputProc: directOutputRenderCallback,
            inputProcRefCon: selfPtr
        )
        status = AudioUnitSetProperty(
            unit,
            kAudioUnitProperty_SetRenderCallback,
            kAudioUnitScope_Input,
            directOutputBus,
            &outputCallback,
            UInt32(MemoryLayout<AURenderCallbackStruct>.size)
        )
        guard status == noErr else { try throwStatus(status) }

        stage = "direct_init"
        status = AudioUnitInitialize(unit)
        guard status == noErr else { try throwStatus(status) }

        stage = "direct_start"
        status = AudioOutputUnitStart(unit)
        guard status == noErr else { try throwStatus(status) }

        stage = "direct_input"
        guard firstInput.wait(timeout: .now() + 3) == .success else {
            throw NSError(domain: "FridayNativeVoice", code: 14)
        }

        // Re-check bypass flag after hardware stream is live.
        bypassVerify = 1
        bypassSize = UInt32(MemoryLayout<UInt32>.size)
        let postBypass = AudioUnitGetProperty(
            unit,
            kAUVoiceIOProperty_BypassVoiceProcessing,
            kAudioUnitScope_Global,
            0,
            &bypassVerify,
            &bypassSize
        )
        guard postBypass == noErr, bypassVerify == 0 else {
            throw NSError(domain: "FridayNativeVoice", code: 14)
        }

        if probe { return }

        installDeviceChangeListener()

        let meta = """
        {"backend":"voice_processing_io","voice_processing":true,"input_sample_rate":\(negotiatedIn.mSampleRate),"output_sample_rate":\(negotiatedOut.mSampleRate),"input_channels":\(negotiatedIn.mChannelsPerFrame)}
        """
        writer.sendReady(meta)
    }

    private func installDeviceChangeListener() {
        for selector in [kAudioHardwarePropertyDefaultInputDevice, kAudioHardwarePropertyDefaultOutputDevice] {
            var address = AudioObjectPropertyAddress(
                mSelector: selector,
                mScope: kAudioObjectPropertyScopeGlobal,
                mElement: kAudioObjectPropertyElementMain
            )
            let status = AudioObjectAddPropertyListener(
                AudioObjectID(kAudioObjectSystemObject), &address, deviceChangeListener,
                Unmanaged.passUnretained(self).toOpaque()
            )
            if status == noErr { deviceListeners.append(selector) }
        }
    }

    private func removeDeviceChangeListener() {
        for selector in deviceListeners {
            var address = AudioObjectPropertyAddress(
                mSelector: selector,
                mScope: kAudioObjectPropertyScopeGlobal,
                mElement: kAudioObjectPropertyElementMain
            )
            AudioObjectRemovePropertyListener(
                AudioObjectID(kAudioObjectSystemObject), &address, deviceChangeListener,
                Unmanaged.passUnretained(self).toOpaque()
            )
        }
        deviceListeners.removeAll()
    }

    fileprivate func handleDeviceChange() {
        os_unfair_lock_lock(&rtLock)
        let isStopped = stopped
        os_unfair_lock_unlock(&rtLock)
        if !isStopped {
            writer.sendError("Audio device configuration changed")
        }
    }

    fileprivate func handleInput(
        ioActionFlags: UnsafeMutablePointer<AudioUnitRenderActionFlags>,
        inTimeStamp: UnsafePointer<AudioTimeStamp>,
        inNumberFrames: UInt32
    ) -> OSStatus {
        guard let unit = audioUnit, inNumberFrames > 0, inNumberFrames <= maxSliceFrames else {
            return noErr
        }

        let count = Int(inNumberFrames)
        var bufferList = AudioBufferList(
            mNumberBuffers: 1,
            mBuffers: AudioBuffer(
                mNumberChannels: 1,
                mDataByteSize: inNumberFrames * 4,
                mData: renderScratch
            )
        )
        let status = AudioUnitRender(
            unit,
            ioActionFlags,
            inTimeStamp,
            directInputBus,
            inNumberFrames,
            &bufferList
        )
        guard status == noErr else { return status }

        let adcSec: Double
        if (inTimeStamp.pointee.mFlags.rawValue & AudioTimeStampFlags.hostTimeValid.rawValue) != 0 {
            adcSec = AVAudioTime.seconds(forHostTime: inTimeStamp.pointee.mHostTime)
        } else {
            adcSec = AVAudioTime.seconds(forHostTime: mach_absolute_time())
        }

        var shouldDispatch = false
        guard os_unfair_lock_trylock(&rtLock) else { return noErr }
        if !stopped {
            for i in 0..<count {
                inputRing[ringWrite] = renderScratch[i]
                ringWrite += 1
                if ringWrite == inputRingCapacity { ringWrite = 0 }
                if ringCount == inputRingCapacity {
                    ringRead += 1
                    if ringRead == inputRingCapacity { ringRead = 0 }
                } else {
                    ringCount += 1
                }
            }
            let sampleRate = inputClientFormat?.sampleRate ?? targetSampleRate
            ringLastAdcSec = adcSec + Double(count) / sampleRate
            if !drainScheduled {
                drainScheduled = true
                shouldDispatch = true
            }
        }
        os_unfair_lock_unlock(&rtLock)

        if shouldDispatch {
            ioQueue.async { [weak self] in
                self?.drainInputRing()
            }
        }
        return noErr
    }

    private func drainInputRing() {
        var sampleCount = 0
        var adcSec = 0.0

        os_unfair_lock_lock(&rtLock)
        let isStopped = stopped
        if !isStopped && ringCount > 0 {
            sampleCount = ringCount
            adcSec = ringLastAdcSec
            for i in 0..<sampleCount {
                drainScratch[i] = inputRing[ringRead]
                ringRead += 1
                if ringRead == inputRingCapacity { ringRead = 0 }
            }
            ringCount = 0
        }
        drainScheduled = false
        os_unfair_lock_unlock(&rtLock)

        guard !isStopped, sampleCount > 0, let inFmt = inputClientFormat, let conv = converter else {
            return
        }

        guard let inBuf = AVAudioPCMBuffer(pcmFormat: inFmt, frameCapacity: AVAudioFrameCount(sampleCount)),
              let ch = inBuf.floatChannelData?[0] else {
            return
        }
        ch.update(from: drainScratch, count: sampleCount)
        inBuf.frameLength = AVAudioFrameCount(sampleCount)

        let ratio = targetSampleRate / inFmt.sampleRate
        let maxOutFrames = AVAudioFrameCount(Double(sampleCount) * ratio + 64.0)
        guard let outBuf = AVAudioPCMBuffer(pcmFormat: outputFormat, frameCapacity: maxOutFrames) else {
            return
        }

        var error: NSError?
        var consumed = false
        let status = conv.convert(to: outBuf, error: &error) { _, outStatus in
            if consumed {
                outStatus.pointee = .noDataNow
                return nil
            }
            consumed = true
            outStatus.pointee = .haveData
            return inBuf
        }
        guard status != .error, error == nil, outBuf.frameLength > 0,
              let int16Ptr = outBuf.int16ChannelData?[0] else {
            return
        }

        let nowSec = AVAudioTime.seconds(forHostTime: mach_absolute_time())
        let byteCount = Int(outBuf.frameLength) * 2
        let chunk = Data(bytes: int16Ptr, count: byteCount)

        var framesToSend: [(Double, Double, Data)] = []
        let start = adcSec - Double(accumulator.count / 2 + Int(outBuf.frameLength)) / targetSampleRate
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
        if probeOnly { return }
        for (age, ts, data) in framesToSend {
            writer.sendMicFrame(captureAge: age, adcTime: ts, pcmBytes: data)
        }
    }

    fileprivate func handleOutput(
        inTimeStamp: UnsafePointer<AudioTimeStamp>,
        inNumberFrames: UInt32,
        ioData: UnsafeMutablePointer<AudioBufferList>?
    ) -> OSStatus {
        guard let ioData, ioData.pointee.mNumberBuffers > 0,
              let outPtr = ioData.pointee.mBuffers.mData?.assumingMemoryBound(to: Float.self) else {
            return noErr
        }
        let requested = Int(inNumberFrames)
        var notifyStartedId: UInt64 = 0
        var notifyFinishedId: UInt64 = 0
        var renderHostTime: UInt64 = 0

        guard os_unfair_lock_trylock(&rtLock) else {
            memset(outPtr, 0, requested * MemoryLayout<Float>.size)
            return noErr
        }
        if !stopped, let buf = playbackBuffer, activePlaybackId != 0, playbackOffset < playbackLength {
            let remaining = playbackLength - playbackOffset
            let toCopy = min(requested, remaining)
            var nonSilent = false
            for i in 0..<toCopy {
                let s = buf[playbackOffset + i]
                outPtr[i] = s
                if s != 0 { nonSilent = true }
            }
            if toCopy < requested {
                memset(outPtr.advanced(by: toCopy), 0, (requested - toCopy) * MemoryLayout<Float>.size)
            }
            playbackOffset += toCopy

            if nonSilent && renderedId != activePlaybackId && cancelledId != activePlaybackId {
                renderedId = activePlaybackId
                notifyStartedId = activePlaybackId
                if (inTimeStamp.pointee.mFlags.rawValue & AudioTimeStampFlags.hostTimeValid.rawValue) != 0 {
                    renderHostTime = inTimeStamp.pointee.mHostTime
                } else {
                    renderHostTime = mach_absolute_time()
                }
            }
            if playbackOffset >= playbackLength {
                notifyFinishedId = activePlaybackId
                activePlaybackId = 0
            }
        } else {
            memset(outPtr, 0, requested * MemoryLayout<Float>.size)
        }
        os_unfair_lock_unlock(&rtLock)

        if notifyStartedId != 0 {
            let ts = AVAudioTime.seconds(forHostTime: renderHostTime)
            ioQueue.async { [weak self] in
                self?.writer.sendPlayStarted(playbackId: notifyStartedId, renderTime: ts)
            }
        }
        if notifyFinishedId != 0 {
            ioQueue.async { [weak self] in
                self?.writer.sendPlayFinished(playbackId: notifyFinishedId, cancelled: false)
            }
        }
        return noErr
    }

    func play(playbackId: UInt64, sampleRate: UInt32, pcmBytes: Data) {
        let sampleCount = pcmBytes.count / 4
        guard sampleCount > 0 else {
            writer.sendPlayFinished(playbackId: playbackId, cancelled: false)
            return
        }

        let requestedRate = Double(sampleRate)
        guard let srcFmt = AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: requestedRate,
            channels: 1,
            interleaved: false
        ), let srcBuf = AVAudioPCMBuffer(pcmFormat: srcFmt, frameCapacity: AVAudioFrameCount(sampleCount)),
              let srcCh = srcBuf.floatChannelData?[0] else {
            writer.sendError("Failed to allocate playback buffer")
            writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
            return
        }
        pcmBytes.withUnsafeBytes { raw in
            guard let base = raw.baseAddress?.assumingMemoryBound(to: Float.self) else { return }
            srcCh.update(from: base, count: sampleCount)
        }
        srcBuf.frameLength = AVAudioFrameCount(sampleCount)

        let finalBuf: AVAudioPCMBuffer
        if requestedRate != streamSampleRate {
            guard let dstFmt = AVAudioFormat(
                commonFormat: .pcmFormatFloat32,
                sampleRate: streamSampleRate,
                channels: 1,
                interleaved: false
            ), let conv = AVAudioConverter(from: srcFmt, to: dstFmt) else {
                writer.sendError("Playback converter unavailable")
                writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
                return
            }
            let ratio = streamSampleRate / requestedRate
            let outCap = AVAudioFrameCount(Double(sampleCount) * ratio + 64.0)
            guard let converted = AVAudioPCMBuffer(pcmFormat: dstFmt, frameCapacity: outCap) else {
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
                return srcBuf
            }
            if convErr != nil || converted.frameLength == 0 {
                writer.sendError("Playback resample failed")
                writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
                return
            }
            finalBuf = converted
        } else {
            finalBuf = srcBuf
        }

        let len = Int(finalBuf.frameLength)
        guard let chData = finalBuf.floatChannelData?[0], len > 0 else {
            writer.sendPlayFinished(playbackId: playbackId, cancelled: false)
            return
        }
        let newBuf = UnsafeMutablePointer<Float>.allocate(capacity: len)
        newBuf.update(from: chData, count: len)

        var oldBuf: UnsafeMutablePointer<Float>?
        var supersededId: UInt64 = 0
        os_unfair_lock_lock(&rtLock)
        if stopped {
            os_unfair_lock_unlock(&rtLock)
            newBuf.deallocate()
            writer.sendPlayFinished(playbackId: playbackId, cancelled: true)
            return
        }
        if activePlaybackId != 0 && activePlaybackId != playbackId {
            supersededId = activePlaybackId
        }
        oldBuf = playbackBuffer
        playbackBuffer = newBuf
        playbackLength = len
        playbackOffset = 0
        activePlaybackId = playbackId
        cancelledId = 0
        renderedId = 0
        os_unfair_lock_unlock(&rtLock)

        oldBuf?.deallocate()
        if supersededId != 0 {
            writer.sendPlayFinished(playbackId: supersededId, cancelled: true)
        }
    }

    func cancel(playbackId: UInt64) {
        var oldBuf: UnsafeMutablePointer<Float>?
        var target: UInt64 = 0
        os_unfair_lock_lock(&rtLock)
        let desired = playbackId != 0 ? playbackId : activePlaybackId
        if desired != 0 && desired == activePlaybackId {
            target = desired
            cancelledId = desired
            activePlaybackId = 0
            oldBuf = playbackBuffer
            playbackBuffer = nil
            playbackLength = 0
            playbackOffset = 0
        }
        os_unfair_lock_unlock(&rtLock)

        oldBuf?.deallocate()
        if target != 0 {
            // AudioOutputUnit stays running so VPIO AEC maintains filter lock.
            writer.sendPlayFinished(playbackId: target, cancelled: true)
        }
    }

    func stop(report: Bool = true) {
        stateLock.lock()
        os_unfair_lock_lock(&rtLock)
        if stopped {
            os_unfair_lock_unlock(&rtLock)
            stateLock.unlock()
            return
        }
        stopped = true
        let unitToDispose = audioUnit
        audioUnit = nil
        let oldBuf = playbackBuffer
        playbackBuffer = nil
        playbackLength = 0
        playbackOffset = 0
        activePlaybackId = 0
        os_unfair_lock_unlock(&rtLock)
        stateLock.unlock()

        removeDeviceChangeListener()
        if let unit = unitToDispose {
            AudioOutputUnitStop(unit)
            AudioUnitUninitialize(unit)
            AudioComponentInstanceDispose(unit)
        }
        oldBuf?.deallocate()
        if report {
            writer.sendStopped()
        }
    }
}

private func directInputRenderCallback(
    inRefCon: UnsafeMutableRawPointer,
    ioActionFlags: UnsafeMutablePointer<AudioUnitRenderActionFlags>,
    inTimeStamp: UnsafePointer<AudioTimeStamp>,
    inBusNumber: UInt32,
    inNumberFrames: UInt32,
    ioData: UnsafeMutablePointer<AudioBufferList>?
) -> OSStatus {
    let controller = Unmanaged<DirectVoiceIOController>.fromOpaque(inRefCon).takeUnretainedValue()
    return controller.handleInput(
        ioActionFlags: ioActionFlags,
        inTimeStamp: inTimeStamp,
        inNumberFrames: inNumberFrames
    )
}

private func directOutputRenderCallback(
    inRefCon: UnsafeMutableRawPointer,
    ioActionFlags: UnsafeMutablePointer<AudioUnitRenderActionFlags>,
    inTimeStamp: UnsafePointer<AudioTimeStamp>,
    inBusNumber: UInt32,
    inNumberFrames: UInt32,
    ioData: UnsafeMutablePointer<AudioBufferList>?
) -> OSStatus {
    let controller = Unmanaged<DirectVoiceIOController>.fromOpaque(inRefCon).takeUnretainedValue()
    return controller.handleOutput(
        inTimeStamp: inTimeStamp,
        inNumberFrames: inNumberFrames,
        ioData: ioData
    )
}

private func deviceChangeListener(
    inObjectID: AudioObjectID,
    inNumberAddresses: UInt32,
    inAddresses: UnsafePointer<AudioObjectPropertyAddress>,
    inClientData: UnsafeMutableRawPointer?
) -> OSStatus {
    guard let inClientData else { return noErr }
    let controller = Unmanaged<DirectVoiceIOController>.fromOpaque(inClientData).takeUnretainedValue()
    controller.handleDeviceChange()
    return noErr
}

// MARK: - Diagnostic Probes (AVAudioEngine basic/vp + Direct VPIO)

private func runAVAudioEngineProbe(processing: Bool) -> (Int, String, String) {
    let engine = AVAudioEngine()
    var stage = "permission"
    var tapped = false
    defer {
        if tapped { engine.inputNode.removeTap(onBus: 0) }
        engine.stop()
    }
    do {
        try requestAudioPermissionIfNeeded()
        stage = "hardware"
        func valid(_ format: AVAudioFormat) -> Bool {
            format.sampleRate.isFinite && format.sampleRate > 0 && format.channelCount > 0
        }
        guard valid(engine.inputNode.inputFormat(forBus: 0)),
              valid(engine.outputNode.outputFormat(forBus: 0)) else {
            return (12, stage, "")
        }
        stage = "enable_vp"
        if processing { try engine.inputNode.setVoiceProcessingEnabled(true) }
        let inputNode = engine.inputNode
        let outputNode = engine.outputNode
        stage = "vp_formats"
        if processing {
            guard inputNode.isVoiceProcessingEnabled, outputNode.isVoiceProcessingEnabled else {
                return (13, stage, "")
            }
            inputNode.isVoiceProcessingBypassed = false
        }
        let mixer = engine.mainMixerNode
        let render = mixer.outputFormat(forBus: 0)
        let inputFormat = inputNode.outputFormat(forBus: 0)
        let outputHwFormat = outputNode.outputFormat(forBus: 0)
        let hardware = inputNode.inputFormat(forBus: 0)
        func pair(_ f: AVAudioFormat) -> String { "\(Int(f.sampleRate))x\(f.channelCount)" }
        let fmtStr = " mic=\(pair(hardware)) tap=\(pair(inputFormat)) mixer=\(pair(render)) out=\(pair(outputHwFormat)) same=-1 in_hog=-1 out_hog=-1"
        guard [hardware, inputFormat, outputHwFormat, render,
               outputNode.inputFormat(forBus: 0)].allSatisfy(valid) else {
            return (13, stage, fmtStr)
        }
        let signal = DispatchSemaphore(value: 0)
        stage = "install_taps"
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
            return (14, stage, fmtStr)
        }
        return (0, "ready", fmtStr)
    } catch {
        return ((error as NSError).code, stage, "")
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

// MARK: - Entry Point

if CommandLine.arguments.contains("--version") {
    print("friday-voice-io voice_processing_io protocol=1")
    exit(0)
}

if ProcessInfo.processInfo.environment["FRIDAY_TEST_MODE"] == "1" {
    exit(2)
}

if CommandLine.arguments.contains("--probe-direct") {
    let probeController = DirectVoiceIOController()
    do {
        try probeController.start(probe: true)
        probeController.stop(report: false)
        print("stage=ready code=0" + probeController.formats)
        exit(0)
    } catch {
        probeController.stop(report: false)
        print("stage=\(probeController.stage) code=\((error as NSError).code)" + probeController.formats)
        exit(1)
    }
}

if let probe = ["basic", "vp"].first(where: { CommandLine.arguments.contains("--probe-" + $0) }) {
    let (code, stage, fmtStr) = runAVAudioEngineProbe(processing: probe == "vp")
    print("stage=\(stage) code=\(code)" + fmtStr)
    exit(code == 0 ? 0 : 1)
}

private let controller = DirectVoiceIOController()
do {
    try controller.start(probe: false)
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
