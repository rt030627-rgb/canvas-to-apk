package app.c2a.k3f9x2m8q1

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MimeHandlerTest {
    @Test
    fun mapsModuleAndBinaryAssetMimeTypesCaseInsensitively() {
        assertEquals("text/javascript", MimeHandler.mimeTypeFor("bundle.MJS"))
        assertEquals("application/wasm", MimeHandler.mimeTypeFor("engine.wasm"))
        assertEquals("application/json", MimeHandler.mimeTypeFor("importmap.JSON"))
        assertEquals("image/png", MimeHandler.mimeTypeFor("icons/app.PNG"))
        assertNull(MimeHandler.mimeTypeFor("asset.unknown"))
    }

    @Test
    fun missingJavaScriptAssetKeeps404ContractBeforeMimeWrapping() {
        val path = "missing.js"
        var mimeWrappingApplied = false
        val response = mapExistingAssetResponse(
            response = null,
            missing = ::missingAssetResponseContract
        ) { existing ->
            mimeWrappingApplied = true
            existing.copy(statusCode = 200, reasonPhrase = "OK")
        }

        assertEquals("text/javascript", MimeHandler.mimeTypeFor(path))
        assertFalse(mimeWrappingApplied)
        assertEquals(404, response.statusCode)
        assertEquals("Not Found", response.reasonPhrase)
        assertEquals("text/plain", response.mimeType)
        assertEquals("utf-8", response.encoding)
        assertEquals("no-store", response.headers["Cache-Control"])
        assertEquals(0, response.body.size)
    }
}
