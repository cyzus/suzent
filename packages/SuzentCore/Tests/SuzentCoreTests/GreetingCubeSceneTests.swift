import Testing
@testable import SuzentCore

@Test func greetingCubeDrawsFiniteMarksAtRestAndEngaged() {
    for engaged in [false, true] {
        for seconds in [0, 0.4, 2.95, 7.3, 41] {
            let marks = GreetingCubeScene.frame(seconds: seconds, engaged: engaged, reduced: false, inkColor: 0)
            #expect(!marks.isEmpty)
            #expect(marks.allSatisfy { $0.points.allSatisfy { $0.x.isFinite && $0.y.isFinite } })
        }
    }
}

@Test func engagingLiftsTheCube() {
    func top(_ engaged: Bool) -> Double {
        let marks = GreetingCubeScene.frame(seconds: 0, engaged: engaged, reduced: true, inkColor: 0)
        return marks.filter { $0.gradientTo != nil }.flatMap(\.points).map(\.y).min() ?? 0
    }
    #expect(top(true) < top(false))
}

@Test func orbitsStayHiddenUntilEngaged() {
    let orbits = GreetingOrbitState()
    for _ in 0..<60 { orbits.step(engaged: false, dt: 1.0 / 60) }
    let idle = GreetingCubeScene.frame(seconds: 1, engaged: false, reduced: false, inkColor: 0, orbits: orbits)
    #expect(!idle.contains { $0.open })

    for _ in 0..<60 { orbits.step(engaged: true, dt: 1.0 / 60) }
    #expect(orbits.visible > 0.9)
    let engaged = GreetingCubeScene.frame(seconds: 2, engaged: true, reduced: false, inkColor: 0, orbits: orbits)
    #expect(engaged.contains { $0.open })
}

@Test func orbitRingsSplitIntoGaplessHalves() {
    let orbits = GreetingOrbitState()
    orbits.settle(engaged: true)
    for ring in orbits.frame() {
        let arcs = ring.back + ring.front
        #expect(!ring.back.isEmpty && !ring.front.isEmpty)
        #expect(arcs.reduce(0) { $0 + $1.count - 1 } >= 96)
        #expect(ring.back.allSatisfy { $0.allSatisfy { $0.z <= 0 } })
        #expect(ring.front.allSatisfy { $0.allSatisfy { $0.z >= 0 } })
        #expect(ring.comet.count == GreetingOrbitState.cometSegments)
    }
}

@Test func engagingKicksTheCometsForwardThenCoasts() {
    let orbits = GreetingOrbitState()
    orbits.step(engaged: false, dt: 0.1)
    let before = orbits.frame().map(\.cometGain)
    for _ in 0..<6 { orbits.step(engaged: true, dt: 1.0 / 60) }
    let kicked = orbits.frame().map(\.cometGain)
    #expect(zip(before, kicked).allSatisfy { $0 < $1 })
    for _ in 0..<600 { orbits.step(engaged: true, dt: 1.0 / 60) }
    let cruising = orbits.frame().map(\.cometGain)
    #expect(zip(kicked, cruising).allSatisfy { $0 > $1 })
}
