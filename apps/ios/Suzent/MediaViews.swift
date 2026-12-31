import ImageIO
import Photos
import SwiftUI
import SuzentCore
import UniformTypeIdentifiers

/// Fetches a tool's media for the conversation on screen.
struct MediaLoader {
    let load: @MainActor (MediaItem) async -> URL?
    /// Where a video plays from, without downloading it first.
    let video: @MainActor (MediaItem) -> VideoSource?
}

/// Inline audio and speech playback controls for the conversation on screen.
struct InlineSpeechPlayer {
    let state: @MainActor (MediaItem) -> SpeechClipState
    let toggle: @MainActor (MediaItem) -> Void
}

private struct MediaLoaderKey: EnvironmentKey {
    nonisolated(unsafe) static let defaultValue: MediaLoader? = nil
}

private struct SpeechPlayerKey: EnvironmentKey {
    nonisolated(unsafe) static let defaultValue: InlineSpeechPlayer? = nil
}

extension EnvironmentValues {
    var mediaLoader: MediaLoader? {
        get { self[MediaLoaderKey.self] }
        set { self[MediaLoaderKey.self] = newValue }
    }

    var speechPlayer: InlineSpeechPlayer? {
        get { self[SpeechPlayerKey.self] }
        set { self[SpeechPlayerKey.self] = newValue }
    }
}

/// The images, videos, audio and files a turn's tools made or sent, shown inline like the desktop's result gallery.
struct MediaGallery: View {
    let items: [MediaItem]
    var speechStyle: Bool = true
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
                        }
                    }
                }
                ForEach(unique.filter { $0.kind != "image" && $0.kind != "video" }) { item in
                    if item.kind == "file" { FileRow(item: item, loader: loader) }
                    else if speechStyle { SpeechPill(item: item, loader: loader) }
                    else { AudioTile(item: item, loader: loader) }
                }
            }.fullScreenCover(isPresented: Binding(get: { viewing != nil }, set: { if !$0 { viewing = nil } })) {
                MediaGalleryViewer(items: visual, initial: viewing ?? 0, loader: loader)
            }
        }
    }

}

/// An image or video in the conversation. Its frame never depends on the picture, so nothing jumps when it arrives.
private struct VisualMediaCard: View {
    let item: MediaItem
    let loader: MediaLoader
    let open: () -> Void
    @State private var preview: UIImage?
    @State private var cover: VideoCover?
    @State private var settled = false

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous)
        Button(action: open) {
            frame
                .clipShape(shape)
                .overlay(shape.strokeBorder(Color.suzentLine, lineWidth: 1))
                .contentShape(shape)
        }.buttonStyle(.plain).accessibilityLabel(Text(item.name))
            .task(id: item.id) {
                defer { settled = true }
                if item.kind == "video" { cover = await loader.video(item)?.cover(); return }
                guard let file = await loader.load(item), !Task.isCancelled else { return }
                preview = await Task.detached(priority: .utility) { downsampledImage(file, maxSide: 480) }.value
            }
    }

    @ViewBuilder private var frame: some View {
        if item.kind == "video" {
            Color.suzentSurface.aspectRatio(16 / 9, contentMode: .fit).frame(maxWidth: 480)
                .overlay { picture }
                .overlay { VideoBadges(duration: cover?.duration) }
        } else {
            Color.suzentSurface.frame(maxWidth: .infinity).frame(height: 200).overlay { picture }
        }
    }

    @ViewBuilder private var picture: some View {
        if let cover {
            VideoCoverImage(cover: cover)
        } else if let preview {
            Image(uiImage: preview).resizable().scaledToFill()
        } else if !settled {
            SuzentShimmer(shape: Rectangle())
        } else if item.kind != "video" {
            Image(systemName: "photo").foregroundStyle(Color.suzentMuted)
        }
    }
}

private struct MediaGalleryViewer: View {
    let items: [MediaItem]
    let loader: MediaLoader
    private let initial: Int
    @State private var selected: Int
    /// Opening a video plays it; one reached by swiping waits to be asked.
    @State private var autoplay = true
    @State private var files: [String: URL] = [:]
    @State private var zoomed: Set<Int> = []

    init(items: [MediaItem], initial: Int, loader: MediaLoader) {
        self.items = items
        self.loader = loader
        self.initial = min(max(initial, 0), max(items.count - 1, 0))
        _selected = State(initialValue: self.initial)
    }

    var body: some View {
        ImmersiveViewer(canDrag: !zoomed.contains(selected)) {
            TabView(selection: $selected) {
                ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                    MediaGalleryPage(item: item, loader: loader, active: selected == index, autoplay: autoplay && index == initial, file: $files[item.id],
                                     zoomed: Binding(get: { zoomed.contains(index) },
                                                     set: { if $0 { zoomed.insert(index) } else { zoomed.remove(index) } })).tag(index)
                }
            }.tabViewStyle(.page(indexDisplayMode: .never))
                .onChange(of: selected) { autoplay = false }
        } toolbar: { saveNote in
            if items.indices.contains(selected) {
                let item = items[selected]
                ViewerToolbar(caption: "\(selected + 1) / \(items.count)", name: item.name, file: files[item.id],
                              fetch: { await loader.load(item) }, saveNote: saveNote)
            }
        }
    }
}

private struct MediaGalleryPage: View {
    let item: MediaItem
    let loader: MediaLoader
    let active: Bool
    let autoplay: Bool
    @Binding var file: URL?
    @Binding var zoomed: Bool
    @State private var source: VideoSource?
    @State private var cover: VideoCover?
    @State private var failed = false

    var body: some View {
        Group {
            if let file, item.kind == "image" {
                ZoomableImage(file: file, name: item.name, zoomed: $zoomed)
            } else {
                Group {
                    if let source { VideoStage(source: source, name: item.name, cover: cover, active: active, autoplay: autoplay) }
                    else if failed { Image(systemName: "exclamationmark.triangle").foregroundStyle(.white) }
                    else { ProgressView().tint(.white) }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity).padding(.top, ViewerToolbar.height)
            }
        }
            .task(id: active) {
                if item.kind == "video" {
                    if source == nil { source = loader.video(item) }
                    failed = source == nil
                    if cover == nil { cover = await source?.cover() }
                    return
                }
                guard active else { return }
                if file == nil { file = await loader.load(item) }
                guard !Task.isCancelled else { return }
                failed = file == nil
            }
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
            .suzentFont(PresentationTokens.typeCaption, weight: .semibold)
            .foregroundStyle(Color.suzentMuted)
            .accessibilityElement(children: .combine).accessibilityAddTraits(.isHeader)
            MediaGallery(items: items, speechStyle: false)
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
                Image(systemName: documentSymbol(item.fileExtension)).font(.system(size: 18, weight: .light))
                    .foregroundStyle(fileTypeTint(item.fileExtension))
                    .frame(width: 40, height: 40)
                    .background(Color.suzentFileCover(item.fileExtension), in: RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name).suzentFont(PresentationTokens.typeChat, weight: .medium)
                        .lineLimit(1).truncationMode(.middle)
                    Text(verbatim: "\(item.fileExtension.uppercased()) · \(status)")
                        .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
                Spacer(minLength: 0)
                if let file {
                    ShareLink(item: file) { Image(systemName: "square.and.arrow.up").foregroundStyle(Color.suzentMuted).frame(width: 44, height: 44) }
                        .accessibilityLabel(Text("Share \(item.name)"))
                } else if loading {
                    ProgressView().frame(width: 44, height: 44)
                } else {
                    Image(systemName: "arrow.down.circle").foregroundStyle(Color.suzentMuted).frame(width: 44, height: 44).accessibilityHidden(true)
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
            .strokeBorder(Color.suzentLine, lineWidth: 1))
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

private let speechWaveBars: [CGFloat] = [4, 9, 6, 12, 7, 10, 5]

private struct SpeechWave: View {
    let playing: Bool
    let tint: Color
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        let animated = playing && !reduceMotion && scenePhase == .active
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: !animated)) { context in
            let phase = animated ? context.date.timeIntervalSinceReferenceDate * (.pi * 2 / 0.72) : 0
            HStack(spacing: 2) {
                ForEach(Array(speechWaveBars.enumerated()), id: \.offset) { index, base in
                    let scale: CGFloat = animated ? CGFloat(0.55 + 0.65 * ((sin(phase - Double(index) * 0.65) + 1) * 0.5)) : 1
                    Capsule()
                        .fill(tint.opacity(playing ? 1 : 0.55))
                        .frame(width: 1.75, height: base * scale)
                }
            }.frame(height: 14)
        }
    }
}

/// Borderless soft pill for generated TTS speech clips: tap to play/stop, touch and hold to share.
private struct SpeechPill: View {
    let item: MediaItem
    let loader: MediaLoader
    @Environment(\.speechPlayer) private var speech
    @State private var sharedFile: SharedAudio?
    @State private var shareFailed = false

    private struct SharedAudio: Identifiable {
        let url: URL
        var id: URL { url }
    }

    private var state: SpeechClipState { speech?.state(item) ?? .idle }
    private var playing: Bool { state == .playing }
    private var loading: Bool { state == .loading }
    private var busy: Bool { playing || loading || state == .queued }

    private var label: String {
        switch state {
        case .playing: String(localized: "Playing")
        case .loading: String(localized: "Loading speech…")
        case .queued: String(localized: "Queued")
        case .idle, .failed: String(localized: "Voice")
        }
    }

    var body: some View {
        let fg: Color = playing ? Color.suzentBackground : Color.suzentMuted
        let bg: Color = playing ? Color.suzentText : Color.suzentSurface
        VStack(alignment: .leading, spacing: 4) {
            Button { speech?.toggle(item) } label: {
                HStack(spacing: 8) {
                    ZStack {
                        if loading {
                            ProgressView().controlSize(.mini).tint(fg)
                        } else {
                            Image(systemName: busy ? "stop.fill" : "play.fill")
                                .font(.system(size: 11, weight: .semibold))
                        }
                    }.frame(width: 14, height: 14).accessibilityHidden(true)
                    SpeechWave(playing: playing, tint: fg).accessibilityHidden(true)
                    Text(label)
                        .suzentFont(PresentationTokens.typeLabel, design: .monospaced)
                        .lineLimit(1)
                }
                .foregroundStyle(fg)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .frame(minHeight: 40)
                .background(bg, in: Capsule())
                .contentShape(Capsule())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(busy ? Text("Stop \(label)") : Text("Play \(label)"))
            .accessibilityValue(Text(label))
            .contextMenu {
                Button {
                    Task {
                        shareFailed = false
                        if let url = await loader.load(item) { sharedFile = SharedAudio(url: url) }
                        else { shareFailed = true }
                    }
                } label: {
                    Label("Share \(item.name)", systemImage: "square.and.arrow.up")
                }
            }
            .sheet(item: $sharedFile) { ActivitySheet(url: $0.url) }
            if shareFailed || state == .failed {
                Text(String(localized: "\(item.name) can't be opened. It may have been moved or deleted on your computer."))
                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
            }
        }
    }
}

/// An inline audio file row (used for `send_file` audio deliverables) with play/stop and share.
private struct AudioTile: View {
    let item: MediaItem
    let loader: MediaLoader
    @Environment(\.speechPlayer) private var speech

    private var state: SpeechClipState { speech?.state(item) ?? .idle }
    private var busy: Bool { state == .playing || state == .loading || state == .queued }

    private var status: String {
        switch state {
        case .playing: String(localized: "Playing")
        case .loading: String(localized: "Loading speech…")
        case .queued: String(localized: "Queued")
        case .idle, .failed: String(localized: "Tap to play")
        }
    }

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 12) {
                Image(systemName: busy ? "stop.fill" : "play.fill")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(busy ? Color.suzentBackground : fileTypeTint(item.fileExtension))
                    .frame(width: 40, height: 40)
                    .background(
                        busy ? Color.suzentText : Color.suzentFileCover(item.fileExtension),
                        in: RoundedRectangle(cornerRadius: MobileRadius.media, style: .continuous)
                    )
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name).suzentFont(PresentationTokens.typeChat, weight: .medium)
                        .foregroundStyle(Color.suzentText)
                        .lineLimit(1).truncationMode(.middle)
                    Text(verbatim: "\(item.fileExtension.uppercased()) · \(status)")
                        .suzentFont(PresentationTokens.typeMeta)
                        .foregroundStyle(state == .playing ? Color.suzentText : Color.suzentMuted)
                        .lineLimit(1)
                }
                Spacer(minLength: 0)
                ShareFileButton(name: item.name, file: nil, fetch: { await loader.load(item) }) {
                    Image(systemName: "square.and.arrow.up")
                        .foregroundStyle(Color.suzentMuted)
                        .frame(width: 44, height: 44)
                }
            }
            .padding(.leading, 10).padding(.vertical, 10).padding(.trailing, 4)
            .contentShape(Rectangle())
            .onTapGesture { speech?.toggle(item) }
            .accessibilityElement(children: .contain)
            .accessibilityLabel(busy ? Text("Stop \(item.name)") : Text("Play \(item.name)"))
            .accessibilityValue(Text(status))
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { speech?.toggle(item) }
            if state == .failed {
                Text(String(localized: "\(item.name) can't be opened. It may have been moved or deleted on your computer."))
                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                    .padding([.horizontal, .bottom], 12)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.suzentSurface, in: shape)
        .overlay(shape.strokeBorder(Color.suzentLine, lineWidth: 1))
    }
}

/// Pinch or double tap to zoom, drag to pan when zoomed, touch and hold to save or share.
struct ZoomableImage: View {
    let file: URL
    let name: String
    @Binding var zoomed: Bool
    @State private var image: UIImage?
    @State private var scale: CGFloat = 1
    @State private var settledScale: CGFloat = 1
    @State private var offset: CGSize = .zero
    @State private var settledOffset: CGSize = .zero
    @State private var saveNote: String?

    var body: some View {
        ZStack {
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
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .bottom) { SaveNote(text: $saveNote).padding(.bottom, 24) }
        .onChange(of: scale > 1) { _, value in zoomed = value }
        .task { image = await Task.detached(priority: .userInitiated) { downsampledImage(file, maxSide: 2560) }.value }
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
                // A one-finger drag while zoomed pans. At 1x the gesture is not installed, so paging and dismissing win.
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

/// The viewer's fixed controls. `file` is nil until the media on screen has been fetched.
struct ViewerToolbar: View {
    static let height: CGFloat = 44
    let caption: String
    let name: String
    let file: URL?
    /// Gets the file when saving or sharing is the first to need it whole.
    var fetch: (@MainActor () async -> URL?)?
    @Binding var saveNote: String?
    @State private var saving = false
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        HStack(spacing: 4) {
            Button { dismiss() } label: { Image(systemName: "xmark").frame(width: 44, height: 44) }
                .accessibilityLabel(Text("Close"))
            Text(caption).suzentFont(PresentationTokens.typeMeta).lineLimit(1)
            Spacer(minLength: 0)
            if file != nil || fetch != nil {
                Button { Task { await save() } } label: {
                    Image(systemName: "square.and.arrow.down").opacity(saving ? 0 : 1)
                        .overlay { if saving { ProgressView() } }.frame(width: 44, height: 44)
                }.disabled(saving).accessibilityLabel(Text("Save to Photos"))
                ShareFileButton(name: name, file: file, fetch: fetch) {
                    Image(systemName: "square.and.arrow.up").frame(width: 44, height: 44)
                }
            }
        }
        .tint(.white)
        .foregroundStyle(.white).padding(.horizontal, 8)
    }

    private func save() async {
        saving = true
        defer { saving = false }
        var target = file
        if target == nil { target = await fetch?() }
        guard let target else { saveNote = String(localized: "Couldn't save to Photos"); return }
        saveNote = await PhotoSaver.saveNote(target)
    }
}

/// A short confirmation that fades after two seconds.
struct SaveNote: View {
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

/// Adds an image or video to the photo library, asking only for add access.
enum PhotoSaver {
    static func save(_ url: URL) async -> Bool {
        let status = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
        guard status == .authorized || status == .limited else { return false }
        do {
            let movie = UTType(filenameExtension: url.pathExtension)?.conforms(to: .movie) == true
            try await PHPhotoLibrary.shared().performChanges {
                PHAssetCreationRequest.forAsset().addResource(with: movie ? .video : .photo, fileURL: url, options: nil)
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
