import PDFKit
import QuickLook
import SwiftUI
import SuzentCore

/// Every file the agent made that this phone may see, across conversations.
struct FilesTabView: View {
    let model: MobileModel
    let openChat: (Chat) -> Void
    @State private var filter: DesktopFileFilter = .all
    @State private var previewing: DesktopFile?
    @State private var viewing: DesktopFile?

    private var shown: [DesktopFile] { model.desktopFiles.filter(filter.includes) }

    var body: some View {
        VStack(spacing: 0) {
            // Left-aligned like the Chats and Inbox tabs.
            VStack(alignment: .leading, spacing: 2) {
                Text("Files").suzentFont(24, weight: .bold).accessibilityAddTraits(.isHeader)
                if let desktop = model.activeDesktop, !model.isDemo {
                    Text(desktop.name).suzentFont(11).foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
            }.frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 20).padding(.top, 10).padding(.bottom, 6)
            // Shown while loading too, so the list doesn't jump down when the files arrive.
            if !model.desktopFilesLoaded || !model.desktopFiles.isEmpty {
                SuzentTextTabs(options: DesktopFileFilter.allCases, selection: $filter) { title($0) }
                    .padding(.horizontal, 8)
            }
            ScrollView {
                if !model.desktopFilesLoaded {
                    FilesLoading(filter: filter)
                } else if shown.isEmpty {
                    empty.frame(maxWidth: .infinity).padding(.top, 80)
                } else {
                    LazyVStack(alignment: .leading, spacing: 0) {
                        // Each day shows its pictures and videos as thumbnails first, then its documents as rows.
                        ForEach(fileDayGroups(shown)) { group in
                            Text(fileDayHeading(group.day)).suzentFont(13, weight: .semibold).foregroundStyle(Color.suzentMuted)
                                .padding(.leading, 4).padding(.top, 16).padding(.bottom, 8).accessibilityAddTraits(.isHeader)
                            if !group.visuals.isEmpty {
                                LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 0) {
                                    ForEach(group.visuals) { file in
                                        VisualTile(file: file, model: model) { viewing = file }
                                    }
                                }
                            }
                            ForEach(Array(group.documents.enumerated()), id: \.element.id) { index, file in
                                DocumentRow(file: file, divider: index > 0) { previewing = file }
                            }
                        }
                    }.padding(.horizontal, 16).padding(.bottom, 24)
                }
            }
            .refreshable { await model.refreshDesktopFiles() }
        }
        .background(Color.suzentBackground)
        .task { await model.refreshDesktopFiles() }
        .sheet(item: $previewing) { file in
            DocumentPreviewSheet(file: file, model: model, openChat: open)
        }
        .fullScreenCover(item: $viewing) { file in
            if file.isVideo { VideoPreview(file: file, model: model, openChat: open) }
            else { ImagePreview(file: file, model: model, openChat: open) }
        }
    }

    @ViewBuilder private var empty: some View {
        if model.desktopFilesFailed {
            ContentUnavailableView("Couldn't load files", systemImage: "exclamationmark.triangle",
                                   description: Text("Pull down to try again."))
        } else if !model.artifactsSupported {
            ContentUnavailableView("No files yet", systemImage: "doc.on.doc",
                                   description: Text("Update Suzent on your computer to see its files here."))
        } else if model.desktopFiles.isEmpty {
            ContentUnavailableView("No files yet", systemImage: "doc.on.doc",
                                   description: Text("Images, documents and other files Suzent makes will appear here."))
        } else {
            ContentUnavailableView(emptyTitle, systemImage: emptySymbol,
                                   description: Text("Try another filter."))
        }
    }

    private var emptyTitle: LocalizedStringKey {
        switch filter {
        case .images: "No images"
        case .media: "No video or audio"
        case .all, .files: "No files"
        }
    }

    private var emptySymbol: String {
        switch filter {
        case .images: "photo"
        case .media: "film"
        case .all, .files: "doc"
        }
    }

    private func title(_ filter: DesktopFileFilter) -> LocalizedStringKey {
        switch filter {
        case .all: "All"
        case .images: "Images"
        case .media: "Video and audio"
        case .files: "Files"
        }
    }

    private func open(_ file: DesktopFile) {
        guard let id = file.chatId else { return }
        previewing = nil
        viewing = nil
        openChat(Chat(id: id, title: file.chatTitle ?? ""))
    }
}

/// A placeholder day while the first list loads, shaped like the real one for the chosen filter.
private struct FilesLoading: View {
    let filter: DesktopFileFilter

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            line(64, 12).padding(.leading, 4).padding(.top, 18).padding(.bottom, 10)
            if filter != .files {
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 0) {
                    ForEach(0..<(filter == .images ? 6 : 2), id: \.self) { _ in
                        VStack(alignment: .leading, spacing: 0) {
                            SuzentShimmer(shape: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
                                .aspectRatio(1.2, contentMode: .fit)
                            line(110, 11).padding(.top, 10)
                            line(76, 9).padding(.top, 7)
                        }.padding(.bottom, 15)
                    }
                }
            }
            if filter != .images {
                ForEach(0..<(filter == .files ? 7 : 4), id: \.self) { index in
                    HStack(spacing: 12) {
                        line(22, 22)
                        VStack(alignment: .leading, spacing: 8) {
                            line(index.isMultiple(of: 2) ? 210 : 165, 13)
                            line(index.isMultiple(of: 2) ? 120 : 135, 10)
                        }
                    }.padding(.leading, 4).padding(.vertical, 13)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 16)
        .accessibilityElement(children: .ignore).accessibilityLabel("Loading files")
    }

    private func line(_ width: CGFloat, _ height: CGFloat) -> some View {
        SuzentShimmer(shape: RoundedRectangle(cornerRadius: 4)).frame(width: width, height: height)
    }
}

private func fileDetail(_ file: DesktopFile) -> String {
    Int64(file.size).formatted(.byteCount(style: .file))
}

private func fileMeta(_ file: DesktopFile) -> String {
    [fileDetail(file), file.chatTitle].compactMap { $0 }.joined(separator: " · ")
}

/// A day's files, pictures and videos split from documents so each lays out its own way.
private struct FileDayGroup: Identifiable {
    let day: Date
    var visuals: [DesktopFile] = []
    var documents: [DesktopFile] = []
    var id: Date { day }
}

private func fileDayGroups(_ files: [DesktopFile], calendar: Calendar = .current) -> [FileDayGroup] {
    var groups: [FileDayGroup] = []
    var index: [Date: Int] = [:]
    for file in files {
        let day = calendar.startOfDay(for: file.modified)
        let at = index[day] ?? {
            groups.append(FileDayGroup(day: day))
            index[day] = groups.count - 1
            return groups.count - 1
        }()
        if file.isImage || file.isVideo { groups[at].visuals.append(file) } else { groups[at].documents.append(file) }
    }
    return groups
}

private func fileDayHeading(_ day: Date, calendar: Calendar = .current) -> String {
    if calendar.isDateInToday(day) { return String(localized: "Today") }
    if calendar.isDateInYesterday(day) { return String(localized: "Yesterday") }
    let date = calendar.isDate(day, equalTo: .now, toGranularity: .year)
        ? day.formatted(.dateTime.month(.abbreviated).day())
        : day.formatted(.dateTime.year().month(.abbreviated).day())
    return "\(date) · \(day.formatted(.dateTime.weekday(.abbreviated)))"
}

/// A type's cover colour as ink: the pale cover itself on dark, deepened to stay readable on light.
private func fileTypeTint(_ ext: String) -> Color {
    let cover = (PresentationTokens.fileCovers[ext] ?? PresentationTokens.fileCovers["default"]!).light
    return Color(uiColor: UIColor { traits in
        let scale: CGFloat = traits.userInterfaceStyle == .dark ? 1 : 0.45
        return UIColor(red: CGFloat((cover >> 16) & 255) / 255 * scale, green: CGFloat((cover >> 8) & 255) / 255 * scale,
                       blue: CGFloat(cover & 255) / 255 * scale, alpha: 1)
    })
}

private func documentSymbol(_ ext: String) -> String {
    switch ext {
    case "pdf": "doc.richtext"
    case "csv", "xls", "xlsx", "tsv": "tablecells"
    case "md", "txt", "rtf", "doc", "docx": "doc.text"
    case "zip", "gz", "tar", "7z": "doc.zipper"
    case "mp3", "wav", "m4a", "aac", "ogg", "flac", "opus": "waveform"
    case "mp4", "mov", "m4v", "webm": "film"
    case "html", "json", "py", "js", "ts", "swift", "css", "svg": "chevron.left.forwardslash.chevron.right"
    default: "doc"
    }
}

/// One picture or video: its thumbnail in a hairline frame, then its name and the chat that made it.
private struct VisualTile: View {
    let file: DesktopFile
    let model: MobileModel
    let open: () -> Void
    @State private var thumbnail: UIImage?
    @State private var video: VideoCover?
    @State private var failed = false

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
        Button(action: open) {
            VStack(alignment: .leading, spacing: 2) {
                Color.suzentSurface.aspectRatio(1.2, contentMode: .fit)
                    .overlay { cover }
                    .overlay { if file.isVideo { VideoBadges(duration: video?.duration) } }
                    .clipShape(shape)
                    .overlay(shape.strokeBorder(Color.suzentHairline, lineWidth: 1))
                Text(file.name).suzentFont(PresentationTokens.typeCaption, weight: .medium)
                    .lineLimit(1).truncationMode(.middle).padding(.top, 6)
                Text(fileMeta(file)).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                    .foregroundStyle(Color.suzentMuted).lineLimit(1)
            }
            .padding(.bottom, 12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(file.name))
        .accessibilityValue(Text(verbatim: fileMeta(file)))
        .accessibilityAddTraits(.isButton)
        .task(id: file.id) {
            guard thumbnail == nil, video == nil else { return }
            if file.isVideo {
                let loaded = await model.desktopVideoCover(file)
                guard !Task.isCancelled else { return }
                withAnimation(.easeInOut(duration: 0.22)) {
                    video = loaded
                    failed = loaded == nil
                }
                return
            }
            let loaded = await model.desktopThumbnail(file, maxSide: 480)
            guard !Task.isCancelled else { return }
            withAnimation(.easeInOut(duration: 0.22)) {
                thumbnail = loaded
                failed = loaded == nil
            }
        }
    }

    @ViewBuilder private var cover: some View {
        if let video {
            VideoCoverImage(cover: video).transition(.opacity)
        } else if let thumbnail {
            Image(uiImage: thumbnail).resizable().scaledToFill()
                .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity)
                .transition(.opacity)
        } else if failed {
            // The play mark already stands in for a video without a cover.
            Image(systemName: "photo").opacity(file.isVideo ? 0 : 1).font(.system(size: 24, weight: .light)).foregroundStyle(Color.suzentMuted)
                .transition(.opacity)
        } else {
            SuzentShimmer(shape: Rectangle()).transition(.opacity)
        }
    }
}

/// One document: a line icon in its type's colour, its name, then type, size and the chat that made it.
private struct DocumentRow: View {
    let file: DesktopFile
    let divider: Bool
    let open: () -> Void

    var body: some View {
        let ext = String(file.media.fileExtension.prefix(4))
        let tint = fileTypeTint(ext)
        Button(action: open) {
            HStack(spacing: 12) {
                Image(systemName: documentSymbol(file.media.fileExtension)).font(.system(size: 19, weight: .light))
                    .foregroundStyle(tint).frame(width: 22, height: 22)
                VStack(alignment: .leading, spacing: 2) {
                    Text(file.name).suzentFont(15, weight: .medium).foregroundStyle(Color.suzentText)
                        .lineLimit(1).truncationMode(.middle)
                    HStack(spacing: 0) {
                        if !ext.isEmpty {
                            Text(verbatim: "\(ext.uppercased()) · ").suzentFont(PresentationTokens.typeLabel, weight: .semibold)
                                .foregroundStyle(tint)
                        }
                        Text(fileMeta(file)).suzentFont(PresentationTokens.typeLabel).monospacedDigit()
                            .foregroundStyle(Color.suzentMuted)
                    }.lineLimit(1)
                }.frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.leading, 4).padding(.vertical, 11)
            .overlay(alignment: .top) {
                if divider { Rectangle().fill(Color.suzentHairline).frame(height: 1).padding(.leading, 38) }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(file.name))
        .accessibilityValue(Text(verbatim: fileMeta(file)))
        .accessibilityAddTraits(.isButton)
    }
}

/// A document's type on its cover colour, as the preview sheet's header.
private struct DocumentStamp: View {
    let file: DesktopFile
    let size: CGFloat

    var body: some View {
        let ext = file.media.fileExtension
        Image(systemName: documentSymbol(ext)).font(.system(size: size * 0.42, weight: .light))
            .foregroundStyle(Color.suzentText)
            .frame(width: size, height: size)
            .background(Color.suzentFileCover(ext), in: RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
            .accessibilityHidden(true)
    }
}

/// The two actions every preview offers, so the image and document previews read the same.
private struct PreviewActions: View {
    let file: DesktopFile
    let url: URL?
    let dark: Bool
    let openChat: (DesktopFile) -> Void

    var body: some View {
        HStack(spacing: 12) {
            if let url {
                ShareLink(item: url) { action("Share", "square.and.arrow.up") }
            } else {
                action("Share", "square.and.arrow.up").opacity(PresentationTokens.disabledAlpha)
            }
            if file.chatId != nil {
                Button { openChat(file) } label: { action("Open conversation", "bubble.left") }
            }
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 16).padding(.vertical, 10)
    }

    private func action(_ title: LocalizedStringKey, _ symbol: String) -> some View {
        Label(title, systemImage: symbol)
            .suzentFont(PresentationTokens.typeCaption, weight: .semibold)
            .foregroundStyle(dark ? Color.white : Color.suzentText)
            .frame(maxWidth: .infinity, minHeight: 44)
            .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous)
                .strokeBorder(dark ? Color.white : Color.suzentOutline, lineWidth: 1.5))
            .contentShape(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous))
    }
}

private struct ImagePreview: View {
    let file: DesktopFile
    let model: MobileModel
    let openChat: (DesktopFile) -> Void
    @State private var url: URL?
    @State private var failed = false
    @State private var zoomed = false

    var body: some View {
        ImmersiveViewer(canDrag: !zoomed) {
            if let url {
                ZoomableImage(file: url, name: file.name, zoomed: $zoomed)
            } else if failed {
                Text("\(file.name) can't be opened. It may have been moved or deleted on your computer.")
                    .suzentFont(PresentationTokens.typeCaption).multilineTextAlignment(.center)
                    .foregroundStyle(.white).padding(24)
            } else {
                ProgressView().tint(.white)
            }
        } toolbar: { saveNote in
            ViewerToolbar(caption: file.name, name: file.name, file: url, saveNote: saveNote)
        } footer: {
            PreviewActions(file: file, url: url, dark: true, openChat: openChat)
        }
        .task(id: file.id) {
            url = await model.desktopFileURL(file)
            failed = url == nil
        }
    }
}

/// A video full screen: its cover and the download's progress, then the player.
private struct VideoPreview: View {
    let file: DesktopFile
    let model: MobileModel
    let openChat: (DesktopFile) -> Void
    @State private var url: URL?
    @State private var cover: VideoCover?
    @State private var progress: Double = 0
    @State private var failed = false

    var body: some View {
        ImmersiveViewer(canDrag: true) {
            Group {
                if let url {
                    VideoStage(file: url, name: file.name, cover: cover, autoplay: true)
                } else {
                    VStack(spacing: 14) {
                        if failed {
                            Text("\(file.name) can't be opened. It may have been moved or deleted on your computer.")
                                .suzentFont(PresentationTokens.typeCaption).multilineTextAlignment(.center)
                            Button("Try again") { Task { await download() } }
                                .suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                        } else {
                            ProgressView(value: progress).tint(.white).frame(maxWidth: 220)
                            Text("Downloading \(Int(progress * 100))% of \(fileDetail(file))")
                                .suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                        }
                    }
                    .foregroundStyle(.white).padding(24).frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background {
                        if let cover { Image(uiImage: cover.image).resizable().scaledToFit().opacity(0.5) }
                    }
                }
            }.padding(.top, ViewerToolbar.height)
        } toolbar: { saveNote in
            ViewerToolbar(caption: file.name, name: file.name, file: url, saveNote: saveNote)
        } footer: {
            PreviewActions(file: file, url: url, dark: true, openChat: openChat)
        }
        .task(id: file.id) { cover = await model.desktopVideoCover(file) }
        .task(id: file.id) { await download() }
    }

    private func download() async {
        failed = false
        progress = 0
        url = await model.desktopFileURL(file) { value in
            Task { @MainActor in progress = max(progress, value) }
        }
        failed = url == nil
    }
}

private struct DocumentPreviewSheet: View {
    let file: DesktopFile
    let model: MobileModel
    let openChat: (DesktopFile) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var url: URL?
    @State private var progress: Double = 0
    @State private var failed = false

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                Rectangle().fill(Color.suzentLine).frame(height: 1)
                Group {
                    if let url, url.pathExtension.lowercased() == "pdf" {
                        PDFPreview(url: url).accessibilityLabel(Text(file.name))
                    } else if let url {
                        QuickLookPreview(url: url).accessibilityLabel(Text(file.name))
                    } else {
                        VStack(spacing: 14) {
                            DocumentStamp(file: file, size: 64)
                            Text(file.name).suzentFont(PresentationTokens.typeChat, weight: .semibold)
                                .multilineTextAlignment(.center).lineLimit(3)
                            if failed {
                                Text("\(file.name) can't be opened. It may have been moved or deleted on your computer.")
                                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                                    .multilineTextAlignment(.center)
                                Button("Try again") { Task { await download() } }
                                    .suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                            } else {
                                ProgressView(value: progress).tint(Color.suzentText).frame(maxWidth: 220)
                                Text("Downloading \(Int(progress * 100))% of \(fileDetail(file))")
                                    .suzentFont(PresentationTokens.typeMeta).monospacedDigit().foregroundStyle(Color.suzentMuted)
                            }
                        }.padding(24).frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                Rectangle().fill(Color.suzentLine).frame(height: 1)
                PreviewActions(file: file, url: url, dark: false, openChat: openChat)
            }
            .background(Color.suzentBackground)
            .navigationTitle(file.name).navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
        .tint(Color.suzentText)
        .task(id: file.id) { await download() }
    }

    private func download() async {
        failed = false
        progress = 0
        url = await model.desktopFileURL(file) { value in
            Task { @MainActor in progress = max(progress, value) }
        }
        failed = url == nil
    }
}

/// PDFKit draws PDFs in place; Quick Look embedded in a sheet leaves them blank.
private struct PDFPreview: UIViewRepresentable {
    let url: URL

    func makeUIView(context: Context) -> PDFView {
        let view = PDFView()
        view.autoScales = true
        view.backgroundColor = .clear
        view.document = PDFDocument(url: url)
        return view
    }

    func updateUIView(_ view: PDFView, context: Context) {
        if view.document?.documentURL != url { view.document = PDFDocument(url: url) }
    }
}

/// Quick Look inside the sheet, so the preview keeps Suzent's own actions under it.
private struct QuickLookPreview: UIViewControllerRepresentable {
    let url: URL

    func makeCoordinator() -> Coordinator { Coordinator(url: url) }

    func makeUIViewController(context: Context) -> QLPreviewController {
        let controller = QLPreviewController()
        controller.dataSource = context.coordinator
        return controller
    }

    func updateUIViewController(_ controller: QLPreviewController, context: Context) {
        guard context.coordinator.url != url else { return }
        context.coordinator.url = url
        controller.reloadData()
    }

    final class Coordinator: NSObject, QLPreviewControllerDataSource {
        var url: URL
        init(url: URL) { self.url = url }
        func numberOfPreviewItems(in controller: QLPreviewController) -> Int { 1 }
        func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> any QLPreviewItem { url as NSURL }
    }
}
