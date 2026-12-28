package com.suzent.mobile

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.unit.IntSize
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PdfViewsTest {
    private var scrolled = 0f
    private val zoom = PdfZoom { scrolled += it; it }.apply { viewport = IntSize(1000, 2000) }

    @Test fun recognisesPdfNames() {
        assertTrue(isPdf("report.pdf"))
        assertTrue(isPdf("REPORT.PDF"))
        assertFalse(isPdf("report.pdf.zip"))
    }

    @Test fun renderSizeKeepsShapeAndCapsMemory() {
        assertEquals(IntSize(1000, 1500), pdfRenderSize(IntSize(200, 300), 1000))
        val capped = pdfRenderSize(IntSize(200, 300), 10_000)
        assertTrue(capped.width.toLong() * capped.height <= 12_010_000)
        assertEquals(1.5f, capped.height.toFloat() / capped.width, .01f)
    }

    @Test fun zoomKeepsTheFocusInPlace() {
        zoom.zoomTo(2f, Offset(500f, 800f))
        assertEquals(800f, zoom.listY(800f), .01f)
        assertEquals(Offset(-500f, -800f), zoom.offset)
    }

    @Test fun zoomStaysWithinLimitsAndResetsTheOffset() {
        zoom.zoomTo(50f, Offset(1000f, 2000f))
        assertEquals(5f, zoom.scale, 0f)
        zoom.zoomTo(.2f, Offset(300f, 300f))
        assertEquals(1f, zoom.scale, 0f)
        assertEquals(0f, zoom.offset.getDistance(), 0f)
    }

    @Test fun panScrollsTheListOnlyPastTheZoomedEdge() {
        zoom.zoomTo(2f, Offset.Zero)
        zoom.pan(Offset(-100f, -1500f))
        assertEquals(0f, scrolled, 0f)
        zoom.pan(Offset(-5000f, -700f))
        assertEquals(Offset(-1000f, -2000f), zoom.offset)
        assertEquals(100f, scrolled, .01f)
    }
}
