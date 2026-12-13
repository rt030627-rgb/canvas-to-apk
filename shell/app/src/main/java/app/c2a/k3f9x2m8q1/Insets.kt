package app.c2a.k3f9x2m8q1

import android.os.Build
import android.webkit.WebView
import android.widget.FrameLayout
import androidx.core.graphics.Insets
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

private val TYPE_BARS =
    WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()

private var lastInsets: WindowInsetsCompat? = null

internal data class InsetsPadding(val left: Int, val top: Int, val right: Int, val bottom: Int)

internal fun containerPaddingFor(
    immersive: Boolean,
    left: Int,
    top: Int,
    right: Int,
    bottom: Int
): InsetsPadding = if (immersive) {
    InsetsPadding(0, 0, 0, 0)
} else {
    InsetsPadding(left, top, right, bottom)
}

/** M139+ WebView resizes its visual viewport for IME; older versions need an explicit inset. */
internal fun webHandlesIme(): Boolean {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return false
    val version = WebView.getCurrentWebViewPackage()?.versionName ?: return false
    return (version.substringBefore('.').toIntOrNull() ?: 0) >= 139
}

internal fun applyInsetsPolicy(act: MainActivity, web: WebView, container: FrameLayout) {
    val immersive = PatchMeta.immersive(act)
    ViewCompat.setOnApplyWindowInsetsListener(container) { view, insets ->
        lastInsets = insets
        if (!immersive) {
            // pad: protect content from system bars/cutouts; avoid double IME resizing on M139+.
            val types = if (webHandlesIme()) {
                TYPE_BARS
            } else {
                TYPE_BARS or WindowInsetsCompat.Type.ime()
            }
            val contentInsets = insets.getInsets(types)
            val padding = containerPaddingFor(
                immersive = false,
                left = contentInsets.left,
                top = contentInsets.top,
                right = contentInsets.right,
                bottom = contentInsets.bottom
            )
            view.setPadding(padding.left, padding.top, padding.right, padding.bottom)
        } else {
            val padding = containerPaddingFor(
                immersive = true,
                left = 0,
                top = 0,
                right = 0,
                bottom = 0
            )
            view.setPadding(padding.left, padding.top, padding.right, padding.bottom)
            val bars = insets.getInsets(TYPE_BARS)
            val imeBottom = if (webHandlesIme()) {
                0
            } else {
                insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
            }
            web.post { injectInsets(web, bars, imeBottom) }
        }
        WindowInsetsCompat.CONSUMED
    }
    ViewCompat.requestApplyInsets(container)
}

private fun injectInsets(web: WebView, bars: Insets, imeBottom: Int) {
    web.evaluateJavascript(
        "(function(s){s.setProperty('--c2a-inset-top','${bars.top}px');" +
            "s.setProperty('--c2a-inset-right','${bars.right}px');" +
            "s.setProperty('--c2a-inset-bottom','${bars.bottom}px');" +
            "s.setProperty('--c2a-inset-left','${bars.left}px');" +
            "s.setProperty('--c2a-inset-ime','${imeBottom}px');})(document.documentElement.style);",
        null
    )
}

/** Reinjects immersive CSS insets after a page load or reload. */
internal fun MainActivity.applyInsetsNow(web: WebView) {
    if (!PatchMeta.immersive(this)) return
    val insets = lastInsets ?: return
    val bars = insets.getInsets(TYPE_BARS)
    val imeBottom = if (webHandlesIme()) {
        0
    } else {
        insets.getInsets(WindowInsetsCompat.Type.ime()).bottom
    }
    injectInsets(web, bars, imeBottom)
}
