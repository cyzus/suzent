import Foundation

/// A file the desktop's agent made or delivered, as the Files tab lists it.
public struct DesktopFile: Sendable, Equatable, Hashable, Identifiable {
    public let id: String
    public let name: String
    public let kind: String
    public let contentType: String
    public let size: Int
    public let modified: Date
    public let projectName: String?
    public let chatId: String?
    public let chatTitle: String?

    public init(id: String, name: String, kind: String, contentType: String, size: Int, modified: Date,
                projectName: String? = nil, chatId: String? = nil, chatTitle: String? = nil) {
        self.id = id; self.name = name; self.kind = kind; self.contentType = contentType; self.size = size
        self.modified = modified; self.projectName = projectName; self.chatId = chatId; self.chatTitle = chatTitle
    }

    init(_ wire: WireApiArtifact) {
        self.init(id: wire.id, name: wire.name, kind: wire.kind, contentType: wire.contentType, size: wire.size,
                  modified: Date(timeIntervalSince1970: wire.modified), projectName: wire.projectName,
                  chatId: wire.chatId, chatTitle: wire.chatTitle)
    }

    /// The same naming and validation the chat's media use, so downloads share one cache layout.
    public var media: MediaItem { MediaItem(id: id, kind: kind, name: name) }
    public var isImage: Bool { kind == "image" }
    public var isVideo: Bool { kind == "video" }
}

/// The same kinds as the desktop's Artifacts page.
public enum DesktopFileFilter: String, CaseIterable, Sendable {
    case all, images, media, files

    public func includes(_ file: DesktopFile) -> Bool {
        switch self {
        case .all: true
        case .images: file.isImage
        case .media: file.kind == "video" || file.kind == "audio"
        case .files: file.kind == "file"
        }
    }
}
