package com.suzent.mobile

import android.graphics.Color
import android.graphics.Paint
import android.graphics.pdf.PdfDocument as PdfWriter
import androidx.compose.ui.unit.IntSize
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class PdfDocumentTest {
    private val directory = InstrumentationRegistry.getInstrumentation().targetContext.cacheDir

    @Test fun drawsEachPageOnWhitePaper() = runBlocking {
        val file = File(directory, "two-pages.pdf")
        val writer = PdfWriter()
        listOf(200 to 300, 400 to 200).forEachIndexed { index, (width, height) ->
            val page = writer.startPage(PdfWriter.PageInfo.Builder(width, height, index + 1).create())
            page.canvas.drawRect(0f, 0f, width / 2f, height.toFloat(), Paint().apply { color = Color.RED })
            writer.finishPage(page)
        }
        file.outputStream().use(writer::writeTo)
        writer.close()

        val document = PdfDocument.open(file)
        assertNotNull(document)
        assertEquals(listOf(IntSize(200, 300), IntSize(400, 200)), document!!.pages)
        val second = document.render(1, 800)!!
        assertEquals(800 to 400, second.width to second.height)
        assertEquals(Color.RED, second.getPixel(100, 200))
        assertEquals(Color.WHITE, second.getPixel(700, 200))
        document.close()
    }

    @Test fun refusesADamagedFile() {
        val file = File(directory, "damaged.pdf").apply { writeText("not a pdf") }
        assertNull(PdfDocument.open(file))
    }
}
