import CryptoKit
import SuzentCore
import SwiftUI

private struct ModelCatalog: Decodable {
    struct Entry: Decodable {
        let size: Int
        let archiveSize: Int
        let sha256: String
        let languages: [String]?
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

struct DictationPack: Hashable, Sendable {
    static let preference = "dictation.language"
    let code: String
    let rawValue: String
    let mib: Int

    static let allCases: [DictationPack] = {
        guard let catalog = ModelCatalog.bundled else { return [] }
        return catalog.files.flatMap { name, entry in
            (entry.languages ?? []).map { code in
                DictationPack(code: code, rawValue: name, mib: (entry.archiveSize + 524288) / 1048576)
            }
        }
    }()

    static func selected(_ saved: String?) -> DictationPack? {
        if let pack = allCases.first(where: { $0.code == saved }) { return pack }
        let language = Locale.Language(identifier: Locale.preferredLanguages.first ?? "en")
        let base = language.languageCode?.identifier ?? "en"
        let script = language.script?.identifier
        let code = switch base {
        case "zh": script == "Hant" ? "zh-Hant" : "zh-Hans"
        case "nb", "no": "no-Bokmål"
        case "nn": "no-Nynorsk"
        case "uz": script == "Cyrl" ? "uz-Cyrl" : "uz-Latn"
        case "ku", "kmr": "ku-Kurmanji"
        case "ckb": "ku-Sorani"
        case "sr": script == "Latn" ? "sr_latn" : "sr"
        default: base
        }
        return allCases.first { $0.code == code } ?? allCases.first { $0.code == "en" }
    }

    private var tag: String {
        switch code {
        case "sr_latn": "sr-Latn"
        case "no-Bokmål": "nb"
        case "no-Nynorsk": "nn"
        case "ku-Kurmanji": "kmr"
        case "ku-Sorani": "ckb"
        case "ar-Levantine", "ar-Gulf": "ar"
        case "uz-Latin-Russian": "uz"
        default: code
        }
    }

    var label: String {
        switch code {
        case "ar-Levantine": String(localized: "Arabic (Levantine)")
        case "ar-Gulf": String(localized: "Arabic (Gulf)")
        case "uz-Latin-Russian": String(localized: "Uzbek (Latin and Russian)")
        case "zh-Hans": String(localized: "Simplified Chinese")
        case "zh-Hant": String(localized: "Traditional Chinese")
        default: Locale.current.localizedString(forIdentifier: tag) ?? code
        }
    }

    var search: String {
        [code, label, Locale(identifier: "en").localizedString(forIdentifier: tag) ?? "",
         Locale(identifier: tag).localizedString(forIdentifier: tag) ?? ""].joined(separator: " ")
    }

    static let vad = "silero_vad.onnx"
    static let root = URL.applicationSupportDirectory.appending(path: "TinyASR", directoryHint: .isDirectory)
    static func file(_ name: String) -> URL { root.appending(path: name) }

    static func cached(_ name: String) -> Bool {
        guard let entry = ModelCatalog.bundled?.files[name],
              let values = try? file(name).resourceValues(forKeys: [.fileSizeKey]) else { return false }
        return values.fileSize == entry.size
    }

    static var installedFiles: Set<String> {
        guard cached(vad) else { return [] }
        return Set(allCases.map(\.rawValue)).filter { cached($0) }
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
    @AppStorage(DictationPack.preference) private var language = ""
    @State private var installed = DictationPack.installedFiles
    @State private var query = ""
    @State private var deleting: DictationPack?

    private var matches: [DictationPack] {
        if let requested { return [requested] }
        let selected = DictationPack.selected(language)
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        func rank(_ pack: DictationPack) -> Int {
            if pack == selected { return 0 }
            if installed.contains(pack.rawValue) { return 1 }
            if selected?.code.hasPrefix("zh") == true && ["zh-Hans", "zh-Hant", "yue"].contains(pack.code) { return 2 }
            return pack.code == "en" ? 3 : 4
        }
        return DictationPack.allCases.filter { term.isEmpty || $0.search.localizedCaseInsensitiveContains(term) }
            .sorted { left, right in
                let a = rank(left), b = rank(right)
                return a == b ? left.label.localizedStandardCompare(right.label) == .orderedAscending : a < b
            }
    }

    @ViewBuilder private func row(_ pack: DictationPack) -> some View {
        HStack {
            Text(verbatim: pack.label)
            Spacer()
            if busy == pack {
                if let progress { Text(progress.label).font(.caption) }
                else { ProgressView() }
            } else if installed.contains(pack.rawValue) {
                if let ready {
                    Button("Done", action: ready)
                } else {
                    Button(role: .destructive) { deleting = pack } label: {
                        Image(systemName: "trash").frame(width: 36, height: 36)
                    }.accessibilityLabel("Delete")
                    if pack == DictationPack.selected(language) {
                        Text("In use").font(.subheadline).foregroundStyle(.secondary)
                    } else {
                        Button("Use") { language = pack.code; failed = false }
                    }
                }
            } else {
                Text(verbatim: "\(pack.mib) MiB").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                Button("Download") { busy = pack }
            }
        }
        .buttonStyle(.borderless)
        .disabled(busy != nil)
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

    var body: some View {
        Section {
            if requested == nil {
                Picker("Recognition method", selection: $mode) {
                    Text("Automatic").tag(RecognitionMode.automatic)
                    Text("On-device system recognition").tag(RecognitionMode.system)
                    Text(verbatim: "TinyASR").tag(RecognitionMode.tinyASR)
                }.disabled(busy != nil)
                if mode == .automatic {
                    Text("Automatic tries on-device system recognition first, then TinyASR if unavailable.")
                        .font(.footnote).foregroundStyle(.secondary)
                } else if mode == .tinyASR {
                    TextField("Search languages", text: $query).autocorrectionDisabled().disabled(busy != nil)
                }
            }
            if requested != nil || mode == .tinyASR {
                if failed { Text("Could not update the offline pack. Try again.").foregroundStyle(.red) }
                let results = matches
                if results.isEmpty { Text("No matching languages").foregroundStyle(.secondary) }
                ForEach(results, id: \.code) { pack in row(pack) }
            }
        } header: {
            Text("Offline dictation")
        } footer: {
            if installed.isEmpty && (requested != nil || mode == .tinyASR) {
                Text("The first download includes an additional 2 MiB for speech detection.")
            }
        }
        .alert("Delete language pack?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } }),
               presenting: deleting) { pack in
            Button("Cancel", role: .cancel) {}
            Button("Delete", role: .destructive) {
                do {
                    try pack.remove()
                    installed.remove(pack.rawValue)
                    failed = false
                } catch { failed = true }
            }
        } message: { pack in
            Text(verbatim: DictationPack.allCases.filter { $0.rawValue == pack.rawValue }.map(\.label).sorted().formatted())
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
                installed.insert(pack.rawValue)
                language = pack.code
            } catch {
                try? pack.remove()
                failed = !Task.isCancelled
            }
        }
    }
}
