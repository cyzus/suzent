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
    @State private var viewingImage: DesktopFile?

    private var shown: [DesktopFile] { model.desktopFiles.filter(filter.includes) }

    var body: some View {
        VStack(spacing: 0) {
            Text("Files").suzentFont(18, weight: .bold).frame(maxWidth: .infinity, minHeight: 60)
                .accessibilityAddTraits(.isHeader)
            Rectangle().fill(Color.suzentLine).frame(height: 1)
            if !model.desktopFiles.isEmpty {
                SuzentSegmentedTabs(options: DesktopFileFilter.allCases, selection: $filter) { title($0) }
                    .padding(.horizontal, 16).padding(.vertical, 10)
                Rectangle().fill(Color.suzentLine).frame(height: 1)
            }
            ScrollView {
                if shown.isEmpty {
                    empty.frame(maxWidth: .infinity).padding(.top, 80)
                } else {
                    LazyVGrid(columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                        ForEach(shown) { file in
                            FileCard(file: file, model: model) {
                                if file.isImage { viewingImage = file } else { previewing = file }
                            }
                        }
                    }.padding(16)
                }
            }
            .refreshable { await model.refreshDesktopFiles() }
        }
        .background(Color.suzentBackground)
        .task { await model.refreshDesktopFiles() }
        .sheet(item: $previewing) { file in
            DocumentPreviewSheet(file: file, model: model, openChat: open)
        }
        .fullScreenCover(item: $viewingImage) { file in
            ImagePreview(file: file, model: model, openChat: open)
        }
    }

    @ViewBuilder private var empty: some View {
        if !model.desktopFilesLoaded {
            ProgressView()
        } else if model.desktopFilesFailed {
            ContentUnavailableView("Couldn't load files", systemImage: "exclamationmark.triangle",
                                   description: Text("Pull down to try again."))
        } else if !model.artifactsSupported {
            ContentUnavailableView("No files yet", systemImage: "doc.on.doc",
                                   description: Text("Update Suzent on your computer to see its files here."))
        } else if model.desktopFiles.isEmpty {
            ContentUnavailableView("No files yet", systemImage: "doc.on.doc",
                                   description: Text("Images, documents and other files Suzent makes will appear here."))
        } else {
            ContentUnavailableView(filter == .images ? "No images" : "No documents",
                                   systemImage: filter == .images ? "photo" : "doc",
                                   description: Text("Try another filter."))
        }
    }

    private func title(_ filter: DesktopFileFilter) -> LocalizedStringKey {
        switch filter {
        case .all: "All"
        case .images: "Images"
        case .documents: "Documents"
        }
    }

    private func open(_ file: DesktopFile) {
        guard let id = file.chatId else { return }
        previewing = nil
        viewingImage = nil
        openChat(Chat(id: id, title: file.chatTitle ?? ""))
    }
}

private func fileDetail(_ file: DesktopFile) -> String {
    Int64(file.size).formatted(.byteCount(style: .file))
}

private struct FileCard: View {
    let file: DesktopFile
    let model: MobileModel
    let open: () -> Void
    @State private var thumbnail: UIImage?
    @State private var failed = false

    var body: some View {
        Button(action: open) {
            VStack(alignment: .leading, spacing: 0) {
                cover.frame(height: 116).frame(maxWidth: .infinity).clipped()
                Rectangle().fill(Color.suzentOutline).frame(height: 2)
                VStack(alignment: .leading, spacing: 3) {
                    Text(file.name).suzentFont(PresentationTokens.typeCaption, weight: .semibold)
                        .lineLimit(1).truncationMode(.middle)
                    Text(fileDetail(file)).suzentFont(PresentationTokens.typeMeta).monospacedDigit()
                        .foregroundStyle(Color.suzentMuted).lineLimit(1)
                    Label {
                        Text(file.chatTitle ?? String(localized: "Project library")).lineLimit(1)
                    } icon: {
                        Image(systemName: file.chatId == nil ? "folder" : "bubble.left")
                    }
                    .labelStyle(.titleAndIcon)
                    .suzentFont(PresentationTokens.typeMeta).foregroundStyle(Color.suzentMuted)
                }.padding(10).frame(maxWidth: .infinity, alignment: .leading)
            }
            .background(Color.suzentSurface)
            .overlay(Rectangle().strokeBorder(Color.suzentOutline, lineWidth: 2))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(file.name))
        .accessibilityValue(Text(verbatim: "\(fileDetail(file)), \(file.chatTitle ?? String(localized: "Project library"))"))
        .accessibilityAddTraits(.isButton)
        .task(id: file.id) {
            guard file.isImage, thumbnail == nil else { return }
            guard let url = await model.desktopFileURL(file), !Task.isCancelled else { failed = true; return }
            thumbnail = await Task.detached(priority: .utility) { downsampledImage(url, maxSide: 420) }.value
            failed = thumbnail == nil
        }
    }

    @ViewBuilder private var cover: some View {
        if file.isImage {
            ZStack {
                Color.suzentBackground
                if let thumbnail {
                    Image(uiImage: thumbnail).resizable().scaledToFill()
                        .frame(minWidth: 0, maxWidth: .infinity, minHeight: 0, maxHeight: .infinity)
                } else if failed {
                    Image(systemName: "photo").foregroundStyle(Color.suzentMuted)
                } else {
                    ProgressView()
                }
            }
        } else {
            DocumentStamp(file: file, size: 54)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color.suzentBackground)
        }
    }
}

/// The colored extension badge documents carry in chat, larger.
private struct DocumentStamp: View {
    let file: DesktopFile
    let size: CGFloat

    var body: some View {
        let ext = file.media.fileExtension
        VStack(spacing: 4) {
            Image(systemName: symbol(ext)).font(.system(size: size * 0.38, weight: .semibold))
            Text(verbatim: ".\(ext)".uppercased())
                .font(.system(size: size * 0.2, weight: .bold, design: .monospaced))
                .lineLimit(1).minimumScaleFactor(0.6)
        }
        .foregroundStyle(Color.suzentText)
        .frame(width: size, height: size * 1.2)
        .background(Color.suzentFileCover(ext))
        .overlay(Rectangle().strokeBorder(Color.suzentOutline, lineWidth: 2))
        .accessibilityHidden(true)
    }

    private func symbol(_ ext: String) -> String {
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
            .overlay(Rectangle().strokeBorder(dark ? Color.white : Color.suzentOutline, lineWidth: 2))
            .contentShape(Rectangle())
    }
}

private struct ImagePreview: View {
    let file: DesktopFile
    let model: MobileModel
    let openChat: (DesktopFile) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var url: URL?
    @State private var failed = false

    var body: some View {
        VStack(spacing: 0) {
            ZStack {
                Color.black
                if let url {
                    ImageViewer(file: url, name: file.name, caption: file.name)
                } else {
                    VStack {
                        HStack {
                            Button { dismiss() } label: { Image(systemName: "xmark").frame(width: 44, height: 44) }
                                .accessibilityLabel(Text("Close"))
                            Spacer()
                        }.padding(.horizontal, 8)
                        Spacer()
                        if failed {
                            Text("\(file.name) can't be opened. It may have been moved or deleted on your computer.")
                                .suzentFont(PresentationTokens.typeCaption).multilineTextAlignment(.center).padding(24)
                        } else {
                            ProgressView().tint(.white)
                        }
                        Spacer()
                    }.foregroundStyle(.white)
                }
            }
            PreviewActions(file: file, url: url, dark: true, openChat: openChat).background(Color.black)
        }
        .background(Color.black.ignoresSafeArea())
        .task(id: file.id) {
            url = await model.desktopFileURL(file)
            failed = url == nil
        }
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
                            DocumentStamp(file: file, size: 72)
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
