package app.c2a.k3f9x2m8q1

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.graphics.Color
import android.net.Uri
import android.webkit.WebView
import android.widget.Toast
import androidx.webkit.WebMessageCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONArray
import org.json.JSONObject
import java.nio.charset.StandardCharsets
import java.util.Locale

/** Native actions reachable only through the trusted top-level C2A asset document. */
class C2ABridge(
    private val act: MainActivity,
    private val web: WebView,
    private val downloads: Downloads,
    @Volatile var trusted: Boolean = false
) {
    @Volatile private var listenerInstalled = false

    /** Install the caller-aware listener; no fallback is permitted if unsupported. */
    fun installWebMessageListener(): Boolean {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) return false
        return runCatching {
            WebViewCompat.addWebMessageListener(
                web,
                NATIVE_OBJECT,
                setOf(TRUSTED_ORIGIN),
                object : WebViewCompat.WebMessageListener {
                    override fun onPostMessage(
                        view: WebView,
                        message: WebMessageCompat,
                        sourceOrigin: Uri,
                        isMainFrame: Boolean,
                        replyProxy: androidx.webkit.JavaScriptReplyProxy
                    ) {
                        // The listener allowlist is defense in depth; retain exact checks here.
                        if (!isTrustedMessageCaller(sourceOrigin.toString(), isMainFrame)) return
                        dispatch(message.data ?: return)
                    }
                }
            )
            listenerInstalled = true
        }.map { true }.getOrDefault(false)
    }

    /** Inject the legacy window.C2A method shape only into a trusted top-level document. */
    fun initializeTrustedWrapper(view: WebView) {
        if (!listenerInstalled || !trusted || !isTrustedAssetUrl(Uri.parse(view.url ?: ""))) return
        view.evaluateJavascript(WRAPPER_SCRIPT, null)
    }

    private fun dispatch(raw: String) {
        val request = parseRequest(raw) ?: return
        when (request.method) {
            "toast" -> request.string(0)?.let { toast(it) }
            "copy" -> request.string(0)?.let { copy(it) }
            "share" -> request.string(0)?.let { share(it, request.nullableString(1)) }
            "openExternal" -> request.string(0)?.let { openExternal(it) }
            "setThemeColor" -> request.string(0)?.let { setThemeColor(it) }
            "exit" -> if (request.args.length() == 0) exit()
            "saveChunk" -> {
                val name = request.string(0)
                val mime = request.string(1)
                val b64 = request.string(2)
                val isLast = request.boolean(3)
                val transferId = request.string(4)
                if (name != null && mime != null && b64 != null && isLast != null && transferId != null) {
                    saveChunk(name, mime, b64, isLast, transferId)
                }
            }
            "abortSave" -> request.string(0)?.let { abortSave(it) }
        }
    }

    private fun guard(block: () -> Unit) {
        if (trusted && isTrustedAssetUrl(Uri.parse(web.url ?: ""))) act.runOnUiThread(block)
    }

    private fun toast(msg: String) = guard {
        Toast.makeText(act, msg.take(200), Toast.LENGTH_SHORT).show()
    }

    private fun copy(text: String) = guard {
        if (text.toByteArray(StandardCharsets.UTF_8).size > MAX_COPY_BYTES) {
            Toast.makeText(act, act.getString(R.string.copy_content_too_long), Toast.LENGTH_SHORT).show()
            return@guard
        }
        act.getSystemService(ClipboardManager::class.java)
            .setPrimaryClip(ClipData.newPlainText("c2a", text))
        Toast.makeText(act, act.getString(R.string.copied), Toast.LENGTH_SHORT).show()
    }

    private fun share(text: String, url: String?) = guard {
        val intent = Intent(Intent.ACTION_SEND).setType("text/plain")
            .putExtra(Intent.EXTRA_TEXT, listOfNotNull(text, url).joinToString("\n"))
        act.startActivity(Intent.createChooser(intent, null))
    }

    private fun openExternal(url: String) {
        if (!trusted || !isTrustedAssetUrl(Uri.parse(web.url ?: ""))) return
        val uri = Uri.parse(url)
        if (!isExternalWebTarget(uri.scheme, uri.host)) return
        act.runOnUiThread { act.openCustomTab(uri) }
    }

    private fun setThemeColor(hex: String) = guard {
        runCatching { Color.parseColor(hex) }
            .onSuccess { Theme.apply(act, web, it) }
    }

    private fun exit() = guard { act.finish() }

    private fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, transferId: String) {
        if (!trusted || !isTrustedAssetUrl(Uri.parse(web.url ?: ""))) return
        if (!isValidTransferId(transferId) || !isValidFileName(name) ||
            !isValidMime(mime) || b64.length > MAX_CHUNK_BASE64_CHARS
        ) return
        downloads.saveChunk(name, mime, b64, isLast, transferId)
    }

    private fun abortSave(transferId: String) {
        if (!trusted || !isTrustedAssetUrl(Uri.parse(web.url ?: "")) || !isValidTransferId(transferId)) return
        downloads.abort(transferId)
    }

    internal companion object {
        internal const val TRUSTED_ORIGIN = "https://appassets.androidplatform.net"
        internal const val NATIVE_OBJECT = "__c2aNative"
        internal val TX_ID = Regex("^[A-Za-z0-9_-]{1,32}$")
        internal const val MAX_FILE_NAME_LENGTH = 128
        internal const val MAX_MIME_LENGTH = 128
        internal const val MAX_CHUNK_BASE64_CHARS = 64 * 1024
        internal const val MAX_COPY_BYTES = 100 * 1024
        internal const val INTERNAL_ASSET_HOST = "appassets.androidplatform.net"
        internal const val INTERNAL_ASSET_SCHEME = "https"
        internal const val INTERNAL_ASSET_PATH_PREFIX = "/assets/"
        private val EXTERNAL_APP_SCHEMES = setOf("tel", "mailto", "sms", "intent")
        private const val FORBIDDEN_FILE_NAME_CHARS = "/\\:*?\"<>|\u0000"

        private val WRAPPER_SCRIPT = """
            (function() {
              const n = window.__c2aNative;
              if (!n || typeof n.postMessage !== 'function') return;
              const send = (method, args) => n.postMessage(JSON.stringify({method: method, args: args}));
              window.C2A = Object.freeze({
                toast: (msg) => send('toast', [msg]),
                copy: (text) => send('copy', [text]),
                share: (text, url) => send('share', [text, url == null ? null : url]),
                openExternal: (url) => send('openExternal', [url]),
                setThemeColor: (hex) => send('setThemeColor', [hex]),
                exit: () => send('exit', []),
                saveChunk: (name, mime, b64, isLast, transferId) => send('saveChunk', [name, mime, b64, !!isLast, transferId]),
                abortSave: (transferId) => send('abortSave', [transferId])
              });
            })();
        """.trimIndent()

        internal fun isTrustedMessageCaller(sourceOrigin: String?, isMainFrame: Boolean): Boolean =
            isMainFrame && sourceOrigin == TRUSTED_ORIGIN

        internal data class Request(val method: String, val args: JSONArray) {
            fun string(index: Int): String? = args.opt(index).takeIf { it is String } as String?
            fun nullableString(index: Int): String? =
                if (index >= args.length() || args.isNull(index)) null else string(index)
            fun boolean(index: Int): Boolean? = args.opt(index).takeIf { it is Boolean } as Boolean?
        }

        internal fun parseRequest(raw: String): Request? = runCatching {
            val obj = JSONObject(raw)
            val method = obj.optString("method", "")
            val args = obj.optJSONArray("args") ?: return@runCatching null
            if (isSupportedMethod(method)) Request(method, args) else null
        }.getOrNull()

        internal fun isSupportedMethod(method: String): Boolean = method in VALID_METHODS

        private val VALID_METHODS = setOf(
            "toast", "copy", "share", "openExternal", "setThemeColor", "exit", "saveChunk", "abortSave"
        )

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

        internal fun isExternalAppScheme(scheme: String?): Boolean =
            scheme?.lowercase(Locale.ROOT) in EXTERNAL_APP_SCHEMES
    }
}
