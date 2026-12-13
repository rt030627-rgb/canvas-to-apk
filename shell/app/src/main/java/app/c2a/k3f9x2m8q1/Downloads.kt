package app.c2a.k3f9x2m8q1

import android.app.Activity
import android.app.DownloadManager
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.Handler
import android.os.HandlerThread
import android.os.SystemClock
import android.provider.MediaStore
import android.util.Base64
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.widget.Toast
import java.io.File
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicBoolean

internal fun mayAttachRemoteCookies(scheme: String?): Boolean =
    scheme.equals("https", ignoreCase = true)

/** Serializes blob transfers off the WebView thread and publishes complete files only. */
class Downloads(private val act: MainActivity) {
    private class Tx(val name: String, val mime: String, val file: File, val out: java.io.OutputStream) {
        var written = 0L
        var lastAt = SystemClock.elapsedRealtime()
    }

    private val txs = ConcurrentHashMap<String, Tx>()
    private val aborted = AbortFlags()
    private val io = HandlerThread("c2a-io").apply { start() }
    private val h = Handler(io.looper)
    private val closed = AtomicBoolean(false)
    private val started = AtomicBoolean(false)

    private val sweeper = object : Runnable {
        override fun run() {
            if (closed.get()) return
            val now = SystemClock.elapsedRealtime()
            txs.entries.filter { now - it.value.lastAt > IDLE_MS }
                .map { it.key }.forEach(::abort)
            aborted.removeExpired(now, IDLE_MS)
            h.postDelayed(this, SWEEP_INTERVAL_MS)
        }
    }

    fun start() {
        if (!closed.get() && started.compareAndSet(false, true)) h.post(sweeper)
    }

    /** The aborted marker is set on the caller thread before cleanup is queued. */
    fun abort(id: String) {
        if (!C2ABridge.isValidTransferId(id)) return
        aborted.mark(id, SystemClock.elapsedRealtime())
        if (closed.get()) return
        h.post {
            val tx = txs.remove(id) ?: return@post
            runCatching { tx.out.close() }
            tx.file.delete()
        }
    }

    fun saveChunk(name: String, mime: String, b64: String, isLast: Boolean, transferId: String) {
        if (closed.get() || !C2ABridge.isValidTransferId(transferId) ||
            !C2ABridge.isValidFileName(name) || !C2ABridge.isValidMime(mime) ||
            b64.length > C2ABridge.MAX_CHUNK_BASE64_CHARS
        ) return

        val bytes = try {
            if (b64.isEmpty()) ByteArray(0) else Base64.decode(b64, Base64.DEFAULT)
        } catch (e: IllegalArgumentException) {
            toast("저장 데이터 형식이 올바르지 않습니다")
            return
        }
        if (bytes.size.toLong() > MAX) {
            abort(transferId)
            toast("100MB 초과 파일은 저장할 수 없습니다")
            return
        }

        h.post {
            if (closed.get() || aborted.contains(transferId)) return@post
            val existing = txs[transferId]
            val written = existing?.written ?: 0L
            if (!canAcceptBytes(written, bytes.size.toLong())) {
                abort(transferId)
                toast("100MB 초과 파일은 저장할 수 없습니다")
                return@post
            }

            val tx = try {
                existing ?: run {
                    val file = File(act.cacheDir, "dl_${System.nanoTime()}_$transferId.bin")
                    Tx(name, mime, file, file.outputStream()).also { txs[transferId] = it }
                }
            } catch (e: Exception) {
                toast("저장 실패: ${e.message}")
                return@post
            }

            tx.lastAt = SystemClock.elapsedRealtime()
            try {
                tx.out.write(bytes)
                tx.written += bytes.size
            } catch (e: Exception) {
                abort(transferId)
                toast("저장 실패: ${e.message}")
                return@post
            }
            if (!isLast) return@post

            txs.remove(transferId, tx)
            try {
                tx.out.flush()
                tx.out.close()
            } catch (e: Exception) {
                tx.file.delete()
                toast("저장 실패: ${e.message}")
                return@post
            }

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                try {
                    publish(tx.file, tx.name, tx.mime)
                    toast("저장됨: Downloads/c2a/${tx.name}")
                } catch (e: Exception) {
                    toast("저장 실패: ${e.message}")
                } finally {
                    tx.file.delete()
                }
            } else {
                // Ownership transfers to the asynchronous SAF callback; do not delete here.
                try {
                    val accepted = act.requestSafSave(tx.file, tx.name, tx.mime)
                    if (!accepted) {
                        tx.file.delete()
                        toast("저장 중입니다 — 대화상자를 닫은 뒤 다시 시도하세요")
                    }
                } catch (e: Exception) {
                    tx.file.delete()
                    toast("저장 대화상자를 열 수 없습니다: ${e.message}")
                }
            }
        }
    }

    /** Download a regular HTTP(S) attachment through Android's system download service. */
    fun enqueueRemote(url: String, userAgent: String?, contentDisposition: String?, mime: String?) {
        if (closed.get()) return
        val uri = runCatching { Uri.parse(url) }.getOrNull() ?: return
        if (uri.scheme !in setOf("http", "https") || uri.host.isNullOrBlank()) return
        val proposed = URLUtil.guessFileName(url, contentDisposition, mime)
        val name = proposed.takeIf(C2ABridge::isValidFileName)
            ?: "download_${System.currentTimeMillis()}"
        try {
            val manager = act.getSystemService(Context.DOWNLOAD_SERVICE) as? DownloadManager
                ?: throw IOException("DownloadManager를 사용할 수 없습니다")
            val request = DownloadManager.Request(uri)
                .setTitle(name)
                .setDescription("c2a 다운로드")
                .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "c2a/$name")
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            if (!mime.isNullOrBlank()) request.setMimeType(mime.take(C2ABridge.MAX_MIME_LENGTH))
            if (!userAgent.isNullOrBlank()) request.addRequestHeader("User-Agent", userAgent)
            if (mayAttachRemoteCookies(uri.scheme)) {
                CookieManager.getInstance().getCookie(url)?.let { request.addRequestHeader("Cookie", it) }
            }
            manager.enqueue(request)
            toast("다운로드 시작: $name")
        } catch (e: Exception) {
            toast("다운로드를 시작할 수 없습니다: ${e.message}")
        }
    }

    @Suppress("NewApi")
    private fun publish(file: File, name: String, mime: String) {
        val resolver = act.contentResolver
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI,
            android.content.ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, name)
                put(MediaStore.Downloads.MIME_TYPE, mime.ifBlank { "application/octet-stream" })
                put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/c2a")
                put(MediaStore.Downloads.IS_PENDING, 1)
            }) ?: throw IOException("MediaStore insert 실패")

        try {
            val output = resolver.openOutputStream(uri, "w") ?: throw IOException("출력 스트림을 열 수 없습니다")
            output.use { destination -> file.inputStream().use { it.copyTo(destination) } }
            val published = resolver.update(uri, android.content.ContentValues().apply {
                put(MediaStore.Downloads.IS_PENDING, 0)
            }, null, null)
            if (published <= 0) throw IOException("다운로드 공개 처리 실패")
        } catch (e: Exception) {
            resolver.delete(uri, null, null)
            throw e
        }
    }

    private fun toast(message: String) {
        if (closed.get()) return
        act.runOnUiThread {
            if (!act.isFinishing && !act.isDestroyed) {
                Toast.makeText(act, message.take(200), Toast.LENGTH_LONG).show()
            }
        }
    }

    fun close() {
        if (!closed.compareAndSet(false, true)) return
        h.removeCallbacks(sweeper)
        h.post {
            txs.values.toList().forEach { tx ->
                runCatching { tx.out.close() }
                tx.file.delete()
            }
            txs.clear()
            io.quitSafely()
        }
    }

    internal companion object {
        internal const val MAX = 100L * 1024 * 1024
        internal const val IDLE_MS = 60_000L
        private const val SWEEP_INTERVAL_MS = 15_000L
    }
}

/** Pure, JVM-testable abort marker set synchronously before transfer cleanup is queued. */
internal class AbortFlags {
    private val markedAt = ConcurrentHashMap<String, Long>()

    fun mark(id: String, now: Long) {
        markedAt[id] = now
    }

    fun contains(id: String): Boolean = markedAt.containsKey(id)

    fun removeExpired(now: Long, idleMs: Long) {
        markedAt.entries.filter { now - it.value > idleMs }.map { it.key }.forEach(markedAt::remove)
    }
}

/** Overflow-safe per-transfer size contract shared by the runtime and local JVM tests. */
internal fun canAcceptBytes(written: Long, incoming: Long): Boolean =
    written >= 0 && incoming >= 0 && written <= Downloads.MAX && incoming <= Downloads.MAX - written
