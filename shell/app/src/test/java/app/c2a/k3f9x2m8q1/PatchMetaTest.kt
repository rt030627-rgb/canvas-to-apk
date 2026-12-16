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
    fun schemaOneConfigKeepsNewFlagsAtFalse() {
        val config = PatchMeta.parse(
            """{"schema":1,"theme":{"color":"#123456"},"safe":"immersive","dark":"off","zoom":"lock","virtualDpad":true}"""
        )

        assertEquals(PatchMeta.Config().copy(
            themeColor = 0xFF123456.toInt(),
            immersive = true,
            darkAllowed = false,
            zoomLocked = true
        ), config)
    }

    @Test
    fun parsesSchemaTwoRuntimeFlags() {
        val config = PatchMeta.parse(
            """{"schema":2,"keepScreenOn":true,"mediaAutoplay":true,"virtualDpad":true}"""
        )
        val disabled = PatchMeta.parse(
            """{"schema":2,"keepScreenOn":false,"mediaAutoplay":false,"virtualDpad":false}"""
        )

        assertTrue(config.keepScreenOn)
        assertTrue(config.mediaAutoplay)
        assertTrue(config.virtualDpad)
        assertFalse(disabled.keepScreenOn)
        assertFalse(disabled.mediaAutoplay)
        assertFalse(disabled.virtualDpad)
    }

    @Test
    fun wrongTypedNewFlagsUseFalseAndUnknownKeysAreIgnored() {
        val config = PatchMeta.parse(
            """{"keepScreenOn":"true","mediaAutoplay":1,"virtualDpad":"true","unknown":true,"safe":"immersive"}"""
        )

        assertFalse(config.keepScreenOn)
        assertFalse(config.mediaAutoplay)
        assertFalse(config.virtualDpad)
        assertTrue(config.immersive)
    }

    @Test
    fun missingCorruptOrOversizedConfigUsesAllDefaults() {
        val defaults = PatchMeta.Config()

        assertEquals(defaults, PatchMeta.parse(null))
        assertEquals(defaults, PatchMeta.parse("{broken"))
        assertEquals(defaults, PatchMeta.parse(" ".repeat(4097)))
    }

    @Test
    fun existingConfigKeysRemainSupported() {
        val config = PatchMeta.parse(
            """{"displayName":"C2A App","packageName":"app.c2a.k3f9x2m8q1","versionCode":1,"versionName":"1.0","placeholder":true,"safe":"immersive","dark":"off","zoom":"lock"}"""
        )

        assertTrue(config.immersive)
        assertFalse(config.darkAllowed)
        assertTrue(config.zoomLocked)
        assertFalse(config.keepScreenOn)
        assertFalse(config.mediaAutoplay)
        assertFalse(config.virtualDpad)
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
