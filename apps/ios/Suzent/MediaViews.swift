import AVKit
import ImageIO
import Photos
import SwiftUI
import SuzentCore

/// Fetches a tool's media for the conversation on screen.
struct MediaLoader {
    let load: @MainActor (MediaItem) async -> URL?
}

private struct MediaLoaderKey: EnvironmentKey {
    nonisolated(unsafe) static let defaultValue: MediaLoader? = nil
}

extension EnvironmentValues {
    var mediaLoader: MediaLoader? {
        get { self[MediaLoaderKey.self] }
        set { self[MediaLoaderKey.self] = newValue }
    }
}

/// The images, videos, audio and files a turn's tools made or sent, shown inline like the desktop's result gallery.
struct MediaGallery: View {
    let items: [MediaItem]
    @Environment(\.mediaLoader) private var loader

    @State private var viewing: Int?

    var body: some View {
        let unique = items.reduce(into: [MediaItem]()) { result, item in
            if !result.contains(where: { $0.id == item.id }) { result.append(item) }
        }
        let visual = unique.filter { $0.kind == "image" || $0.kind == "video" }
        if let loader, !unique.isEmpty {
            VStack(alignment: .leading, spacing: 10) {
                if !visual.isEmpty {
                    VStack(spacing: 10) {
                        ForEach(Array(visual.enumerated()), id: \.element.id) { index, item in
                            VisualMediaCard(item: item, loader: loader) { viewing = index }
                                .frame(maxWidth: .infinity).frame(height: 200)
                        }
                    }
                }
                ForEach(unique.filter { $0.kind != "image" && $0.kind != "video" }) { item in
                    if item.kind == "file" { FileRow(item: item, loader: loader) }
                    else { MediaTile(item: item, loader: loader) }
                }
            }.fullScreenCover(isPresented: Binding(get: { viewing != nil }, set: { if !$0 { viewing = nil } })) {
                MediaGalleryViewer(items: visual, initial: viewing ?? 0, loader: loader)
            }
        }
    }

}

private struct VisualMediaCard: View {
    let item: MediaItem
    let loader: MediaLoader
    let open: () -> Void
    @State private var preview: UIImage?

    var body: some View {
        Button(action: open) {
            GeometryReader { geometry in
                ZStack {
                    Color.suzentSurface
                    if let preview {
                        Image(uiImage: preview).resizable().scaledToFill()
                            .frame(width: geometry.size.width, height: geometry.size.height).clipped()
                    }
                    if item.kind == "video" {
                        Image(systemName: "play.fill").foregroundStyle(.white).font(.system(size: 18))
                            .frame(width: 40, height: 40).background(Color.black.opacity(0.65), in: Circle())
                    } else if preview == nil { Image(systemName: "photo").foregroundStyle(Color.suzentMuted) }
                }
                .clipShape(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
                .contentShape(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
            }
        }.buttonStyle(.plain).accessibilityLabel(Text(item.name))
            .task(id: item.id) {
                guard let file = await loader.load(item), !Task.isCancelled else { return }
                if item.kind == "video" { preview = await videoThumbnail(file) }
                else { preview = await Task.detached(priority: .utility) { downsampledImage(file, maxSide: 480) }.value }
            }
    }
}

private struct MediaGalleryViewer: View {
    let items: [MediaItem]
    let loader: MediaLoader
    @State private var selected: Int

    init(items: [MediaItem], initial: Int, loader: MediaLoader) {
        self.items = items
        self.loader = loader
        _selected = State(initialValue: min(max(initial, 0), max(items.count - 1, 0)))
    }

    var body: some View {
        TabView(selection: $selected) {
            ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                MediaGalleryPage(item: item, loader: loader, active: selected == index, caption: "\(index + 1) / \(items.count)").tag(index)
            }
        }.tabViewStyle(.page(indexDisplayMode: .never)).background(Color.black.ignoresSafeArea())
    }
}

private struct MediaGalleryPage: View {
    let item: MediaItem
    let loader: MediaLoader
    let active: Bool
    let caption: String
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @State private var file: URL?
    @State private var player: AVPlayer?
    @State private var failed = false

    var body: some View {
        Group {
            if let file, item.kind == "image" {
                ImageViewer(file: file, name: item.name, caption: caption)
            } else {
                VStack(spacing: 0) {
                    HStack {
                        Text(caption).suzentFont(12)
                        Spacer()
                        Button { dismiss() } label: { Image(systemName: "xmark").frame(width: 44, height: 44) }
                            .accessibilityLabel("Close")
                    }.foregroundStyle(.white).padding(.horizontal, 12)
                    if let player, active { VideoPlayer(player: player).frame(maxWidth: .infinity, maxHeight: .infinity) }
                    else if failed { Image(systemName: "exclamationmark.triangle").foregroundStyle(.white).frame(maxWidth: .infinity, maxHeight: .infinity) }
                    else { ProgressView().tint(.white).frame(maxWidth: .infinity, maxHeight: .infinity) }
                }
            }
        }.background(Color.black)
            .task(id: active) {
                guard active else { player?.pause(); player = nil; return }
                if file == nil { file = await loader.load(item) }
                guard !Task.isCancelled else { return }
                if let file, item.kind == "video" { player = AVPlayer(url: file) }
                failed = file == nil
            }
            .onChange(of: scenePhase) { _, phase in if phase != .active { player?.pause() } }
            .onDisappear { player?.pause(); player = nil }
    }
}

/// What the agent handed over with send_file, gathered under the reply as the turn's deliverable.
struct SentFilesSection: View {
    let items: [MediaItem]

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: "arrow.down.doc")
                Text("Files for you")
                Text(verbatim: "\(items.count)").monospacedDigit()
            }
            .suzentFont(PresentationTokens.typeMeta, weight: .bold, design: .monospaced)
            .textCase(.uppercase).foregroundStyle(Color.suzentMuted)
            .accessibilityElement(children: .combine).accessibilityAddTraits(.isHeader)
            MediaGallery(items: items)
        }
    }
}

/// A sent document or archive: fetched only when the user asks for it. A PDF then opens here; anything else is shared.
private struct FileRow: View {
    let item: MediaItem
    let loader: MediaLoader
    @State private var file: URL?
    @State private var loading = false
    @State private var failed = false
    @State private var reading = false

    private var isPDF: Bool { item.fileExtension == "pdf" }

    private var status: String {
        if loading { return String(localized: "Loading \(item.name)…") }
        if isPDF { return String(localized: "Tap to open") }
        return file == nil ? String(localized: "Tap to download") : String(localized: "Ready to share")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 12) {
                Text(verbatim: ".\(item.fileExtension)".uppercased())
                    .font(.system(size: 10, weight: .bold, design: .monospaced))
                    .foregroundStyle(Color.suzentText).lineLimit(1).minimumScaleFactor(0.7)
                    .frame(width: 40, height: 40)
                    .background(Color.suzentFileCover(item.fileExtension), in: RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous).stroke(Color.suzentOutline, lineWidth: 1))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name).suzentFont(PresentationTokens.typeChat, weight: .semibold)
                        .lineLimit(1).truncationMode(.middle)
                    Text(status)
                        .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
                Spacer(minLength: 0)
                if let file {
                    ShareLink(item: file) { Image(systemName: "square.and.arrow.up").frame(width: 44, height: 44) }
                        .accessibilityLabel(Text("Share \(item.name)"))
                } else if loading {
                    ProgressView().frame(width: 44, height: 44)
                } else {
                    Image(systemName: "arrow.down.circle").frame(width: 44, height: 44).accessibilityHidden(true)
                }
            }
            .padding(.leading, 10).padding(.vertical, 10).padding(.trailing, 4)
            .contentShape(Rectangle())
            .onTapGesture { activate() }
            .accessibilityElement(children: file == nil || isPDF ? .ignore : .contain)
            .accessibilityLabel(file == nil && !isPDF ? Text("Download \(item.name)") : Text(item.name))
            .accessibilityValue(isPDF ? Text(status) : Text(verbatim: ""))
            .accessibilityAddTraits(file == nil || isPDF ? .isButton : [])
            .accessibilityAction { activate() }
            if failed {
                Text(String(localized: "\(item.name) can't be opened. It may have been moved or deleted on your computer."))
                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).padding([.horizontal, .bottom], 12)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.suzentSurface, in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
            .stroke(Color.suzentOutline, lineWidth: 1.5))
        .sheet(isPresented: $reading) {
            if let file { PDFReaderSheet(url: file, name: item.name) }
        }
    }

    private func activate() {
        guard !loading else { return }
        if file == nil { download() } else if isPDF { reading = true }
    }

    private func download() {
        Task {
            loading = true
            failed = false
            file = await loader.load(item)
            failed = file == nil
            loading = false
            reading = isPDF && file != nil
        }
    }
}

/// A sent PDF's pages, with Share at hand; the Files tab's preview without its link back to the conversation.
private struct PDFReaderSheet: View {
    let url: URL
    let name: String
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            PDFPreview(url: url).accessibilityLabel(Text(name))
                .background(Color.suzentBackground)
                .navigationTitle(name).navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .topBarLeading) {
                        ShareLink(item: url).accessibilityLabel(Text("Share \(name)"))
                    }
                    ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
                }
        }.tint(Color.suzentText)
    }
}

private struct MediaTile: View {
    let item: MediaItem
    let loader: MediaLoader
    @State private var image: UIImage?
    @State private var file: URL?
    @State private var preview: UIImage?
    @State private var failed = false
    @State private var viewing = false
    @State private var saveNote: String?

    var body: some View {
        content
            .frame(maxWidth: .infinity)
            .clipShape(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous).strokeBorder(Color.suzentLine, lineWidth: 1))
            .task(id: item.id) {
                if item.kind == "image" { await load() }
                else if item.kind == "video", let file = await loader.load(item) {
                    preview = await videoThumbnail(file)
                }
            }
    }

    @ViewBuilder private var content: some View {
        if failed {
            note(String(localized: "\(item.name) can't be opened. It may have been moved or deleted on your computer."))
        } else if let image, let file {
            Image(uiImage: image).resizable().scaledToFit().frame(maxHeight: 360)
                .contentShape(Rectangle())
                .onTapGesture { viewing = true }
                .contextMenu {
                    Button { Task { saveNote = await PhotoSaver.saveNote(file) } } label: {
                        Label("Save to Photos", systemImage: "square.and.arrow.down")
                    }
                    ShareLink(item: file) { Label("Share \(item.name)", systemImage: "square.and.arrow.up") }
                }
                .overlay(alignment: .bottom) { SaveNote(text: $saveNote) }
                .accessibilityLabel(Text(item.name))
                .accessibilityHint(Text("Opens full screen. Touch and hold to save or share."))
                .accessibilityAddTraits(.isButton)
                .fullScreenCover(isPresented: $viewing) { ImageViewer(file: file, name: item.name) }
        } else if item.kind != "image" {
            Button { viewing = true } label: {
                HStack(spacing: 12) {
                    ZStack {
                        Color.black
                        if let preview { Image(uiImage: preview).resizable().scaledToFill().frame(width: 96, height: 72).clipped() }
                        Image(systemName: "play.fill").font(.system(size: 14)).foregroundStyle(.white)
                            .frame(width: 32, height: 32).background(Color.black.opacity(0.65), in: Circle())
                    }.frame(width: 96, height: 72).accessibilityHidden(true)
                    Text(item.name).suzentFont(14, weight: .medium).lineLimit(2).frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "chevron.right").foregroundStyle(Color.suzentMuted)
                }.padding(10).contentShape(Rectangle())
            }.buttonStyle(.plain).foregroundStyle(Color.suzentText)
                .fullScreenCover(isPresented: $viewing) { MediaPlaybackViewer(item: item, loader: loader) }
        } else {
            note(String(localized: "Loading \(item.name)…"))
        }
    }

    private func note(_ text: String) -> some View {
        Text(text).suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            .lineLimit(2).padding(12).frame(maxWidth: .infinity, alignment: .leading)
    }

    private func load() async {
        guard let file = await loader.load(item) else { failed = true; return }
        if item.kind == "image" {
            self.file = file
            let decoded = await Task.detached(priority: .userInitiated) { downsampledImage(file) }.value
            if let decoded { image = decoded } else { failed = true }
        }
    }
}

private func videoThumbnail(_ file: URL) async -> UIImage? {
    let cached = file.deletingLastPathComponent().appendingPathComponent(".video-preview.jpg")
    if let image = await Task.detached(priority: .utility, operation: { UIImage(contentsOfFile: cached.path) }).value { return image }
    let generator = AVAssetImageGenerator(asset: AVURLAsset(url: file))
    generator.appliesPreferredTrackTransform = true
    generator.maximumSize = CGSize(width: 320, height: 320)
    guard let frame = try? await generator.image(at: .zero), !Task.isCancelled else { return nil }
    let image = UIImage(cgImage: frame.image)
    await Task.detached(priority: .utility) {
        if let data = image.jpegData(compressionQuality: 0.8) { try? data.write(to: cached, options: .atomic) }
    }.value
    return image
}

private struct MediaPlaybackViewer: View {
    let item: MediaItem
    let loader: MediaLoader
    @Environment(\.dismiss) private var dismiss
    @Environment(\.scenePhase) private var scenePhase
    @State private var player: AVPlayer?
    @State private var failed = false

    var body: some View {
        NavigationStack {
            Group {
                if let player {
                    VideoPlayer(player: player).accessibilityLabel(Text(item.name))
                } else if failed {
                    Text("\(item.name) can't be opened. It may have been moved or deleted on your computer.")
                        .foregroundStyle(Color.suzentMuted).padding(20)
                } else { ProgressView() }
            }.frame(maxWidth: .infinity, maxHeight: .infinity).background(Color.suzentBackground)
                .navigationTitle(item.name).navigationBarTitleDisplayMode(.inline)
                .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Close") { dismiss() } } }
        }.tint(Color.suzentText)
            .task(id: item.id) {
                guard let file = await loader.load(item) else { failed = true; return }
                guard !Task.isCancelled else { return }
                player = AVPlayer(url: file)
            }
            .onChange(of: scenePhase) { _, phase in if phase != .active { player?.pause() } }
            .onDisappear { player?.pause(); player = nil }
    }
}

/// Full screen: pinch or double tap to zoom, drag to pan when zoomed, touch and hold to save or share.
struct ImageViewer: View {
    let file: URL
    let name: String
    var caption = ""
    @Environment(\.dismiss) private var dismiss
    @State private var image: UIImage?
    @State private var scale: CGFloat = 1
    @State private var settledScale: CGFloat = 1
    @State private var offset: CGSize = .zero
    @State private var settledOffset: CGSize = .zero
    @State private var saveNote: String?

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            if let image {
                Image(uiImage: image).resizable().scaledToFit()
                    .scaleEffect(scale).offset(offset)
                    .gesture(zoom.simultaneously(with: pan))
                    .onTapGesture(count: 2) { toggleZoom() }
                    .contextMenu {
                        Button { save() } label: { Label("Save to Photos", systemImage: "square.and.arrow.down") }
                        ShareLink(item: file) { Label("Share \(name)", systemImage: "square.and.arrow.up") }
                    }
                    .accessibilityLabel(Text(name))
                    .accessibilityAction(named: Text("Save to Photos")) { save() }
            } else {
                ProgressView().tint(.white)
            }
        }
        .overlay(alignment: .top) { toolbar }
        .overlay(alignment: .bottom) { SaveNote(text: $saveNote).padding(.bottom, 24) }
        .task { image = await Task.detached(priority: .userInitiated) { downsampledImage(file, maxSide: 2560) }.value }
    }

    private var toolbar: some View {
        HStack(spacing: 4) {
            Button { dismiss() } label: { Image(systemName: "xmark").frame(width: 44, height: 44) }
                .accessibilityLabel(Text("Close"))
            Text(caption).suzentFont(PresentationTokens.typeMeta).lineLimit(1)
            Spacer(minLength: 0)
            Button { save() } label: { Image(systemName: "square.and.arrow.down").frame(width: 44, height: 44) }
                .accessibilityLabel(Text("Save to Photos"))
            ShareLink(item: file) { Image(systemName: "square.and.arrow.up").frame(width: 44, height: 44) }
                .accessibilityLabel(Text("Share \(name)"))
        }
        .foregroundStyle(.white).padding(.horizontal, 8)
    }

    private var zoom: some Gesture {
        MagnifyGesture()
            .onChanged { value in scale = min(max(settledScale * value.magnification, 1), 6) }
            .onEnded { _ in
                settledScale = scale
                if scale == 1 { offset = .zero; settledOffset = .zero }
            }
    }

    private var pan: some Gesture {
        DragGesture(minimumDistance: scale > 1 ? SwipeAxisLock.minTravel : 10_000)
            .onChanged { value in
                guard scale > 1 else { return }
                // A one-finger drag while zoomed pans. Below 1x the gesture is not installed, so scrolling and back win.
                offset = CGSize(width: settledOffset.width + value.translation.width,
                                height: settledOffset.height + value.translation.height)
            }
            .onEnded { _ in settledOffset = offset }
    }

    private func toggleZoom() {
        withAnimation(.easeOut(duration: 0.2)) {
            if scale > 1 { scale = 1; offset = .zero } else { scale = 2.5 }
        }
        settledScale = scale
        settledOffset = offset
    }

    private func save() {
        Task { saveNote = await PhotoSaver.saveNote(file) }
    }
}

/// A short confirmation that fades after two seconds.
private struct SaveNote: View {
    @Binding var text: String?

    var body: some View {
        if let text {
            Text(text).suzentFont(PresentationTokens.typeMeta).foregroundStyle(.white)
                .padding(.horizontal, 12).padding(.vertical, 8).background(Color.black.opacity(0.75))
                .padding(8)
                .task(id: text) {
                    try? await Task.sleep(for: .seconds(2))
                    self.text = nil
                }
        }
    }
}

/// Adds an image to the photo library, asking only for add access.
enum PhotoSaver {
    static func save(_ url: URL) async -> Bool {
        let status = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
        guard status == .authorized || status == .limited else { return false }
        do {
            try await PHPhotoLibrary.shared().performChanges {
                PHAssetCreationRequest.forAsset().addResource(with: .photo, fileURL: url, options: nil)
            }
            return true
        } catch {
            return false
        }
    }

    @MainActor static func saveNote(_ url: URL) async -> String {
        await save(url) ? String(localized: "Saved to Photos") : String(localized: "Couldn't save to Photos")
    }
}

/// Decodes at most about [maxSide] px on the long side, so a large render can't exhaust memory.
func downsampledImage(_ url: URL, maxSide: Int = 1600) -> UIImage? {
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
    let options: [CFString: Any] = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: maxSide,
    ]
    guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary) else { return nil }
    return UIImage(cgImage: image)
}
