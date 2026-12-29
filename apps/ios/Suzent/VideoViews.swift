import AVKit
import Combine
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

/// A video this phone can show: its downloaded copy at `local` when there is one, otherwise parts read from the computer.
struct VideoSource: Sendable {
    let item: MediaItem
    let local: URL
    let coverFolder: URL
    let fetch: @Sendable (_ offset: Int, _ length: Int) async throws -> FilePart

    func cover() async -> VideoCover? {
        if let cached = await cachedVideoCover(coverFolder) { return cached }
        // A cover that needs more than this isn't worth the traffic.
        let video = open(budget: 8 << 20)
        let cover = await videoCover(video.asset, folder: coverFolder)
        withExtendedLifetime(video) {}
        return cover
    }

    func open(budget: Int = .max) -> StreamedVideo {
        if FileManager.default.fileExists(atPath: local.path) { return StreamedVideo(asset: AVURLAsset(url: local), loader: nil) }
        let loader = RangeAssetLoader(parts: .of(local), fileExtension: item.fileExtension, budget: budget, fetch: fetch)
        var url = URLComponents()
        url.scheme = "suzent-range"
        url.host = "file"
        url.path = "/\(item.id).\(item.fileExtension)"
        let asset = AVURLAsset(url: url.url ?? local)
        asset.resourceLoader.setDelegate(loader, queue: loader.queue)
        return StreamedVideo(asset: asset, loader: loader)
    }
}

/// An open video. The asset holds the loader weakly, so whoever plays the asset keeps this.
final class StreamedVideo: Sendable {
    let asset: AVURLAsset
    private let loader: RangeAssetLoader?

    fileprivate init(asset: AVURLAsset, loader: RangeAssetLoader?) {
        self.asset = asset
        self.loader = loader
    }

    /// Whether the computer stopped answering, as opposed to sending something this device can't play.
    var unreachable: Bool { loader?.unreachable ?? false }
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
    let times: [Double] = duration > 0 ? [min(1, duration / 10), duration / 4, duration / 2] : [0]
    for (index, time) in times.enumerated() {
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

/// Hands AVFoundation a file on the computer a piece at a time, fetching up to `budget` bytes.
private final class RangeAssetLoader: NSObject, AVAssetResourceLoaderDelegate, Sendable {
    private struct Progress {
        var left: Int
        var unreachable = false
    }

    let queue = DispatchQueue(label: "com.suzent.video")
    private let parts: FileParts
    private let type: String
    /// Two blocks ahead hide a slow round trip; more would take bandwidth from the block the player is waiting for.
    private let ahead: Int
    private let fetch: FileParts.Fetch
    private let progress: OSAllocatedUnfairLock<Progress>

    init(parts: FileParts, fileExtension: String, budget: Int, fetch: @escaping FileParts.Fetch) {
        let progress = OSAllocatedUnfairLock(initialState: Progress(left: budget))
        self.parts = parts
        self.type = (UTType(filenameExtension: fileExtension) ?? .mpeg4Movie).identifier
        self.ahead = budget == .max ? 2 : 0
        self.progress = progress
        self.fetch = { offset, length in
            let affordable = progress.withLock { state in
                state.left -= length
                return state.left >= 0
            }
            guard affordable else { throw URLError(.dataLengthExceedsMaximum) }
            do {
                let part = try await fetch(offset, length)
                progress.withLock { $0.unreachable = false }
                return part
            } catch {
                progress.withLock { $0.unreachable = true }
                throw error
            }
        }
    }

    var unreachable: Bool { progress.withLock { $0.unreachable } }

    /// AVFoundation lets a loading request be answered from any thread, but doesn't mark it Sendable.
    private struct Pending: @unchecked Sendable { let request: AVAssetResourceLoadingRequest }

    func resourceLoader(_ resourceLoader: AVAssetResourceLoader,
                        shouldWaitForLoadingOfRequestedResource loadingRequest: AVAssetResourceLoadingRequest) -> Bool {
        let pending = Pending(request: loadingRequest)
        Task {
            let request = pending.request
            do {
                let total = try await parts.size(fetch)
                if let information = request.contentInformationRequest {
                    information.contentType = type
                    information.contentLength = Int64(total)
                    information.isByteRangeAccessSupported = true
                }
                if let wanted = request.dataRequest {
                    var offset = Int(wanted.requestedOffset)
                    let end = wanted.requestsAllDataToEndOfResource ? total : min(total, offset + wanted.requestedLength)
                    while offset < end, !request.isCancelled {
                        let index = offset / parts.block
                        await parts.readAhead(index, count: ahead, fetch)
                        let bytes = try await parts.bytes(index, fetch)
                        let from = offset - index * parts.block
                        let piece = bytes.dropFirst(from).prefix(end - offset)
                        guard !piece.isEmpty else { throw URLError(.badServerResponse) }
                        wanted.respond(with: Data(piece))
                        offset += piece.count
                    }
                }
                if !request.isCancelled { request.finishLoading() }
            } catch {
                if !request.isCancelled { request.finishLoading(with: error) }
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

/// A video in the system player, played as it arrives, with its cover standing in until the player is ready.
struct VideoStage: View {
    let source: VideoSource
    let name: String
    let cover: VideoCover?
    /// False for a page that isn't on screen, which holds no player.
    var active = true
    let autoplay: Bool
    @Environment(\.scenePhase) private var scenePhase
    @State private var player: AVPlayer?
    @State private var video: StreamedVideo?
    @State private var problem: Problem?
    @State private var attempt = 0

    private enum Problem { case unreachable, unplayable }
    private struct Turn: Equatable { let active: Bool; let attempt: Int }

    var body: some View {
        ZStack {
            if let problem {
                VStack(spacing: 14) {
                    Text(problem == .unplayable ? "This device can't play \(name)."
                        : "\(name) couldn't be loaded. Check that your computer is on and connected.")
                        .suzentFont(PresentationTokens.typeCaption).multilineTextAlignment(.center)
                    if problem == .unreachable {
                        Button("Try again") { attempt += 1 }.suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                    }
                }.foregroundStyle(.white).padding(24)
            } else if let player, active {
                VideoPlayer(player: player).accessibilityLabel(Text(name))
            } else {
                if let cover { Image(uiImage: cover.image).resizable().scaledToFit() }
                if active { ProgressView().tint(.white) }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .task(id: Turn(active: active, attempt: attempt)) {
            stop()
            guard active else { return }
            let opened = source.open()
            let playable = (try? await opened.asset.load(.isPlayable)) ?? false
            guard !Task.isCancelled else { return }
            guard playable else {
                problem = opened.unreachable ? .unreachable : .unplayable
                return
            }
            let item = AVPlayerItem(asset: opened.asset)
            let ready = AVPlayer(playerItem: item)
            video = opened
            player = ready
            // Asked live: this task's copy of `scenePhase` dates from when it started.
            if autoplay, UIApplication.shared.applicationState != .background { ready.play() }
            // An item that fails before it can play posts no notification.
            for await status in item.publisher(for: \.status).values where status == .failed { fail(item) }
        }
        .onReceive(NotificationCenter.default.publisher(for: AVPlayerItem.failedToPlayToEndTimeNotification)) { note in
            if let item = note.object as? AVPlayerItem { fail(item) }
        }
        .onChange(of: scenePhase) { _, phase in if phase == .background { player?.pause() } }
        .onDisappear { stop() }
    }

    private func fail(_ item: AVPlayerItem) {
        guard item === player?.currentItem else { return }
        let lost = video?.unreachable == true
        stop()
        problem = lost ? .unreachable : .unplayable
    }

    private func stop() {
        player?.pause()
        player = nil
        video = nil
        problem = nil
    }
}

/// Shares a file, fetching it first when it isn't on this phone yet.
struct ShareFileButton<Label: View>: View {
    let name: String
    let file: URL?
    let fetch: (@MainActor () async -> URL?)?
    @ViewBuilder let label: () -> Label
    @State private var fetching = false
    @State private var failed = false
    @State private var fetched: Fetched?

    private struct Fetched: Identifiable {
        let url: URL
        var id: URL { url }
    }

    var body: some View {
        ZStack {
            if let file {
                ShareLink(item: file, label: label)
            } else {
                Button {
                    guard let fetch else { return }
                    Task {
                        fetching = true
                        fetched = await fetch().map(Fetched.init)
                        failed = fetched == nil
                        fetching = false
                    }
                } label: {
                    label().opacity(fetching ? 0 : fetch == nil ? PresentationTokens.disabledAlpha : 1)
                        .overlay { if fetching { ProgressView() } }
                }.disabled(fetching || fetch == nil)
            }
        }
        .accessibilityLabel(Text("Share \(name)"))
        .sheet(item: $fetched) { ActivitySheet(url: $0.url) }
        .alert("\(name) can't be opened. It may have been moved or deleted on your computer.", isPresented: $failed) {}
    }
}

private struct ActivitySheet: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: [url], applicationActivities: nil)
    }

    func updateUIViewController(_ controller: UIActivityViewController, context: Context) {}
}
