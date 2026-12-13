package app.c2a.k3f9x2m8q1

import android.app.Activity
import android.graphics.drawable.ColorDrawable
import android.webkit.WebView
import androidx.core.view.WindowInsetsControllerCompat

object Theme {
    fun luminance(color: Int): Double {
        fun channel(shift: Int): Double {
            val value = ((color ushr shift) and 0xFF) / 255.0
            return if (value <= 0.03928) value / 12.92 else Math.pow((value + 0.055) / 1.055, 2.4)
        }
        return 0.2126 * channel(16) + 0.7152 * channel(8) + 0.0722 * channel(0)
    }

    /** Keeps the window, WebView, and system-bar icon contrast aligned to one theme color. */
    fun apply(act: Activity, web: WebView?, color: Int) {
        act.window.setBackgroundDrawable(ColorDrawable(color))
        web?.setBackgroundColor(color)
        val bars = WindowInsetsControllerCompat(act.window, act.window.decorView)
        val lightBackground = luminance(color) > 0.5
        bars.isAppearanceLightStatusBars = lightBackground
        bars.isAppearanceLightNavigationBars = lightBackground
    }
}
