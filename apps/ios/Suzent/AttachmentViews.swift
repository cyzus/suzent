import SwiftUI
import PhotosUI
import UniformTypeIdentifiers
import SuzentCore

/// Copies picked and captured items into a private staging folder: picker grants
/// lapse, and uploads must declare their length and survive a retried send.
enum AttachmentStaging {
    static var directory: URL {
        FileManager.default.temporaryDirectory.appendingPathComponent("attachments", isDirectory: true)
    }

    static func clear() { try? FileManager.default.removeItem(at: directory) }

    static func mimeType(forName name: String) -> String {
        UTType(filenameExtension: (name as NSString).pathExtension)?.preferredMIMEType ?? "application/octet-stream"
    }

    static func copy(_ source: URL, name: String? = nil) throws -> PendingAttachment {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let filename = name ?? source.lastPathComponent
        let target = directory.appendingPathComponent(UUID().uuidString).appendingPathExtension(source.pathExtension)
        try FileManager.default.copyItem(at: source, to: target)
        return PendingAttachment(url: target, name: filename, mimeType: mimeType(forName: filename))
    }

    static func jpeg(_ data: Data, name: String) throws -> PendingAttachment {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let target = directory.appendingPathComponent(UUID().uuidString).appendingPathExtension("jpg")
        try data.write(to: target)
        return PendingAttachment(url: target, name: name, mimeType: "image/jpeg")
    }

    static func timestamp() -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        return formatter.string(from: Date())
    }

    static func cameraName(_ fileExtension: String) -> String { "camera-\(timestamp()).\(fileExtension)" }

    /// Photos hands out HEIC; vision models and the desktop expect JPEG.
    static func jpegData(_ data: Data) -> Data? {
        UIImage(data: data)?.jpegData(compressionQuality: 0.85)
    }

    static func load(_ items: [PhotosPickerItem]) async throws -> [PendingAttachment] {
        var staged: [PendingAttachment] = []
        let stamp = "photo-\(timestamp())"
        for (index, item) in items.enumerated() {
            if item.supportedContentTypes.contains(where: { $0.conforms(to: .movie) }),
               let movie = try await item.loadTransferable(type: StagedMovie.self) {
                staged.append(movie.attachment)
            } else if let data = try await item.loadTransferable(type: Data.self), let jpeg = jpegData(data) {
                staged.append(try self.jpeg(jpeg, name: "\(stamp)-\(index + 1).jpg"))
            } else {
                throw CocoaError(.fileReadCorruptFile)
            }
        }
        return staged
    }

    static func load(_ urls: [URL]) throws -> [PendingAttachment] {
        try urls.map { url in
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            return try copy(url)
        }
    }
}

struct StagedMovie: Transferable, Sendable {
    let attachment: PendingAttachment

    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(importedContentType: .movie) { received in
            StagedMovie(attachment: try AttachmentStaging.copy(received.file))
        }
    }
}

struct CameraPicker: UIViewControllerRepresentable {
    let completion: (PendingAttachment?) -> Void

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.mediaTypes = [UTType.image.identifier]
        picker.cameraCaptureMode = .photo
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ controller: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(completion: completion) }

    @MainActor final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let completion: (PendingAttachment?) -> Void
        init(completion: @escaping (PendingAttachment?) -> Void) { self.completion = completion }

        func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            if let image = info[.originalImage] as? UIImage, let data = image.jpegData(compressionQuality: 0.85) {
                completion(try? AttachmentStaging.jpeg(data, name: AttachmentStaging.cameraName("jpg")))
            } else { completion(nil) }
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) { completion(nil) }
    }
}

/// The + sheet. The pickers hang off this always-present view, not the sheet: a picker can only open once the
/// sheet has finished closing, so the choice waits in `pending` until then.
struct AttachmentPanel: View {
    var model: MobileModel
    @Binding var expanded: Bool
    private enum Source { case camera, photos, files }
    @State private var pending: Source?
    @State private var showCamera = false
    @State private var showPhotos = false
    @State private var showFiles = false
    @State private var photoItems: [PhotosPickerItem] = []

    var body: some View {
        Color.clear.frame(width: 0, height: 0).accessibilityHidden(true)
        .sheet(isPresented: $expanded, onDismiss: openPending) {
            VStack(alignment: .leading, spacing: PresentationTokens.spaceMedium) {
                Text("Add attachment").suzentFont(PresentationTokens.typeSection, weight: .bold)
                HStack(alignment: .top, spacing: 12) {
                    attachmentOption("Photos and videos", icon: "photo", source: .photos)
                    if UIImagePickerController.isSourceTypeAvailable(.camera) {
                        attachmentOption("Camera", icon: "camera", source: .camera)
                    }
                    attachmentOption("Files", icon: "doc", source: .files)
                }
                Spacer(minLength: 0)
            }
            .padding(PresentationTokens.spacePage).padding(.top, PresentationTokens.spaceSmall)
            .presentationDetents([.height(210)])
            .presentationDragIndicator(.visible)
            .presentationCornerRadius(MobileRadius.sheet)
            .presentationBackground(Color.suzentSurface)
        }
        .photosPicker(isPresented: $showPhotos, selection: $photoItems,
                      maxSelectionCount: max(1, maxAttachments - model.attachments.count),
                      matching: .any(of: [.images, .videos]))
        .onChange(of: photoItems) { _, items in
            guard !items.isEmpty else { return }
            photoItems = []
            Task { await model.stage { try await AttachmentStaging.load(items) } }
        }
        .fileImporter(isPresented: $showFiles, allowedContentTypes: [.item], allowsMultipleSelection: true) { result in
            guard case .success(let urls) = result, !urls.isEmpty else { return }
            Task { await model.stage { try AttachmentStaging.load(urls) } }
        }
        .fullScreenCover(isPresented: $showCamera) {
            CameraPicker { attachment in
                showCamera = false
                if let attachment { Task { await model.stage { [attachment] } } }
            }.ignoresSafeArea()
        }
    }

    private func openPending() {
        switch pending {
        case .camera: showCamera = true
        case .photos: showPhotos = true
        case .files: showFiles = true
        case nil: break
        }
        pending = nil
    }

    private func attachmentOption(_ label: LocalizedStringKey, icon: String, source: Source) -> some View {
        Button {
            pending = source
            expanded = false
        } label: {
            VStack(spacing: 8) {
                let tile = RoundedRectangle(cornerRadius: 14, style: .continuous)
                Image(systemName: icon).font(.system(size: 24, weight: .regular))
                    .frame(width: 56, height: 56).background(Color.suzentSelection, in: tile)
                    .overlay(tile.strokeBorder(Color.suzentLine, lineWidth: 1))
                Text(label).suzentFont(PresentationTokens.typeCaption).foregroundStyle(Color.suzentMuted).multilineTextAlignment(.center)
            }.frame(maxWidth: .infinity, minHeight: 80)
        }
        .buttonStyle(.plain).foregroundStyle(Color.suzentText)
        .frame(maxWidth: .infinity)
    }
}

struct AttachmentChip: View {
    let name: String
    let mimeType: String
    var foreground: Color = .primary
    var preview: URL?
    var onRemove: (() -> Void)?
    @State private var thumbnail: UIImage?

    private var symbol: String {
        if mimeType.hasPrefix("image/") { return "photo" }
        if mimeType.hasPrefix("video/") { return "video" }
        return "doc"
    }

    var body: some View {
        HStack(spacing: 6) {
            if let thumbnail {
                Image(uiImage: thumbnail).resizable().scaledToFill().frame(width: 28, height: 28)
                    .clipShape(RoundedRectangle(cornerRadius: MobileRadius.badge, style: .continuous)).accessibilityHidden(true)
            } else {
                Image(systemName: symbol).font(.system(size: 12)).accessibilityHidden(true)
            }
            Text(name).suzentFont(PresentationTokens.typeCaption).lineLimit(1).truncationMode(.middle).frame(maxWidth: 180, alignment: .leading)
            if let onRemove {
                Button(action: onRemove) { Image(systemName: "xmark").font(.system(size: 11, weight: .bold)).frame(minWidth: 28, minHeight: 28) }
                    .buttonStyle(.plain)
                    .accessibilityLabel(String(localized: "Remove \(name)"))
            }
        }
        .foregroundStyle(foreground)
        .padding(.leading, thumbnail == nil ? 10 : 4).padding(.trailing, 10).padding(.vertical, thumbnail == nil ? 6 : 4)
        .overlay(RoundedRectangle(cornerRadius: MobileRadius.control, style: .continuous).strokeBorder(foreground.opacity(0.35), lineWidth: 1))
        .task(id: preview) {
            guard let preview, mimeType.hasPrefix("image/") else { thumbnail = nil; return }
            thumbnail = await Task.detached(priority: .utility) {
                UIImage(contentsOfFile: preview.path)?.preparingThumbnail(of: CGSize(width: 84, height: 84))
            }.value
        }
    }
}

struct PendingAttachmentStrip: View {
    var model: MobileModel

    var body: some View {
        if !model.attachments.isEmpty {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(model.attachments) { attachment in
                        AttachmentChip(name: attachment.name, mimeType: attachment.mimeType, preview: attachment.url) { model.removeAttachment(attachment) }
                            .disabled(model.busy)
                    }
                }
            }
        }
    }
}
