package app.c2a.k3f9x2m8q1

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.widget.Toast
import java.nio.charset.StandardCharsets
import java.util.Locale

/** Native actions exposed to the trusted top-level C2A asset document. */
class C2ABridge(
    private val act: MainActivity,
    private val web: WebView,
    private val downloads: Downloads,
    @Volatile var trusted: Boolean = false
) {
    private fun guard(block: () -> Unit) {
        if (trusted) act.runOnUiThread(block)
    }

    @JavascriptInterface
    fun toast(msg: String) = guard {
        Toast.makeText(act, msg.take(200), Toast.LENGTH_SHORT).show()
    }

    @JavascriptInterface
    fun copy(text: String) = guard {
        if (text.toByteArray(StandardCharsets.UTF_8).size > MAX_COPY_BYTES) {
            Toast.makeText(act, "복사할 내용이 너무 깁니다", Toast.LENGTH_SHORT).show()
            return@guard
        }
        act.getSystemService(ClipboardManager::class.java)
            .setPrimaryClip(ClipData.newPlainText("c2a", text))
        Toast.makeText(act, "복사됨", Toast.LENGTH_SHORT).show()
    }

    @JavascriptInterface
    fun share(text: String, url: String?) = guard {
        val intent = Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, listOfNotNull(text, url).joinToString("\n"))
        act.startActivity(Intent.createChooser(intent, null))
    }

    @JavascriptInterface
    fun openExternal(url: String) {
        if (!trusted) return
        val uri = Uri.parse(url)
        if (!isExternalWebTarget(uri.scheme, uri.host)) return
        act.runOnUiThread { act.openCustomTab(uri) }
    }

    @JavascriptInterface
    fun setThemeColor(hex: String) = guard {
        runCatching { Color.parseColor(hex) }
            .onSuccess { Theme.apply(act, web, it) }
    }

    @JavascriptInterface
    fun exit() = guard { act.finish() }

    @JavascriptInterface
    fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, transferId: String) {
        if (!trusted) return
        if (!isValidTransferId(transferId) || !isValidFileName(name) ||
            !isValidMime(mime) || b64.length > MAX_CHUNK_BASE64_CHARS
        ) return
        downloads.saveChunk(name, mime, b64, isLast, transferId)
    }

    @JavascriptInterface
    fun abortSave(transferId: String) {
        if (!trusted || !isValidTransferId(transferId)) return
        downloads.abort(transferId)
    }

    internal companion object {
        /** Kept exact to prevent path traversal through the temporary-file suffix. */
        internal val TX_ID = Regex("^[A-Za-z0-9_-]{1,32}$")
        internal const val MAX_FILE_NAME_LENGTH = 128
        internal const val MAX_MIME_LENGTH = 128
        internal const val MAX_CHUNK_BASE64_CHARS = 64 * 1024
        internal const val MAX_COPY_BYTES = 100 * 1024
        internal const val INTERNAL_ASSET_HOST = "appassets.androidplatform.net"
        internal const val INTERNAL_ASSET_SCHEME = "https"
        internal const val INTERNAL_ASSET_PATH_PREFIX = "/assets/"
        private const val FORBIDDEN_FILE_NAME_CHARS = "/\\:*?\"<>|\u0000"

        internal fun isValidTransferId(value: String): Boolean = TX_ID.matches(value)

        internal fun isValidFileName(value: String): Boolean =
            value.isNotEmpty() && value.length <= MAX_FILE_NAME_LENGTH &&
                value.none { it in FORBIDDEN_FILE_NAME_CHARS }

        internal fun isValidMime(value: String): Boolean = value.length <= MAX_MIME_LENGTH

        internal fun isExternalWebTarget(scheme: String?, host: String?): Boolean {
            val normalizedScheme = scheme?.lowercase(Locale.ROOT)
            return normalizedScheme in setOf("http", "https") && !host.isNullOrBlank() &&
                !host.equals(INTERNAL_ASSET_HOST, ignoreCase = true)
        }

        internal fun isTrustedAssetUrl(uri: Uri): Boolean = isTrustedAssetOrigin(
            uri.scheme, uri.host, uri.port, uri.userInfo, uri.path
        )

        internal fun isTrustedAssetOrigin(
            scheme: String?, host: String?, port: Int, userInfo: String?, path: String?
        ): Boolean =
            scheme.equals(INTERNAL_ASSET_SCHEME, ignoreCase = true) &&
                host.equals(INTERNAL_ASSET_HOST, ignoreCase = true) &&
                port == -1 && userInfo == null && path?.startsWith(INTERNAL_ASSET_PATH_PREFIX) == true

        internal fun mayLaunchExternalRequest(isForMainFrame: Boolean, hasGesture: Boolean): Boolean =
            isForMainFrame && hasGesture
    }
}
