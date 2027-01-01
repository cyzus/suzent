import CryptoKit
import SuzentCore
import SwiftUI

private struct ModelCatalog: Decodable {
    struct Entry: Decodable {
        let size: Int
        let sha256: String
    }

    let base: URL
    let files: [String: Entry]

    static let bundled: ModelCatalog? = {
        guard let url = Bundle.main.url(forResource: "models", withExtension: "json", subdirectory: "TinyASR"),
              let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(ModelCatalog.self, from: data)
    }()
}

enum DictationPack: String, CaseIterable {
    case chinese = "zh.tzf"
    case western = "en-es-it-pt.tzf"

    static let vad = "silero_vad.onnx"
    static let root = URL.applicationSupportDirectory.appending(path: "TinyASR", directoryHint: .isDirectory)
    static func file(_ name: String) -> URL { root.appending(path: name) }

    var label: LocalizedStringKey {
        self == .chinese ? "Chinese · 36 MiB" : "English, Spanish, Italian, Portuguese · 31 MiB"
    }

    static func cached(_ name: String) -> Bool {
        guard let entry = ModelCatalog.bundled?.files[name],
              let values = try? file(name).resourceValues(forKeys: [.fileSizeKey]) else { return false }
        return values.fileSize == entry.size
    }

    var installed: Bool { Self.cached(rawValue) && Self.cached(Self.vad) }

    func remove() throws {
        let fm = FileManager.default
        for name in [rawValue, Self.vad] {
            if name == Self.vad && Self.allCases.contains(where: { Self.cached($0.rawValue) }) { break }
            let url = Self.file(name)
            if fm.fileExists(atPath: url.path) { try fm.removeItem(at: url) }
        }
    }

    func download() async throws {
        guard let catalog = ModelCatalog.bundled else { throw URLError(.fileDoesNotExist) }
        var root = Self.root
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        var flags = URLResourceValues()
        flags.isExcludedFromBackup = true
        try root.setResourceValues(flags)
        for name in [rawValue, Self.vad] where !Self.cached(name) {
            guard let entry = catalog.files[name] else { throw URLError(.fileDoesNotExist) }
            let url = catalog.base.appending(path: name + ".gz")
            let (tmp, response) = try await URLSession.shared.download(from: url)
            defer { try? FileManager.default.removeItem(at: tmp) }
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            let archive = try Data(contentsOf: tmp, options: .mappedIfSafe)
            guard SHA256.hash(data: archive).map({ String(format: "%02x", $0) }).joined() == entry.sha256
            else { throw URLError(.cannotDecodeContentData) }
            let bytes = try RelayGzip.decompress(archive, maxOutputBytes: entry.size)
            guard bytes.count == entry.size else { throw URLError(.cannotDecodeContentData) }
            try Task.checkCancellation()
            try bytes.write(to: Self.file(name), options: .atomic)
        }
    }
}

struct DictationPacks: View {
    var requested: DictationPack? = nil
    var ready: (() -> Void)? = nil
    @State private var busy: DictationPack?
    @State private var failed = false
    @State private var installed = Set(DictationPack.allCases.filter(\.installed))

    var body: some View {
        Section {
            ForEach(requested.map { [$0] } ?? DictationPack.allCases, id: \.self) { pack in
                HStack {
                    Text(pack.label)
                    Spacer()
                    if busy == pack {
                        ProgressView()
                    } else if installed.contains(pack) {
                        if let ready {
                            Button("Start offline dictation", action: ready)
                        } else {
                            Button("Delete", role: .destructive) {
                                do {
                                    try pack.remove()
                                    installed.remove(pack)
                                    failed = false
                                } catch { failed = true }
                            }
                        }
                    } else {
                        Button("Download") { busy = pack }
                    }
                }.disabled(busy != nil)
            }
            if failed { Text("Could not update the offline pack. Try again.").foregroundStyle(.red) }
        } header: {
            Text("Offline dictation")
        } footer: {
            Text("The first download includes an additional 2 MiB for speech detection.")
        }
        .task(id: busy) {
            guard let pack = busy else { return }
            failed = false
            defer { busy = nil }
            do {
                try await pack.download()
                installed.insert(pack)
            } catch {
                try? pack.remove()
                failed = !Task.isCancelled
            }
        }
    }
}
