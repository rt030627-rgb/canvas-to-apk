package app.c2a.k3f9x2m8q1

import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewAssetLoader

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
        val trusted = url?.let {
            runCatching { C2ABridge.isTrustedAssetUrl(Uri.parse(it)) }.getOrDefault(false)
        } ?: false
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
    }

    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
        val uri = request.url
        if (!request.isForMainFrame) return true
        return when (uri.scheme) {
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
                    act.tryStartIntent(uri) // P0-4 compile-time stub.
                }
                true
            }
            "tel", "mailto", "sms" -> {
                if (C2ABridge.mayLaunchExternalRequest(request.isForMainFrame, request.hasGesture())) {
                    runCatching { act.startActivity(Intent(Intent.ACTION_VIEW, uri)) }
                }
                true
            }
            else -> false
        }
    }
}
