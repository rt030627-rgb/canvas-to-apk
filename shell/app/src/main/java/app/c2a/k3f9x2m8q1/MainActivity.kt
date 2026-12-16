package app.c2a.k3f9x2m8q1

import android.Manifest
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.os.SystemClock
import android.provider.MediaStore
import android.view.View
import android.view.WindowManager
import android.webkit.DownloadListener
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.ActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.browser.customtabs.CustomTabsIntent
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.webkit.WebSettingsCompat
import androidx.webkit.WebViewFeature
import java.io.File
import java.util.Locale

internal const val BACK_HANDLER_SCRIPT = """(function() {
    const c2a = window.__c2a;
    if (c2a && typeof c2a._back === "function" && c2a._back() === true) return true;
    const dialog = document.querySelector("dialog[open]");
    if (dialog) {
        dialog.close();
        return true;
    }
    return false;
})()"""

class MainActivity : ComponentActivity() {
    private lateinit var web: WebView
    private var virtualDpadEnabled = false
    internal lateinit var downloads: Downloads
        private set
    private var chromeClient: ShellChromeClient? = null
    private var lastBackAt = 0L
    private val safLock = Any()
    private var pendingSaf: PendingSaf? = null
    private var safBusy = false
    private var pendingRemoteDownload: RemoteDownload? = null

    private data class PendingSaf(val file: File, val name: String, val mime: String)
    private data class RemoteDownload(
        val url: String,
        val userAgent: String?,
        val contentDisposition: String?,
        val mime: String?
    )

    private val createDocument = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result -> completeSafSave(result) }

    private val openSingleDocument = registerForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri -> chromeClient?.onFileChooserResult(uri?.let { arrayOf(it) }) }

    private val openMultipleDocuments = registerForActivityResult(
        ActivityResultContracts.OpenMultipleDocuments()
    ) { uris -> chromeClient?.onFileChooserResult(uris?.takeIf { it.isNotEmpty() }?.toTypedArray()) }

    private val captureImage = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result -> chromeClient?.onCameraResult(result.resultCode == Activity.RESULT_OK) }

    private val requestDownloadPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        val pending = pendingRemoteDownload
        pendingRemoteDownload = null
        if (pending == null) return@registerForActivityResult
        if (granted) {
            downloads.enqueueRemote(
                pending.url,
                pending.userAgent,
                pending.contentDisposition,
                pending.mime
            )
        } else {
            Toast.makeText(this, getString(R.string.download_permission_required), Toast.LENGTH_LONG).show()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)

        if (PatchMeta.keepScreenOn(this)) {
            window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
        virtualDpadEnabled = PatchMeta.virtualDpad(this)

        CaptureFileLease.sweepStale(File(cacheDir, "capture"))
        val themeColor = PatchMeta.themeColor(this)
        Theme.apply(this, null, themeColor)
        downloads = Downloads(this).also { it.start() }

        val webView = WebView(this).apply {
            setBackgroundColor(themeColor)
            overScrollMode = View.OVER_SCROLL_NEVER
            isVerticalScrollBarEnabled = false
            isHorizontalScrollBarEnabled = false
            settings.apply {
                javaScriptEnabled = true
                domStorageEnabled = true
                if (PatchMeta.zoomLocked(this@MainActivity)) {
                    builtInZoomControls = false
                    displayZoomControls = false
                    setSupportZoom(false)
                } else {
                    builtInZoomControls = true
                    displayZoomControls = false
                    setSupportZoom(true)
                }
                if (WebViewFeature.isFeatureSupported(WebViewFeature.ALGORITHMIC_DARKENING)) {
                    WebSettingsCompat.setAlgorithmicDarkeningAllowed(
                        this,
                        PatchMeta.darkAllowed(this@MainActivity)
                    )
                }
                if (PatchMeta.mediaAutoplay(this@MainActivity)) {
                    mediaPlaybackRequiresUserGesture = false
                }
            }
        }
        web = webView

        val bridge = C2ABridge(this, webView, downloads)
        // WebMessageListener is caller-aware; never fall back to a globally callable
        // JavascriptInterface when the WebView provider does not support it.
        bridge.installWebMessageListener()
        val shellChromeClient = ShellChromeClient(
            act = this,
            isTrustedTopLevel = { isTrustedTopLevelPage() },
            launchSingle = { mimeTypes -> openSingleDocument.launch(mimeTypes) },
            launchMultiple = { mimeTypes -> openMultipleDocuments.launch(mimeTypes) },
            launchCamera = { intent -> captureImage.launch(intent) }
        )
        chromeClient = shellChromeClient
        webView.webChromeClient = shellChromeClient
        webView.setDownloadListener(DownloadListener { url, userAgent, contentDisposition, mimeType, _ ->
            if (isTrustedTopLevelPage()) {
                handleRemoteDownload(url, userAgent, contentDisposition, mimeType)
            }
        })

        val container = FrameLayout(this).apply {
            setBackgroundColor(themeColor)
            addView(
                webView,
                FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.MATCH_PARENT
                )
            )
        }
        setContentView(container)
        applyInsetsPolicy(this, webView, container)
        webView.webViewClient = AssetClient(this, bridge) { trusted ->
            bridge.trusted = trusted
        }
        webView.loadUrl(START_URL)
        installBackHandler(webView)
    }

    private fun installBackHandler(webView: WebView) {
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                webView.evaluateJavascript(BACK_HANDLER_SCRIPT) { result ->
                    if (result == "true") {
                        lastBackAt = 0L
                        return@evaluateJavascript
                    }
                    if (webView.canGoBack()) {
                        webView.goBack()
                        lastBackAt = 0L
                        return@evaluateJavascript
                    }
                    val now = SystemClock.uptimeMillis()
                    if (now - lastBackAt < BACK_EXIT_WINDOW_MS) {
                        finish()
                    } else {
                        lastBackAt = now
                        Toast.makeText(
                            this@MainActivity,
                            getString(R.string.press_back_again_to_exit),
                            Toast.LENGTH_SHORT
                        ).show()
                    }
                }
            }
        })
    }

    internal fun openCustomTab(uri: Uri) {
        if (!C2ABridge.isExternalWebTarget(uri.scheme, uri.host)) return
        val customTab = CustomTabsIntent.Builder()
            .setShowTitle(true)
            .setUrlBarHidingEnabled(true)
            .build()
        customTab.intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        runCatching { customTab.launchUrl(this, uri) }
            .recoverCatching {
                startActivity(Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }
            .onFailure { Toast.makeText(this, getString(R.string.unable_to_open_link), Toast.LENGTH_SHORT).show() }
    }

    /** Parse intent:// only as an implicit browsable VIEW intent with no selector/component. */
    internal fun tryStartIntent(uri: Uri) {
        val parsed = runCatching {
            Intent.parseUri(uri.toString(), Intent.URI_INTENT_SCHEME)
        }.getOrNull() ?: return

        val fallbackUrl = parsed.getStringExtra(BROWSER_FALLBACK_URL)
        parsed.removeExtra(BROWSER_FALLBACK_URL)
        parsed.addCategory(Intent.CATEGORY_BROWSABLE)
        parsed.selector = null
        parsed.component = null

        val scheme = parsed.data?.scheme ?: parsed.scheme
        if (parsed.action != Intent.ACTION_VIEW || scheme.isNullOrBlank() ||
            scheme.lowercase(Locale.ROOT) in BLOCKED_INTENT_SCHEMES
        ) {
            openSafeIntentFallback(fallbackUrl)
            return
        }

        try {
            if (parsed.resolveActivity(packageManager) != null) {
                startActivity(parsed)
                return
            }
        } catch (_: ActivityNotFoundException) {
            // Fall through to the browser fallback, if it is a validated web URL.
        } catch (_: SecurityException) {
            // A package may reject the implicit handoff; never retry it as an explicit intent.
        }
        openSafeIntentFallback(fallbackUrl)
    }

    private fun openSafeIntentFallback(fallbackUrl: String?) {
        if (fallbackUrl.isNullOrBlank()) return
        val fallback = Uri.parse(fallbackUrl)
        if (C2ABridge.isExternalWebTarget(fallback.scheme, fallback.host)) openCustomTab(fallback)
    }

    internal fun requestSafSave(file: File, name: String, mime: String): Boolean {
        val pending = PendingSaf(file, name, mime)
        synchronized(safLock) {
            if (safBusy) return false
            safBusy = true
            pendingSaf = pending
        }

        runOnUiThread {
            if (isFinishing || isDestroyed) {
                takePendingSaf(pending)?.file?.delete()
                return@runOnUiThread
            }
            val intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
                .addCategory(Intent.CATEGORY_OPENABLE)
                .setType(mime.ifBlank { "application/octet-stream" })
                .putExtra(Intent.EXTRA_TITLE, name)
            try {
                createDocument.launch(intent)
            } catch (e: Exception) {
                takePendingSaf(pending)?.file?.delete()
                Toast.makeText(this, getString(R.string.unable_to_open_save_dialog), Toast.LENGTH_LONG).show()
            }
        }
        return true
    }

    private fun completeSafSave(result: ActivityResult) {
        val pending = synchronized(safLock) {
            val saved = pendingSaf
            pendingSaf = null
            safBusy = false
            saved
        } ?: return

        try {
            val uri = result.data?.data
            if (result.resultCode != Activity.RESULT_OK || uri == null) {
                Toast.makeText(this, getString(R.string.save_cancelled), Toast.LENGTH_SHORT).show()
                return
            }
            val output = contentResolver.openOutputStream(uri, "w")
                ?: throw IllegalStateException(getString(R.string.cannot_write_selected_location))
            output.use { destination -> pending.file.inputStream().use { it.copyTo(destination) } }
            Toast.makeText(this, getString(R.string.saved_uri, uri), Toast.LENGTH_LONG).show()
        } catch (e: Exception) {
            Toast.makeText(this, getString(R.string.save_failed, e.message), Toast.LENGTH_LONG).show()
        } finally {
            // R2: SAF temp ownership ends only inside this result callback.
            pending.file.delete()
        }
    }

    private fun takePendingSaf(expected: PendingSaf): PendingSaf? = synchronized(safLock) {
        if (pendingSaf !== expected) return@synchronized null
        val saved = pendingSaf
        pendingSaf = null
        safBusy = false
        saved
    }

    private fun handleRemoteDownload(
        url: String?,
        userAgent: String?,
        contentDisposition: String?,
        mime: String?
    ) {
        if (url.isNullOrBlank()) return
        val uri = Uri.parse(url)
        if (uri.scheme?.lowercase(Locale.ROOT) !in setOf("http", "https") || uri.host.isNullOrBlank()) return
        val request = RemoteDownload(url, userAgent, contentDisposition, mime)
        if (android.os.Build.VERSION.SDK_INT < android.os.Build.VERSION_CODES.Q &&
            checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED
        ) {
            if (pendingRemoteDownload != null) {
                Toast.makeText(this, getString(R.string.download_permission_request_in_progress), Toast.LENGTH_SHORT).show()
                return
            }
            pendingRemoteDownload = request
            requestDownloadPermission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            return
        }
        downloads.enqueueRemote(url, userAgent, contentDisposition, mime)
    }

    internal fun isTrustedTopLevelPage(): Boolean =
        ::web.isInitialized && C2ABridge.isTrustedAssetUrl(Uri.parse(web.url ?: ""))

    internal fun injectVirtualDpadIfEnabled(view: WebView, url: String?) {
        if (!virtualDpadEnabled) return
        val trusted = url?.let {
            runCatching { C2ABridge.isTrustedAssetUrl(Uri.parse(it)) }.getOrDefault(false)
        } == true
        if (trusted) view.evaluateJavascript(VIRTUAL_DPAD_SCRIPT, null)
    }

    private fun releaseVirtualDpadKeys() {
        if (virtualDpadEnabled && ::web.isInitialized) {
            web.evaluateJavascript(VIRTUAL_DPAD_RELEASE_SCRIPT, null)
        }
    }

    override fun onPause() {
        releaseVirtualDpadKeys()
        super.onPause()
    }

    override fun onResume() {
        super.onResume()
        releaseVirtualDpadKeys()
    }

    override fun onDestroy() {
        releaseVirtualDpadKeys()
        chromeClient?.dispose()
        if (::downloads.isInitialized) downloads.close()
        val pending = synchronized(safLock) {
            val saved = pendingSaf
            pendingSaf = null
            safBusy = false
            saved
        }
        // Recover the SAF-owned cache file if the Activity dies while its picker is open.
        pending?.file?.delete()
        if (::web.isInitialized) {
            if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
                runCatching {
                    androidx.webkit.WebViewCompat.removeWebMessageListener(
                        web, C2ABridge.NATIVE_OBJECT
                    )
                }
            }
            web.destroy()
        }
        super.onDestroy()
    }

    private companion object {
        const val START_URL = "https://appassets.androidplatform.net/assets/index.html"
        const val BACK_EXIT_WINDOW_MS = 2_000L
        const val BROWSER_FALLBACK_URL = "browser_fallback_url"
        val BLOCKED_INTENT_SCHEMES = setOf("intent", "javascript", "file", "content")
    }
}
