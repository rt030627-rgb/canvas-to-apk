package app.c2a.k3f9x2m8q1

import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewAssetLoader
import java.util.Locale

internal class AssetClient(
    private val act: MainActivity,
    private val bridge: C2ABridge,
    private val onTrustedChanged: (Boolean) -> Unit
) : WebViewClient() {
    /** Clear the initial about:blank entry once, after the first page finishes loading. */
    private var historyCleared = false

    private val loader = WebViewAssetLoader.Builder()
        .addPathHandler("/assets/", MimeHandler(act))
        // M11: Do not expose app resources through a /res/ handler.
        .build()

    // Runs on a worker thread. Keep this path free of View and UI-thread operations.
    override fun shouldInterceptRequest(
        view: WebView,
        request: WebResourceRequest
    ): WebResourceResponse? = loader.shouldInterceptRequest(request.url)

    override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
        super.onPageStarted(view, url, favicon)
        // This callback is for the top-level navigation. Trust only the exact
        // appassets page; about:blank/srcdoc and non-appasset URLs stay denied.
        val trusted = url?.let {
            runCatching { C2ABridge.isTrustedAssetUrl(Uri.parse(it)) }.getOrDefault(false)
        } == true
        onTrustedChanged(trusted)
        bridge.trusted = trusted
    }

    override fun onPageFinished(view: WebView, url: String?) {
        super.onPageFinished(view, url)
        if (!historyCleared) {
            view.clearHistory()
            historyCleared = true
        }
        act.applyInsetsNow(view) // Reinject immersive CSS insets after each page load.
        bridge.initializeTrustedWrapper(view)
        act.injectVirtualDpadIfEnabled(view, url)
    }

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
        val uri = request.url
        val scheme = uri.scheme?.lowercase(Locale.ROOT)
        if (!request.isForMainFrame) {
            // Permit ordinary HTTP(S) subframe embedding; consume every other
            // scheme so frames cannot trigger external intents.
            return scheme !in WEB_SCHEMES
        }
        return when (scheme) {
            "http", "https" -> {
                if (C2ABridge.isTrustedAssetUrl(uri)) {
                    false
                } else if (C2ABridge.mayLaunchExternalRequest(request.isForMainFrame, request.hasGesture())) {
                    act.openCustomTab(uri) // P0-4 compile-time stub.
                    true
                } else true
            }
            "intent" -> {
                if (C2ABridge.mayLaunchExternalRequest(request.isForMainFrame, request.hasGesture())) {
                    act.tryStartIntent(uri)
                }
                true
            }
            else -> {
                if (
                    C2ABridge.isExternalAppScheme(scheme) &&
                    C2ABridge.mayLaunchExternalRequest(request.isForMainFrame, request.hasGesture())
                ) {
                    runCatching { act.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
                }
                true
            }
        }
    }

    private companion object {
        val WEB_SCHEMES = setOf("http", "https")
    }
}
