import AVKit
import SwiftUI
import SuzentCore
import UniformTypeIdentifiers
import os

/// The frame that stands for a video, and how long the video runs in seconds.
/// A class, so `NSCache` can hold it and let it go under memory pressure.
final class VideoCover: Sendable {
    let image: UIImage
    let duration: Double?

    init(image: UIImage, duration: Double?) {
        self.image = image
        self.duration = duration
    }
}

/// The cover of a video that is already on this phone, kept beside it after the first read.
func localVideoCover(_ file: URL) async -> VideoCover? {
    let folder = file.deletingLastPathComponent()
    if let cached = await cachedVideoCover(folder) { return cached }
    return await videoCover(AVURLAsset(url: file), folder: folder)
}

/// The cover of a video still on the computer, read from the parts of the file that hold it.
func remoteVideoCover(_ item: MediaItem, size: Int, folder: URL,
                      fetch: @escaping @Sendable (_ offset: Int, _ length: Int) async throws -> Data) async -> VideoCover? {
    if let cached = await cachedVideoCover(folder) { return cached }
    guard size > 0, let url = URL(string: "suzent-range://file/\(item.id).\(item.fileExtension)") else { return nil }
    let loader = RangeAssetLoader(size: size, fileExtension: item.fileExtension, fetch: fetch)
    let asset = AVURLAsset(url: url)
    asset.resourceLoader.setDelegate(loader, queue: loader.queue)
    let cover = await videoCover(asset, folder: folder)
    // The asset holds its delegate weakly.
    withExtendedLifetime(loader) {}
    return cover
}

private let coverPrefix = ".video-cover-"

private func cachedVideoCover(_ folder: URL) async -> VideoCover? {
    await Task.detached(priority: .utility) {
        let names = (try? FileManager.default.contentsOfDirectory(atPath: folder.path)) ?? []
        guard let name = names.first(where: { $0.hasPrefix(coverPrefix) && $0.hasSuffix(".jpg") }),
              let image = UIImage(contentsOfFile: folder.appendingPathComponent(name).path) else { return nil }
        let milliseconds = Double(name.dropFirst(coverPrefix.count).dropLast(4)) ?? 0
        return VideoCover(image: image, duration: milliseconds > 0 ? milliseconds / 1000 : nil)
    }.value
}

private func videoCover(_ asset: AVURLAsset, folder: URL) async -> VideoCover? {
    let loaded = (try? await asset.load(.duration))?.seconds ?? 0
    let duration = loaded.isFinite && loaded > 0 ? loaded : 0
    let generator = AVAssetImageGenerator(asset: asset)
    generator.appliesPreferredTrackTransform = true
    generator.maximumSize = CGSize(width: 720, height: 720)
    var frame: CGImage?
    // Near the start, then further in for a video that opens on black.
    for (index, time) in (duration > 0 ? [min(1, duration / 10), duration / 4, duration / 2] : [0]).enumerated() {
        // The nearest keyframe is quickest, but a short video may have only its first.
        let tolerance = index == 0 ? CMTime.positiveInfinity : CMTime(seconds: 0.5, preferredTimescale: 600)
        generator.requestedTimeToleranceBefore = tolerance
        generator.requestedTimeToleranceAfter = tolerance
        guard let image = try? await generator.image(at: CMTime(seconds: time, preferredTimescale: 600)).image else { continue }
        let dark = isNearlyBlack(image)
        if frame == nil || !dark { frame = image }
        if !dark { break }
    }
    guard let frame, !Task.isCancelled else { return nil }
    let image = UIImage(cgImage: frame)
    let file = folder.appendingPathComponent("\(coverPrefix)\(Int(duration * 1000)).jpg")
    await Task.detached(priority: .utility) {
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try? image.jpegData(compressionQuality: 0.82)?.write(to: file, options: .atomic)
    }.value
    return VideoCover(image: image, duration: duration > 0 ? duration : nil)
}

private func isNearlyBlack(_ image: CGImage) -> Bool {
    var pixels = [UInt8](repeating: 0, count: 256)
    let drawn = pixels.withUnsafeMutableBytes { buffer -> Bool in
        guard let context = CGContext(data: buffer.baseAddress, width: 16, height: 16, bitsPerComponent: 8, bytesPerRow: 16,
                                      space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
        context.draw(image, in: CGRect(x: 0, y: 0, width: 16, height: 16))
        return true
    }
    return drawn && pixels.reduce(0) { $0 + Int($1) } < 256 * 18
}

/// Hands AVFoundation a file on the computer a piece at a time, so a cover costs the start of a video rather than all
/// of it. Gives up past 8 MB: a file that needs more is better downloaded when it is opened.
private final class RangeAssetLoader: NSObject, AVAssetResourceLoaderDelegate, Sendable {
    let queue = DispatchQueue(label: "com.suzent.video-cover")
    private let size: Int
    private let type: String
    private let fetch: @Sendable (Int, Int) async throws -> Data
    private let budget = OSAllocatedUnfairLock(initialState: 8 << 20)

    init(size: Int, fileExtension: String, fetch: @escaping @Sendable (Int, Int) async throws -> Data) {
        self.size = size
        self.type = (UTType(filenameExtension: fileExtension) ?? .mpeg4Movie).identifier
        self.fetch = fetch
    }

    /// AVFoundation lets a loading request be answered from any thread, but doesn't mark it Sendable.
    private struct Pending: @unchecked Sendable { let request: AVAssetResourceLoadingRequest }

    func resourceLoader(_ resourceLoader: AVAssetResourceLoader,
                        shouldWaitForLoadingOfRequestedResource loadingRequest: AVAssetResourceLoadingRequest) -> Bool {
        if let information = loadingRequest.contentInformationRequest {
            information.contentType = type
            information.contentLength = Int64(size)
            information.isByteRangeAccessSupported = true
        }
        guard let wanted = loadingRequest.dataRequest else { loadingRequest.finishLoading(); return true }
        let start = Int(wanted.requestedOffset)
        let end = wanted.requestsAllDataToEndOfResource ? size : min(size, start + wanted.requestedLength)
        let pending = Pending(request: loadingRequest)
        Task {
            var offset = start
            do {
                while offset < end, !pending.request.isCancelled {
                    let length = min(256 * 1024, end - offset)
                    let affordable = budget.withLock { left in
                        left -= length
                        return left >= 0
                    }
                    guard affordable else { throw URLError(.dataLengthExceedsMaximum) }
                    let data = try await fetch(offset, length)
                    guard data.count == length else { throw URLError(.badServerResponse) }
                    pending.request.dataRequest?.respond(with: data)
                    offset += length
                }
                if !pending.request.isCancelled { pending.request.finishLoading() }
            } catch {
                pending.request.finishLoading(with: error)
            }
        }
        return true
    }
}

/// The play mark over a video's cover, with its length once known.
struct VideoBadges: View {
    let duration: Double?

    var body: some View {
        Image(systemName: "play.fill").foregroundStyle(.white).font(.system(size: 18))
            .frame(width: 40, height: 40).background(Color.black.opacity(0.65), in: Circle())
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .overlay(alignment: .bottomTrailing) {
                if let duration {
                    Text(verbatim: Self.time(duration)).suzentFont(PresentationTokens.typeMeta).monospacedDigit().foregroundStyle(.white)
                        .padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Color.black.opacity(0.65), in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous))
                        .padding(8)
                }
            }
    }

    /// Minutes and seconds, with hours only once there are any, like the desktop's player.
    static func time(_ seconds: Double) -> String {
        let total = Int(max(seconds, 0))
        return total >= 3600 ? String(format: "%d:%02d:%02d", total / 3600, total % 3600 / 60, total % 60)
            : String(format: "%d:%02d", total / 60, total % 60)
    }
}

/// A video's cover filling its frame. It keeps the whole picture unless that nearly fits.
struct VideoCoverImage: View {
    let cover: VideoCover

    var body: some View {
        let aspect = cover.image.size.width / max(cover.image.size.height, 1)
        Color.black.overlay {
            Image(uiImage: cover.image).resizable().aspectRatio(contentMode: (1.2...2.4).contains(aspect) ? .fill : .fit)
        }.clipped()
    }
}

/// A downloaded video in the system player, with its cover standing in until the player is ready.
struct VideoStage: View {
    let file: URL
    let name: String
    let cover: VideoCover?
    /// False for a page that isn't on screen, which holds no player.
    var active = true
    let autoplay: Bool
    @Environment(\.scenePhase) private var scenePhase
    @State private var player: AVPlayer?
    @State private var unplayable = false

    var body: some View {
        ZStack {
            if unplayable {
                Text("This device can't play \(name).").suzentFont(PresentationTokens.typeCaption)
                    .multilineTextAlignment(.center).foregroundStyle(.white).padding(24)
            } else if let player, active {
                VideoPlayer(player: player).accessibilityLabel(Text(name))
            } else if let cover {
                Image(uiImage: cover.image).resizable().scaledToFit()
            } else {
                ProgressView().tint(.white)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .task(id: active) {
            guard active else { stop(); return }
            let playable = (try? await AVURLAsset(url: file).load(.isPlayable)) ?? false
            guard !Task.isCancelled else { return }
            unplayable = !playable
            guard playable else { return }
            let ready = AVPlayer(url: file)
            player = ready
            // Asked live: this task's copy of `scenePhase` dates from when it started.
            if autoplay, UIApplication.shared.applicationState != .background { ready.play() }
        }
        .onChange(of: scenePhase) { _, phase in if phase == .background { player?.pause() } }
        .onDisappear { stop() }
    }

    private func stop() {
        player?.pause()
        player = nil
    }
}
