package com.suzent.mobile

import org.junit.Assert.*
import org.junit.Test

class AssemblySceneTest {
    @Test fun badgeCollapsesAsSoonAsActivityOrTextAppears() {
        assertTrue(showAssemblyBadge(emptyList(), true))
        assertTrue(showAssemblyBadge(listOf(MessagePart("text", text = " ")), true))
        assertFalse(showAssemblyBadge(emptyList(), false))
        assertFalse(showAssemblyBadge(listOf(MessagePart("text", text = "hello")), true))
        assertFalse(showAssemblyBadge(listOf(MessagePart("reasoning")), true))
        assertFalse(showAssemblyBadge(listOf(MessagePart("tool")), true))
        assertFalse(showAssemblyBadge(listOf(MessagePart("tool"), MessagePart("text")), true))
    }

    @Test fun slabsFuseAndWakeWithBlinkOnCenterSlot() {
        fun eyesAt(phase: Double, dark: Boolean = false) =
            AssemblyScene.frame(phase * AssemblyScene.duration, false, dark)
                .filter { it.color == if (dark) 0xFF09090BL else 0xFFF5F6F5L }

        val beforeFusion = eyesAt(0.2)
        val afterWake = eyesAt(0.44)
        assertEquals(beforeFusion.size + 2, afterWake.size)

        fun eyeHeight(marks: List<AssemblyMark>): Double {
            val ys = marks.first().points.map { it.y }
            return ys.max() - ys.min()
        }
        fun centerEyes(phase: Double) =
            eyesAt(phase).filter { kotlin.math.abs(it.points.first().x - 160.0) < 25.0 }
        val centerOpen = centerEyes(0.44)
        val centerBlink = centerEyes(0.5125)
        assertEquals(2, centerOpen.size)
        assertEquals(2, centerBlink.size)
        assertTrue(eyeHeight(centerBlink) < eyeHeight(centerOpen) * 0.4)
    }

    @Test fun invertsPaletteForDarkModeContrast() {
        val lightMarks = AssemblyScene.frame(0.44 * AssemblyScene.duration, false, false)
        val darkMarks = AssemblyScene.frame(0.44 * AssemblyScene.duration, false, true)
        assertTrue(lightMarks.any { it.color == 0xFF3B3D40L })
        assertTrue(lightMarks.any { it.color == 0xFFF5F6F5L })
        assertTrue(darkMarks.any { it.color == 0xFFF4F4F5L })
        assertTrue(darkMarks.any { it.color == 0xFF09090BL })
    }

    @Test fun reducedMotionMovesOnlyFinishedRobotsOneSlotAtATime() {
        fun shadows(seconds: Double) = AssemblyScene.frame(seconds, true).filter { it.color == 0xFF000000L }
        for (seconds in listOf(0.0, 1.0, 2.2, 2.5)) {
            val marks = AssemblyScene.frame(seconds, true)
            assertEquals(shadows(seconds).size * 2, marks.count { it.color == 0xFFF5F6F5L })
            assertTrue(marks.all { it.width == 0.75 })
        }
        assertEquals(AssemblyScene.frame(0.0, true), AssemblyScene.frame(1.7, true))
        assertTrue(shadows(2.2).last().points[0].x > shadows(0.0).last().points[0].x)
        assertEquals(AssemblyScene.frame(0.0, true), AssemblyScene.frame(2.6, true))
    }

    @Test fun framesStayFiniteAcrossSeveralCyclesInLightAndDark() {
        for (dark in listOf(false, true)) {
            for (i in 0..400) for (mark in AssemblyScene.frame(i / 30.0, false, dark)) {
                assertTrue(mark.alpha in 0.0..1.0)
                assertTrue(mark.points.all { it.x.isFinite() && it.y.isFinite() })
            }
        }
    }
}
