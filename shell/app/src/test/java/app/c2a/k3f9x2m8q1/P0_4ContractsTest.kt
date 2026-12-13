package app.c2a.k3f9x2m8q1

import org.junit.Assert.assertFalse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.file.Files

class P0_4ContractsTest {
    @Test
    fun transferIdRejectsTraversalAndOutOfContractValues() {
        assertFalse(C2ABridge.isValidTransferId("../x"))
        assertFalse(C2ABridge.isValidTransferId("a/b"))
        assertFalse(C2ABridge.isValidTransferId("x".repeat(33)))
        assertTrue(C2ABridge.isValidTransferId("a-Z_09"))
    }

    @Test
    fun fileNameAndMimeLengthAndForbiddenCharactersAreEnforced() {
        assertTrue(C2ABridge.isValidFileName("report.csv"))
        assertFalse(C2ABridge.isValidFileName("../escape.csv"))
        assertFalse(C2ABridge.isValidFileName("bad:name.csv"))
        assertFalse(C2ABridge.isValidFileName("x".repeat(129)))
        assertFalse(C2ABridge.isValidMime("m".repeat(129)))
        assertTrue(C2ABridge.isValidMime("text/csv"))
    }

    @Test
    fun externalOpenAllowsOnlyWebSchemesAndNonAssetHosts() {
        assertTrue(C2ABridge.isExternalWebTarget("https", "example.com"))
        assertTrue(C2ABridge.isExternalWebTarget("HTTP", "example.com"))
        assertFalse(C2ABridge.isExternalWebTarget("javascript", "example.com"))
        assertFalse(C2ABridge.isExternalWebTarget("file", "example.com"))
        assertFalse(C2ABridge.isExternalWebTarget("https", C2ABridge.INTERNAL_ASSET_HOST))
        assertFalse(C2ABridge.isExternalWebTarget("https", null))
    }

    @Test
    fun externalAppLinksAreLimitedToSupportedSchemes() {
        assertTrue(C2ABridge.isExternalAppScheme("tel"))
        assertTrue(C2ABridge.isExternalAppScheme("MAILTO"))
        assertTrue(C2ABridge.isExternalAppScheme("sms"))
        assertTrue(C2ABridge.isExternalAppScheme("intent"))
        assertFalse(C2ABridge.isExternalAppScheme("https"))
        assertFalse(C2ABridge.isExternalAppScheme("javascript"))
        assertFalse(C2ABridge.isExternalAppScheme(null))
    }

    @Test
    fun trustedAssetOriginRequiresHttpsExactOriginAndAssetsPath() {
        assertTrue(C2ABridge.isTrustedAssetOrigin("https", C2ABridge.INTERNAL_ASSET_HOST, -1, null, "/assets/index.html"))
        assertFalse(C2ABridge.isTrustedAssetOrigin("http", C2ABridge.INTERNAL_ASSET_HOST, -1, null, "/assets/index.html"))
        assertFalse(C2ABridge.isTrustedAssetOrigin("https", "appassets.androidplatform.net.evil", -1, null, "/assets/index.html"))
        assertFalse(C2ABridge.isTrustedAssetOrigin("https", C2ABridge.INTERNAL_ASSET_HOST, -1, null, "/other/index.html"))
        assertFalse(C2ABridge.isTrustedAssetOrigin("https", C2ABridge.INTERNAL_ASSET_HOST, 443, null, "/assets/index.html"))
    }

    @Test
    fun webMessagesRequireExactTrustedOriginAndTopLevelFrame() {
        assertTrue(C2ABridge.isTrustedMessageCaller(C2ABridge.TRUSTED_ORIGIN, true))
        assertFalse(C2ABridge.isTrustedMessageCaller(C2ABridge.TRUSTED_ORIGIN, false))
        assertFalse(C2ABridge.isTrustedMessageCaller("https://appassets.androidplatform.net.evil", true))
        assertFalse(C2ABridge.isTrustedMessageCaller("https://example.com", true))
        assertFalse(C2ABridge.isTrustedMessageCaller("about:blank", true))
        assertFalse(C2ABridge.isTrustedMessageCaller(null, true))
    }

    @Test
    fun webMessageContractAcceptsOnlyKnownMethodsAndRejectsMalformedInput() {
        assertTrue(C2ABridge.isSupportedMethod("share"))
        assertTrue(C2ABridge.isSupportedMethod("saveChunk"))
        assertFalse(C2ABridge.isSupportedMethod("unknown"))
        assertEquals(null, C2ABridge.parseRequest("{\"method\":\"toast\",\"args\":{}}"))
        assertEquals(null, C2ABridge.parseRequest("{\"method\":\"unknown\",\"args\":[]}"))
        assertEquals(null, C2ABridge.parseRequest("not-json"))
    }

    @Test
    fun externalRequestsRequireMainFrameUserGesture() {
        assertTrue(C2ABridge.mayLaunchExternalRequest(true, true))
        assertFalse(C2ABridge.mayLaunchExternalRequest(true, false))
        assertFalse(C2ABridge.mayLaunchExternalRequest(false, true))
    }

    @Test
    fun remoteCookiesAreAttachedOnlyForHttps() {
        assertTrue(mayAttachRemoteCookies("https"))
        assertTrue(mayAttachRemoteCookies("HTTPS"))
        assertFalse(mayAttachRemoteCookies("http"))
        assertFalse(mayAttachRemoteCookies(null))
    }

    @Test
    fun chunkLimitMatchesThe64KiBBase64BridgeContract() {
        assertTrue(C2ABridge.MAX_CHUNK_BASE64_CHARS == 64 * 1024)
        assertTrue(C2ABridge.MAX_COPY_BYTES == 100 * 1024)
    }

    @Test
    fun abortMarkerIsVisibleImmediatelyBeforeAnyQueuedCleanup() {
        val flags = AbortFlags()
        flags.mark("tx_1", 1234L)
        assertTrue(flags.contains("tx_1"))
        flags.removeExpired(now = 61_235L, idleMs = Downloads.IDLE_MS)
        assertFalse(flags.contains("tx_1"))
    }

    @Test
    fun acceptsExact100MiBBoundaryAndRejectsTheNextByte() {
        assertTrue(canAcceptBytes(0L, Downloads.MAX))
        assertTrue(canAcceptBytes(Downloads.MAX - 1L, 1L))
        assertFalse(canAcceptBytes(Downloads.MAX, 1L))
        assertFalse(canAcceptBytes(-1L, 0L))
        assertFalse(canAcceptBytes(0L, Downloads.MAX + 1L))
    }

    @Test
    fun cameraHandoffRetainsUriAndSweepsOnlyExpiredCaptureFiles() {
        assertFalse(CaptureFileCleanupPolicy.shouldDeleteImmediately(true, true))
        assertTrue(CaptureFileCleanupPolicy.shouldDeleteImmediately(true, false))
        assertTrue(CaptureFileCleanupPolicy.shouldDeleteImmediately(false, true))

        val now = System.currentTimeMillis()
        assertTrue(CaptureFileCleanupPolicy.isExpired(
            now - CaptureFileCleanupPolicy.RETENTION_MS,
            now
        ))
        assertFalse(CaptureFileCleanupPolicy.isExpired(
            now - CaptureFileCleanupPolicy.RETENTION_MS + 1,
            now
        ))

        val directory = Files.createTempDirectory("c2a-capture-lease").toFile()
        try {
            val expired = directory.resolve("cap_1.jpg").apply { writeText("expired") }
            val recent = directory.resolve("cap_2.jpg").apply { writeText("recent") }
            val unrelated = directory.resolve("keep.txt").apply { writeText("keep") }
            assertTrue(expired.setLastModified(now - CaptureFileCleanupPolicy.RETENTION_MS))
            assertTrue(recent.setLastModified(now - CaptureFileCleanupPolicy.RETENTION_MS + 1))

            assertEquals(1, CaptureFileCleanupPolicy.sweepStale(directory, now))
            assertFalse(expired.exists())
            assertTrue(recent.exists())
            assertTrue(unrelated.exists())
        } finally {
            directory.deleteRecursively()
        }
    }
}
