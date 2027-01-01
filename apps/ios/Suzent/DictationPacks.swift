import CryptoKit
import SuzentCore
import SwiftUI

private struct ModelCatalog: Decodable {
    struct Entry: Decodable {
        let size: Int
        let archiveSize: Int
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

private struct PackProgress: Sendable {
    enum Stage: Sendable { case downloading, verifying, unpacking }
    let received: Int
    let total: Int
    var stage: Stage = .downloading

    var label: LocalizedStringKey {
        switch stage {
        case .downloading: "Downloading…"
        case .verifying: "Verifying…"
        case .unpacking: "Unpacking…"
        }
    }
}

private final class PackDownloadDelegate: NSObject, URLSessionDownloadDelegate {
    let report: @Sendable (Int) -> Void

    init(report: @escaping @Sendable (Int) -> Void) { self.report = report }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask,
                    didWriteData bytesWritten: Int64, totalBytesWritten: Int64,
                    totalBytesExpectedToWrite: Int64) {
        if totalBytesWritten / 65536 != (totalBytesWritten - bytesWritten) / 65536 {
            report(Int(totalBytesWritten))
        }
    }

    // The async download API returns the temporary URL to the caller.
    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {}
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

    fileprivate func download(report: @escaping @MainActor @Sendable (PackProgress) -> Void) async throws {
        guard let catalog = ModelCatalog.bundled else { throw URLError(.fileDoesNotExist) }
        var root = Self.root
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        var flags = URLResourceValues()
        flags.isExcludedFromBackup = true
        try root.setResourceValues(flags)
        let pending = [rawValue, Self.vad].filter { !Self.cached($0) }
        let total = pending.compactMap { catalog.files[$0]?.archiveSize }.reduce(0, +)
        var received = 0
        for name in pending {
            guard let entry = catalog.files[name] else { throw URLError(.fileDoesNotExist) }
            let url = catalog.base.appending(path: name + ".gz")
            let offset = received
            await report(PackProgress(received: offset, total: total))
            let delegate = PackDownloadDelegate { count in
                guard count < entry.archiveSize else { return }
                Task { @MainActor in report(PackProgress(received: offset + count, total: total)) }
            }
            let (tmp, response) = try await URLSession.shared.download(from: url, delegate: delegate)
            defer { try? FileManager.default.removeItem(at: tmp) }
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw URLError(.badServerResponse) }
            let archive = try Data(contentsOf: tmp, options: .mappedIfSafe)
            guard archive.count == entry.archiveSize else { throw URLError(.cannotDecodeContentData) }
            received += archive.count
            await report(PackProgress(received: received, total: total, stage: .verifying))
            guard SHA256.hash(data: archive).map({ String(format: "%02x", $0) }).joined() == entry.sha256
            else { throw URLError(.cannotDecodeContentData) }
            await report(PackProgress(received: received, total: total, stage: .unpacking))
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
    @AppStorage(RecognitionMode.key) private var mode: RecognitionMode = .automatic
    @State private var busy: DictationPack?
    @State private var progress: PackProgress?
    @State private var failed = false
    @State private var installed = Set(DictationPack.allCases.filter(\.installed))

    var body: some View {
        Section {
            if requested == nil {
                Picker("Recognition method", selection: $mode) {
                    Text("Automatic").tag(RecognitionMode.automatic)
                    Text("On-device system recognition").tag(RecognitionMode.system)
                    Text(verbatim: "TinyASR").tag(RecognitionMode.tinyASR)
                }
                Text("Automatic tries on-device system recognition first, then TinyASR if unavailable.")
                    .font(.footnote).foregroundStyle(.secondary)
            }
            ForEach(requested.map { [$0] } ?? DictationPack.allCases, id: \.self) { pack in
                HStack {
                    Text(pack.label)
                    Spacer()
                    if busy == pack {
                        if let progress { Text(progress.label).font(.caption) }
                        else { ProgressView() }
                    } else if installed.contains(pack) {
                        if let ready {
                            Button("Done", action: ready)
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
                if busy == pack, let progress {
                    VStack(alignment: .leading) {
                        ProgressView(value: Double(progress.received), total: Double(progress.total))
                        Text(verbatim: String(format: "%d%% · %.1f / %.1f MiB",
                                              progress.received * 100 / progress.total,
                                              Double(progress.received) / 1048576, Double(progress.total) / 1048576))
                            .font(.caption.monospacedDigit())
                    }
                }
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
            defer {
                busy = nil
                progress = nil
            }
            do {
                try await pack.download { update in
                    guard busy == pack, update.received >= (progress?.received ?? 0) else { return }
                    progress = update
                }
                installed.insert(pack)
            } catch {
                try? pack.remove()
                failed = !Task.isCancelled
            }
        }
    }
}
