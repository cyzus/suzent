import SwiftUI
import SuzentCore

/// Opened from the computer name on the home screen: every computer this phone can show, with whether it can be
/// reached right now. Closes by itself once a switch has gone through.
struct ComputerSwitchSheet: View {
    @Bindable var model: MobileModel
    let pairAnother: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var switching = false

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: PresentationTokens.spaceSmall) {
                    Text("Chats and projects come from the computer you pick.")
                        .suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted).padding(.bottom, 4)
                    let mine = model.identity == nil ? model.desktops : model.desktops.filter(model.isInIdentity)
                    let others = model.identity == nil ? [] : model.desktops.filter { !model.isInIdentity($0) }
                    ForEach(mine) { SavedDesktopChoice(model: model, desktop: $0) }
                    if model.identity != nil {
                        ForEach(model.identityComputersElsewhere) { RosterComputerChoice(model: model, device: $0) }
                    }
                    if !others.isEmpty {
                        DesktopListLabel(title: "Other desktops").padding(.top, PresentationTokens.spaceSmall)
                        ForEach(others) { SavedDesktopChoice(model: model, desktop: $0) }
                    }
                    if let error = model.error {
                        Text(error).suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentDanger)
                    }
                    NavigationLink {
                        DesktopsPage(model: model) { dismiss(); pairAnother() }
                    } label: {
                        Text("Manage my devices").suzentFont(PresentationTokens.typeControl, weight: .bold).underline()
                            .foregroundStyle(Color.suzentText).padding(.vertical, 8)
                    }.padding(.top, PresentationTokens.spaceSmall)
                }.padding(PresentationTokens.spacePage)
            }
            .background(Color.suzentSurface)
            .navigationTitle("Switch computer").navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Close") { dismiss() } }
            }
        }
        .presentationDetents([.medium, .large])
        .onChange(of: model.checkingDesktopId) { _, checking in
            if checking != nil { switching = true }
            else if switching { switching = false; if model.error == nil { dismiss() } }
        }
    }
}

/// A desktop this phone paired with, as a computer to pick.
struct SavedDesktopChoice: View {
    @Bindable var model: MobileModel
    let desktop: SavedDesktop

    var body: some View {
        let active = desktop.id == model.activeDesktopId && model.connected
        // While another computer is shown through this one, tapping this one goes back to it.
        let showingOther = active && model.shownComputer != nil
        let status: Text = showingOther ? Text("Paired with this phone · tap to go back")
            : active ? Text("In use") : Text("Paired with this phone")
        Button {
            if showingOther { Task { await model.switchComputer(nil) } }
            else if !active { Task { await model.switchDesktop(desktop.id) } }
        } label: {
            ComputerChoiceRow(name: desktop.name, status: status, online: active ? true : nil,
                              current: active && !showingOther, tappable: !active || showingOther,
                              checking: model.checkingDesktopId == desktop.id && (model.checkingComputerId ?? "").isEmpty)
        }.buttonStyle(.plain)
            // Not disabled when active: a disabled row renders dimmed and reads as unavailable.
            .disabled(model.busy || model.streaming || model.checkingDesktopId != nil)
            .accessibilityAddTraits(active && !showingOther ? .isSelected : [])
    }
}

/// One of the user's computers this phone hasn't paired with, reached through the paired one when it can be.
struct RosterComputerChoice: View {
    @Bindable var model: MobileModel
    let device: IdentityRoster.Device

    var body: some View {
        if let computer = model.computer(for: device) {
            let current = model.shownComputer?.id == computer.id
            let through = model.activeDesktop?.name ?? ""
            let status: Text = current ? Text("In use")
                : computer.online ? Text("Through \(through)") : Text("Offline · through \(through)")
            Button { if !current { Task { await model.switchComputer(computer) } } } label: {
                ComputerChoiceRow(name: computer.name, status: status, online: computer.online, current: current,
                                  tappable: computer.online && !current, checking: model.checkingComputerId == computer.id)
                    .opacity(computer.online ? 1 : 0.55)
            }.buttonStyle(.plain)
                .disabled(!computer.online || model.busy || model.streaming || model.checkingDesktopId != nil)
                .accessibilityAddTraits(current ? .isSelected : [])
        } else {
            let status: Text = model.identityPhone?.preset != .full ? Text("This phone needs Full control to switch")
                : Text("Not paired here")
            ComputerChoiceRow(name: device.name, status: status, online: nil).opacity(0.55)
        }
    }
}

/// One computer to pick: its name, a status line with a dot when its reachability is known, and what tapping does.
struct ComputerChoiceRow: View {
    let name: String
    let status: Text
    let online: Bool?
    var current = false
    var tappable = false
    var checking = false

    var body: some View {
        HStack(spacing: PresentationTokens.spaceMedium) {
            Image(systemName: "desktopcomputer").font(.system(size: 17)).foregroundStyle(Color.suzentText).frame(width: 24)
            VStack(alignment: .leading, spacing: 3) {
                Text(name).suzentFont(PresentationTokens.typeControl, weight: .semibold).foregroundStyle(Color.suzentText).lineLimit(1)
                HStack(spacing: 6) {
                    if let online {
                        Rectangle().fill(online ? Color(presentation: PresentationTokens.green) : Color.suzentLine)
                            .frame(width: 7, height: 7).overlay(Rectangle().strokeBorder(Color.black, lineWidth: 1))
                    }
                    status.suzentFont(PresentationTokens.typeLabel).foregroundStyle(Color.suzentMuted).lineLimit(1)
                }
            }
            Spacer(minLength: 8)
            if checking {
                ProgressView().controlSize(.small)
            } else if current {
                Text("Current").textCase(.uppercase).tracking(1)
                    .suzentFont(PresentationTokens.typeSidebarSection, weight: .black).foregroundStyle(Color.black)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Color.suzentYellow).overlay(Rectangle().strokeBorder(Color.black, lineWidth: 1.5))
            } else if tappable {
                Image(systemName: "chevron.right").font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.suzentMuted)
            }
        }
        .padding(.horizontal, PresentationTokens.spaceMedium).padding(.vertical, 12)
        .frame(maxWidth: .infinity, minHeight: 64, alignment: .leading)
        .background(Color.suzentSurface)
        .overlay(Rectangle().strokeBorder(current ? Color.suzentText : Color.suzentLine, lineWidth: current ? 2 : 1))
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}
