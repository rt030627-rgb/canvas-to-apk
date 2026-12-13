package app.c2a.k3f9x2m8q1

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PatchMetaTest {
    @Test
    fun parsesThemeAndRuntimeFlags() {
        val config = PatchMeta.parse(
            """{"theme":{"color":"#123456"},"safe":"immersive","dark":"off","zoom":"lock"}"""
        )

        assertEquals(0xFF123456.toInt(), config.themeColor)
        assertTrue(config.immersive)
        assertFalse(config.darkAllowed)
        assertTrue(config.zoomLocked)
    }

    @Test
    fun missingCorruptOrOversizedConfigUsesAllDefaults() {
        val defaults = PatchMeta.Config()

        assertEquals(defaults, PatchMeta.parse(null))
        assertEquals(defaults, PatchMeta.parse("{broken"))
        assertEquals(defaults, PatchMeta.parse(" ".repeat(4097)))
    }

    @Test
    fun invalidThemeColorFallsBackWithoutDiscardingValidFlags() {
        val config = PatchMeta.parse(
            """{"theme":{"color":"not-a-color"},"safe":"immersive","dark":"auto","zoom":"free"}"""
        )

        assertEquals(PatchMeta.Config().themeColor, config.themeColor)
        assertTrue(config.immersive)
        assertTrue(config.darkAllowed)
        assertFalse(config.zoomLocked)
    }
}
