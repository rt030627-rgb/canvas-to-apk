package app.c2a.k3f9x2m8q1

import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import android.webkit.JsPromptResult
import android.webkit.JsResult
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.widget.EditText
import androidx.appcompat.app.AlertDialog
import androidx.core.content.FileProvider
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean

/** Native dialogs and guarded document/camera selection for the shell WebView. */
internal class ShellChromeClient(
    private val act: MainActivity,
    private val isTrustedTopLevel: () -> Boolean,
    private val launchSingle: (Array<String>) -> Unit,
    private val launchMultiple: (Array<String>) -> Unit,
    private val launchCamera: (Intent) -> Unit
) : WebChromeClient() {
    private val pendingJs = linkedSetOf<PendingJs>()
    private var filePathCallback: ValueCallback<Array<Uri>>? = null
    private var chooserBusy = false
    private var captureFile: File? = null
    private var captureUri: Uri? = null

    private inner class PendingJs(
        private val confirmAction: (String?) -> Unit,
        private val cancelAction: () -> Unit
    ) {
        private val completed = AtomicBoolean(false)
        var dialog: AlertDialog? = null

        fun confirm(value: String? = null) = finish { confirmAction(value) }
        fun cancel() = finish(cancelAction)

        private fun finish(action: () -> Unit) {
            if (!completed.compareAndSet(false, true)) return
            synchronized(pendingJs) { pendingJs.remove(this) }
            runCatching(action)
            val shown = dialog
            dialog = null
            if (shown?.isShowing == true) runCatching { shown.dismiss() }
        }
    }

    override fun onJsAlert(view: WebView?, url: String?, message: String?, result: JsResult): Boolean {
        if (act.isFinishing || act.isDestroyed) {
            result.cancel()
            return true
        }
        val pending = PendingJs({ result.confirm() }, { result.cancel() })
        synchronized(pendingJs) { pendingJs.add(pending) }
        return try {
            val dialog = MaterialAlertDialogBuilder(act)
                .setMessage(message.orEmpty())
                .setPositiveButton(act.getString(R.string.confirm)) { _, _ -> pending.confirm() }
                .setCancelable(false)
                .create()
            pending.dialog = dialog
            dialog.setOnCancelListener { pending.cancel() }
            dialog.show()
            true
        } catch (_: Exception) {
            pending.cancel()
            true
        }
    }

    override fun onJsConfirm(view: WebView?, url: String?, message: String?, result: JsResult): Boolean {
        if (act.isFinishing || act.isDestroyed) {
            result.cancel()
            return true
        }
        val pending = PendingJs({ result.confirm() }, { result.cancel() })
        synchronized(pendingJs) { pendingJs.add(pending) }
        return try {
            val dialog = MaterialAlertDialogBuilder(act)
                .setMessage(message.orEmpty())
                .setPositiveButton(act.getString(R.string.confirm)) { _, _ -> pending.confirm() }
                .setNegativeButton(act.getString(R.string.cancel)) { _, _ -> pending.cancel() }
                .setOnCancelListener { pending.cancel() }
                .create()
            pending.dialog = dialog
            dialog.show()
            true
        } catch (_: Exception) {
            pending.cancel()
            true
        }
    }

    override fun onJsPrompt(
        view: WebView?,
        url: String?,
        message: String?,
        defaultValue: String?,
        result: JsPromptResult
    ): Boolean {
        if (act.isFinishing || act.isDestroyed) {
            result.cancel()
            return true
        }
        val input = EditText(act).apply {
            setText(defaultValue.orEmpty())
            setSelectAllOnFocus(true)
        }
        val pending = PendingJs({ result.confirm(it.orEmpty()) }, { result.cancel() })
        synchronized(pendingJs) { pendingJs.add(pending) }
        return try {
            val dialog = MaterialAlertDialogBuilder(act)
                .setMessage(message.orEmpty())
                .setView(input)
                .setPositiveButton(act.getString(R.string.confirm)) { _, _ -> pending.confirm(input.text.toString()) }
                .setNegativeButton(act.getString(R.string.cancel)) { _, _ -> pending.cancel() }
                .setOnCancelListener { pending.cancel() }
                .create()
            pending.dialog = dialog
            dialog.show()
            true
        } catch (_: Exception) {
            pending.cancel()
            true
        }
    }

    override fun onShowFileChooser(
        webView: WebView?,
        filePathCallback: ValueCallback<Array<Uri>>,
        fileChooserParams: FileChooserParams
    ): Boolean {
        if (!isTrustedTopLevel() || act.isFinishing || act.isDestroyed || chooserBusy) {
            filePathCallback.onReceiveValue(null)
            return true
        }

        this.filePathCallback = filePathCallback
        chooserBusy = true
        val mimes = fileChooserParams.acceptTypes
            .map { it.trim() }
            .filter { it.contains('/') }
            .distinct()
            .toTypedArray()
            .ifEmpty { arrayOf("*/*") }
        val multiple = fileChooserParams.mode == FileChooserParams.MODE_OPEN_MULTIPLE

        return try {
            if (fileChooserParams.isCaptureEnabled && mimes.any { it.startsWith("image/") }) {
                if (!launchCameraOrFallback(mimes, multiple)) finishFileChooser(null)
            } else {
                launchPicker(mimes, multiple)
            }
            true
        } catch (_: Exception) {
            finishFileChooser(null)
            true
        }
    }

    private fun launchCameraOrFallback(mimes: Array<String>, multiple: Boolean): Boolean {
        val directory = File(act.cacheDir, "capture")
        if (!directory.exists() && !directory.mkdirs()) return launchPicker(mimes, multiple)
        CaptureFileLease.sweepStale(directory)
        val file = File(directory, "cap_${System.nanoTime()}.jpg")
        if (!file.createNewFile()) return launchPicker(mimes, multiple)
        return try {
            val uri = FileProvider.getUriForFile(
                act,
                "${act.packageName}.c2a.fileprovider",
                file
            )
            val cameraIntent = Intent(MediaStore.ACTION_IMAGE_CAPTURE)
                .putExtra(MediaStore.EXTRA_OUTPUT, uri)
                .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
            cameraIntent.clipData = ClipData.newRawUri("c2a", uri)
            if (cameraIntent.resolveActivity(act.packageManager) == null) {
                file.delete()
                launchPicker(mimes, multiple)
            } else {
                captureFile = file
                captureUri = uri
                launchCamera(cameraIntent)
                true
            }
        } catch (_: Exception) {
            file.delete()
            captureFile = null
            captureUri = null
            runCatching { launchPicker(mimes, multiple) }.getOrDefault(false)
        }
    }

    private fun launchPicker(mimes: Array<String>, multiple: Boolean): Boolean {
        if (multiple) launchMultiple(mimes) else launchSingle(mimes)
        return true
    }

    internal fun onFileChooserResult(uris: Array<Uri>?) {
        finishFileChooser(uris?.takeIf { it.isNotEmpty() })
    }

    internal fun onCameraResult(success: Boolean) {
        val file = captureFile
        val uri = captureUri
        captureFile = null
        captureUri = null
        val result = if (success && file?.isFile == true && file.length() > 0 && uri != null) {
            arrayOf(uri)
        } else {
            null
        }
        val delivered = finishFileChooser(result)
        if (CaptureFileCleanupPolicy.shouldDeleteImmediately(result != null, delivered)) {
            file?.delete()
        } else {
            file?.let(CaptureFileLease::retain)
        }
    }

    private fun finishFileChooser(uris: Array<Uri>?): Boolean {
        val callback = filePathCallback
        filePathCallback = null
        chooserBusy = false
        if (callback == null) return false
        return runCatching { callback.onReceiveValue(uris) }.isSuccess
    }

    /** Resolve every outstanding WebView callback before the Activity is destroyed. */
    fun dispose() {
        val active = synchronized(pendingJs) { pendingJs.toList() }
        active.forEach(PendingJs::cancel)
        finishFileChooser(null)
        // The external camera may still be writing if the Activity is destroyed before its result.
        captureFile?.let(CaptureFileLease::retain)
        captureFile = null
        captureUri = null
    }
}
