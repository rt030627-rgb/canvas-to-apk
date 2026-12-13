package app.c2a.k3f9x2m8q1

import android.content.Context
import android.webkit.WebResourceResponse
import androidx.webkit.WebViewAssetLoader
import java.io.ByteArrayInputStream
import java.util.Locale

/** Serves packaged assets with stable MIME types required by ESM and WebAssembly. */
internal class MimeHandler(private val ctx: Context) : WebViewAssetLoader.PathHandler {
    private val assets = WebViewAssetLoader.AssetsPathHandler(ctx)

    override fun handle(path: String): WebResourceResponse = mapExistingAssetResponse(
        response = assets.handle(path),
        missing = ::missingAssetResponse
    ) { response ->
        val mime = mimeTypeFor(path) ?: return@mapExistingAssetResponse response
        val encoding = if (
            mime.startsWith("text/") || mime.contains("json") || mime.contains("javascript")
        ) {
            "utf-8"
        } else {
            null
        }
        WebResourceResponse(mime, encoding, response.data)
    }

    private fun missingAssetResponse(): WebResourceResponse {
        val contract = missingAssetResponseContract()
        return WebResourceResponse(
            contract.mimeType,
            contract.encoding,
            contract.statusCode,
            contract.reasonPhrase,
            contract.headers,
            ByteArrayInputStream(contract.body)
        )
    }

    internal companion object {
        private val MIME = mapOf(
            "html" to "text/html",
            "htm" to "text/html",
            "js" to "text/javascript",
            "mjs" to "text/javascript",
            "css" to "text/css",
            "json" to "application/json",
            "map" to "application/json",
            "wasm" to "application/wasm",
            "svg" to "image/svg+xml",
            "png" to "image/png",
            "jpg" to "image/jpeg",
            "jpeg" to "image/jpeg",
            "gif" to "image/gif",
            "webp" to "image/webp",
            "ico" to "image/x-icon",
            "woff2" to "font/woff2",
            "woff" to "font/woff",
            "ttf" to "font/ttf",
            "otf" to "font/otf",
            "mp4" to "video/mp4",
            "webm" to "video/webm",
            "mp3" to "audio/mpeg",
            "txt" to "text/plain",
            "csv" to "text/csv",
            "pdf" to "application/pdf"
        )

        internal fun mimeTypeFor(path: String): String? {
            val extension = path.substringAfterLast('.', "").lowercase(Locale.ROOT)
            return MIME[extension]
        }
    }
}

/** Pure response contract kept independently testable on the local JVM. */
internal data class MissingAssetResponseContract(
    val mimeType: String,
    val encoding: String?,
    val statusCode: Int,
    val reasonPhrase: String,
    val headers: Map<String, String>,
    val body: ByteArray
)

internal fun missingAssetResponseContract() = MissingAssetResponseContract(
    mimeType = "text/plain",
    encoding = "utf-8",
    statusCode = 404,
    reasonPhrase = "Not Found",
    headers = mapOf("Cache-Control" to "no-store"),
    body = ByteArray(0)
)

/** Returns the missing response before any existing-asset MIME transformation can run. */
internal inline fun <T> mapExistingAssetResponse(
    response: T?,
    missing: () -> T,
    transformExisting: (T) -> T
): T {
    val asset = response ?: return missing()
    return transformExisting(asset)
}
