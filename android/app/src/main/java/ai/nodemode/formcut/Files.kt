package ai.nodemode.formcut

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

object Files {
    const val MOST_BYTES = 4L * 1024 * 1024 * 1024
    private const val NAME_MAX = 120
    private val unsafe = Regex("[^\\p{L}\\p{M}\\p{N} ._()-]")

    class TooLarge : IOException("too large")

    fun home(context: Context): File = File(context.filesDir, "Formcut").canonicalFile

    fun displayName(context: Context, uri: Uri): String? = runCatching {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        }
    }.getOrNull() ?: uri.lastPathSegment?.substringAfterLast('/')

    private fun size(context: Context, uri: Uri): Long? = runCatching {
        context.contentResolver.query(uri, arrayOf(OpenableColumns.SIZE), null, null, null)?.use { cursor ->
            if (cursor.moveToFirst() && !cursor.isNull(0)) cursor.getLong(0) else null
        }
    }.getOrNull()

    /** A shared or picked file, from a content: address only, copied into formcut's inbox, never more than MOST_BYTES. */
    fun bringIn(context: Context, uri: Uri): File {
        if (uri.scheme != "content") throw IOException("only content: addresses are taken")
        if ((size(context, uri) ?: 0L) > MOST_BYTES) throw TooLarge()
        val given = displayName(context, uri)?.let { unsafe.replace(it, "_").trim('.', ' ') }.orEmpty()
        var name = given.ifEmpty { "Shared file" }.take(NAME_MAX)
        while (name.toByteArray().size > 240) name = name.dropLast(1)
        val inbox = File(home(context), "Inbox").apply { mkdirs() }
        var target = File(inbox, name)
        var n = 2
        while (target.exists()) target = File(inbox, "${name.substringBeforeLast('.')} ($n).${name.substringAfterLast('.', "bin")}").also { n++ }
        val input = context.contentResolver.openInputStream(uri) ?: throw IOException("the file could not be opened")
        try {
            input.use { source ->
                FileOutputStream(target).use { out ->
                    val buffer = ByteArray(1 shl 16)
                    var total = 0L
                    while (true) {
                        val read = source.read(buffer)
                        if (read < 0) break
                        total += read
                        if (total > MOST_BYTES) throw TooLarge()
                        out.write(buffer, 0, read)
                    }
                }
            }
        } catch (error: IOException) {
            target.delete()
            throw error
        }
        return target
    }

    /** A file the engine serves on loopback, written where the person chose in the save sheet. */
    fun copyOut(context: Context, source: String, key: String, uri: Uri): Boolean = runCatching {
        val connection = URL(source).openConnection() as HttpURLConnection
        connection.setRequestProperty("x-formcut-local", "1")
        connection.setRequestProperty("x-formcut-window-key", key)
        try {
            if (connection.responseCode != 200) return@runCatching false
            context.contentResolver.openOutputStream(uri, "wt")?.use { out -> connection.inputStream.use { it.copyTo(out) } } != null
        } finally {
            connection.disconnect()
        }
    }.getOrDefault(false)
}
