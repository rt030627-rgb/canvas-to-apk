package app.c2a.k3f9x2m8q1

import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import androidx.core.content.FileProvider
import java.io.File
import java.io.FileNotFoundException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicReference

/** Pure cleanup policy, separated from Android APIs for local JVM regression tests. */
internal object CaptureFileCleanupPolicy {
    internal const val RETENTION_MS = 24L * 60 * 60 * 1000
    private val captureName = Regex("^cap_[0-9]+\\.jpg$")

    internal fun isManagedCaptureName(name: String): Boolean = captureName.matches(name)

    internal fun isManagedCapture(file: File): Boolean =
        file.isFile && isManagedCaptureName(file.name)

    internal fun isExpired(lastModified: Long, now: Long): Boolean =
        lastModified >= 0 && now >= lastModified && now - lastModified >= RETENTION_MS

    internal fun shouldDeleteImmediately(validCapture: Boolean, callbackDelivered: Boolean): Boolean =
        !validCapture || !callbackDelivered

    internal fun sweepStale(directory: File, now: Long): Int {
        val files = directory.listFiles() ?: return 0
        return files.count { file ->
            isManagedCapture(file) && isExpired(file.lastModified(), now) && file.delete()
        }
    }
}

/**
 * Owns handed-off camera files for a bounded lease. The lease is refreshed when WebView opens the
 * FileProvider URI, and stale files are swept on app entry, before capture, and after lease expiry.
 */
internal object CaptureFileLease {
    private val handler = Handler(Looper.getMainLooper())
    private val expiryTasks = ConcurrentHashMap<String, Runnable>()

    fun retain(file: File) {
        if (!CaptureFileCleanupPolicy.isManagedCapture(file)) return
        val directory = file.parentFile ?: return
        val path = file.absolutePath
        file.setLastModified(System.currentTimeMillis())
        val taskRef = AtomicReference<Runnable>()
        val task = Runnable {
            taskRef.get()?.let { expiryTasks.remove(path, it) }
            CaptureFileCleanupPolicy.sweepStale(directory, System.currentTimeMillis())
        }
        taskRef.set(task)
        expiryTasks.put(path, task)?.let(handler::removeCallbacks)
        handler.postDelayed(task, CaptureFileCleanupPolicy.RETENTION_MS)
    }

    fun sweepStale(directory: File): Int =
        CaptureFileCleanupPolicy.sweepStale(directory, System.currentTimeMillis())
}

/** FileProvider that renews the cleanup lease when WebView actually opens a capture URI. */
class C2ACaptureFileProvider : FileProvider() {
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        val descriptor = super.openFile(uri, mode)
            ?: throw FileNotFoundException(uri.toString())
        if (mode == "r") captureFile(uri)?.let(CaptureFileLease::retain)
        return descriptor
    }

    private fun captureFile(uri: Uri): File? {
        val appContext = context ?: return null
        val segments = uri.pathSegments
        if (segments.size != 2 || segments[0] != "c2a_capture") return null
        val name = segments[1]
        if (!CaptureFileCleanupPolicy.isManagedCaptureName(name)) return null

        val root = File(appContext.cacheDir, "capture").canonicalFile
        val file = File(root, name).canonicalFile
        return file.takeIf { it.parentFile == root }
    }
}
