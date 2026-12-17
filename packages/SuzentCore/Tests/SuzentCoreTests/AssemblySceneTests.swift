import XCTest
@testable import SuzentCore

final class AssemblySceneTests: XCTestCase {
    func testBadgeCollapsesAsSoonAsActivityOrTextAppears() {
        XCTAssertTrue(showAssemblyBadge([], streaming: true))
        XCTAssertTrue(showAssemblyBadge([MessagePart(type: "text", text: " ")], streaming: true))
        XCTAssertFalse(showAssemblyBadge([], streaming: false))
        XCTAssertFalse(showAssemblyBadge([MessagePart(type: "text", text: "hello")], streaming: true))
        XCTAssertFalse(showAssemblyBadge([MessagePart(type: "reasoning")], streaming: true))
        XCTAssertFalse(showAssemblyBadge([MessagePart(type: "tool")], streaming: true))
        XCTAssertFalse(showAssemblyBadge([MessagePart(type: "tool"), MessagePart(type: "text")], streaming: true))
    }

    func testSlabsFuseAndWakeWithBlinkOnCenterSlot() {
        func eyesAt(_ phase: Double, dark: Bool = false) -> [AssemblyMark] {
            let eyeColor: UInt32 = dark ? 0x09090B : 0xF5F6F5
            return AssemblyScene.frame(seconds: phase * AssemblyScene.duration, reduced: false, dark: dark)
                .filter { $0.color == eyeColor }
        }

        let beforeFusion = eyesAt(0.2)
        let afterWake = eyesAt(0.44)
        XCTAssertEqual(afterWake.count, beforeFusion.count + 2)

        func eyeHeight(_ marks: [AssemblyMark]) -> Double {
            let ys = marks[0].points.map(\.y)
            return (ys.max() ?? 0) - (ys.min() ?? 0)
        }
        func centerEyes(_ phase: Double) -> [AssemblyMark] {
            eyesAt(phase).filter { abs($0.points[0].x - 160) < 25 }
        }
        let centerOpen = centerEyes(0.44)
        let centerBlink = centerEyes(0.5125)
        XCTAssertEqual(centerOpen.count, 2)
        XCTAssertEqual(centerBlink.count, 2)
        XCTAssertLessThan(eyeHeight(centerBlink), eyeHeight(centerOpen) * 0.4)
    }

    func testInvertsPaletteForDarkModeContrast() {
        let lightMarks = AssemblyScene.frame(seconds: 0.44 * AssemblyScene.duration, reduced: false, dark: false)
        let darkMarks = AssemblyScene.frame(seconds: 0.44 * AssemblyScene.duration, reduced: false, dark: true)
        XCTAssertTrue(lightMarks.contains { $0.color == 0x3B3D40 })
        XCTAssertTrue(lightMarks.contains { $0.color == 0xF5F6F5 })
        XCTAssertTrue(darkMarks.contains { $0.color == 0xF4F4F5 })
        XCTAssertTrue(darkMarks.contains { $0.color == 0x09090B })
    }

    func testReducedMotionMovesOnlyFinishedRobotsOneSlotAtATime() {
        func xs(_ seconds: Double) -> [Double] {
            AssemblyScene.frame(seconds: seconds, reduced: true).flatMap { $0.points.map(\.x) }
        }
        func shadows(_ seconds: Double) -> [AssemblyMark] {
            AssemblyScene.frame(seconds: seconds, reduced: true).filter { $0.color == 0 }
        }
        for seconds in [0, 1, 2.2, 2.5] {
            let marks = AssemblyScene.frame(seconds: seconds, reduced: true)
            XCTAssertEqual(marks.filter { $0.color == 0xF5F6F5 }.count, shadows(seconds).count * 2)
            XCTAssertFalse(marks.contains { $0.width != 0.75 })
        }
        XCTAssertEqual(xs(1.7), xs(0))
        XCTAssertGreaterThan(shadows(2.2).last!.points[0].x, shadows(0).last!.points[0].x)
        XCTAssertEqual(xs(2.6), xs(0))
    }

    func testFramesStayFiniteAcrossCyclesInLightAndDark() {
        for dark in [false, true] {
            for index in 0...400 {
                for mark in AssemblyScene.frame(seconds: Double(index) / 30, reduced: false, dark: dark) {
                    XCTAssertTrue((0...1).contains(mark.alpha))
                    XCTAssertTrue(mark.points.allSatisfy { $0.x.isFinite && $0.y.isFinite })
                }
            }
        }
    }
}
