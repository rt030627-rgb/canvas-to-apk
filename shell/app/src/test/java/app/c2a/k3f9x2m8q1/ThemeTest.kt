package app.c2a.k3f9x2m8q1

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ThemeTest {
    @Test
    fun luminanceMatchesBlackWhiteAndPrimaryColorReferenceValues() {
        assertEquals(0.0, Theme.luminance(0xFF000000.toInt()), 1e-12)
        assertEquals(1.0, Theme.luminance(0xFFFFFFFF.toInt()), 1e-12)
        assertEquals(0.2126, Theme.luminance(0xFFFF0000.toInt()), 1e-12)
        assertTrue(Theme.luminance(0xFF777777.toInt()) < 0.5)
    }
}
