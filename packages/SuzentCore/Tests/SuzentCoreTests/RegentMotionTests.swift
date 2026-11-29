import Testing
@testable import SuzentCore

@Test func regentActivityRanksWorkingThenWaitingThenUnread() {
    #expect(RegentActivity(working: true, waiting: true, unread: true) == .working)
    #expect(RegentActivity(working: false, waiting: true, unread: true) == .waiting)
    #expect(RegentActivity(working: false, waiting: false, unread: true) == .unread)
    #expect(RegentActivity(working: false, waiting: false, unread: false) == .idle)
}

@Test func workingPlaysEveryActInTurnAndLoops() {
    #expect(regentWorkAct(at: 1).act == .rollCall)
    #expect(regentWorkAct(at: 9).act == .patrol)
    #expect(regentWorkAct(at: 15).act == .stamp)
    #expect(regentWorkAct(at: 20).act == .review)
    #expect(regentWorkAct(at: 25).act == .rollCall)
}

@Test func workingActsHandOverWithoutAJump() {
    let boundary = RegentWorkAct.rollCall.duration
    let before = regentHeadPose(.working, seconds: boundary - 0.001)
    let after = regentHeadPose(.working, seconds: boundary + 0.001)
    #expect(abs(before.rotation - after.rotation) < 0.1)
    #expect(abs(before.gazeX - after.gazeX) < 0.1)
}

@Test func stateChangesBlendFromWhereTheHeadIs() {
    let engine = RegentEngine()
    var time = 0.0
    var last = engine.frame(.idle, at: time, reduced: false, badge: false)
    for _ in 0..<120 { time += 1 / 60; last = engine.frame(.idle, at: time, reduced: false, badge: false) }
    time += 1 / 60
    let switched = engine.frame(.working, at: time, reduced: false, badge: false)
    #expect(abs(switched.head.rotation - last.head.rotation) < 0.5)
    #expect(abs(switched.head.gazeX - last.head.gazeX) < 0.3)
}

@Test func tossedCrownFliesAndLandsBackOnTheHead() {
    let engine = RegentEngine()
    var time = 0.0
    _ = engine.frame(.idle, at: time, reduced: false, badge: false)
    engine.toss()
    var highest = 0.0
    for _ in 0..<90 {
        time += 1 / 60
        highest = min(highest, engine.frame(.idle, at: time, reduced: false, badge: false).crownY)
    }
    #expect(highest < -4)
    #expect(abs(engine.frame(.idle, at: time + 1 / 60, reduced: false, badge: false).crownY) < 0.01)
}

@Test func comingBackAfterAPauseStartsAtRest() {
    let engine = RegentEngine()
    _ = engine.frame(.idle, at: 0, reduced: false, badge: false)
    engine.toss()
    _ = engine.frame(.idle, at: 0.05, reduced: false, badge: false)
    let back = engine.frame(.idle, at: 30, reduced: false, badge: false)
    #expect(back.crownY == 0)
    #expect(back.squash == 0)
}

@Test func leaningTowardTheBadgeBumpsIt() {
    let engine = RegentEngine()
    var time = 0.0, shaken = 0.0, slide = 0.0
    for _ in 0..<(60 * 6) {
        time += 1 / 60
        let frame = engine.frame(.unread, at: time, reduced: false, badge: true)
        shaken = max(shaken, abs(frame.badgeRotation))
        slide = max(slide, frame.crownSlide)
    }
    #expect(shaken > 1)
    #expect(slide <= RegentGeometry.badgeCenter.x - RegentGeometry.badgeHalf - RegentGeometry.crownRight + 1e-9)
}

@Test func waitingGemPulsesToYellowLikeDesktop() {
    #expect(regentGemPulse(seconds: 0) == 0)
    #expect(abs(regentGemPulse(seconds: 0.8) - 1) < 1e-9)
    #expect(abs(regentGemPulse(seconds: 1.6)) < 1e-9)
}

@Test func reducedMotionHoldsStillButStillTintsTheGem() {
    let engine = RegentEngine()
    let frame = engine.frame(.waiting, at: 3, reduced: true, badge: false)
    #expect(frame.head == .rest)
    #expect(frame.crownY == 0)
    #expect(frame.gemYellow == 1)
}
