# @JavascriptInterface method names are part of the WebView bridge contract.
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}

# Entry classes referenced by absolute names in the manifest / runtime.
-keep class app.c2a.k3f9x2m8q1.MainActivity { *; }
-keep class app.c2a.k3f9x2m8q1.C2ABridge { *; }
-keep class app.c2a.k3f9x2m8q1.AssetClient { *; }
-keep class app.c2a.k3f9x2m8q1.ShellChromeClient { *; }
-dontwarn org.chromium.**
