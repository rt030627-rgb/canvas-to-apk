package app.c2a.k3f9x2m8q1

import org.junit.Assert.assertEquals
import org.junit.Test

class InsetsPolicyTest {
    @Test
    fun padPolicyKeepsSystemAndCutoutInsetsOnContainer() {
        assertEquals(
            InsetsPadding(left = 11, top = 115, right = 13, bottom = 144),
            containerPaddingFor(
                immersive = false,
                left = 11,
                top = 115,
                right = 13,
                bottom = 144
            )
        )
    }

    @Test
    fun immersivePolicyLeavesContainerUnpaddedForCssInsets() {
        assertEquals(
            InsetsPadding(left = 0, top = 0, right = 0, bottom = 0),
            containerPaddingFor(
                immersive = true,
                left = 11,
                top = 115,
                right = 13,
                bottom = 144
            )
        )
    }
}
