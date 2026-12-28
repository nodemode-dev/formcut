package ai.nodemode.formcut

import android.content.Context
import android.os.Handler
import android.os.Looper
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class Engine(private val context: Context) {
    data class Address(val origin: String, val key: String)

    private val worker = Executors.newSingleThreadExecutor { task -> Thread(task, "formcut-python").apply { isDaemon = true } }
    private val watch = Executors.newSingleThreadScheduledExecutor { task -> Thread(task, "formcut-watch").apply { isDaemon = true } }
    private val main = Handler(Looper.getMainLooper())
    private val waiting = mutableListOf<(Result<Address>) -> Unit>()
    private var outcome: Result<Address>? = null
    private var starting = false

    fun whenReady(done: (Result<Address>) -> Unit) {
        outcome?.let { done(it); return }
        waiting.add(done)
        if (starting) return
        starting = true
        worker.execute {
            val result = runCatching {
                val key = FormSecretKey.load(context, "formcut-secrets")
                try {
                    if (!Python.isStarted()) Python.start(AndroidPlatform(context))
                    val said = Python.getInstance().getModule("formcut_android")
                        .callAttr("start", context.filesDir.absolutePath, "", "", context.applicationInfo.nativeLibraryDir, key).toString()
                    val parts = said.split("\n", limit = 2)
                    require(parts.size == 2 && parts[0].startsWith("http://127.0.0.1:")) { "the engine gave no address" }
                    Address(parts[0], parts[1])
                } finally {
                    key.fill(0)
                }
            }
            result.onSuccess { EngineProvider.publish(it.origin, it.key) }.onFailure { EngineProvider.clear() }
            if (result.isSuccess) watch.scheduleWithFixedDelay(::check, 5, 5, TimeUnit.SECONDS)
            main.post {
                outcome = result.takeIf { it.isSuccess }
                starting = false
                val calls = waiting.toList()
                waiting.clear()
                calls.forEach { it(result) }
            }
        }
    }

    private fun check() {
        val alive = runCatching { Python.getInstance().getModule("formcut_android").callAttr("alive").toBoolean() }.getOrDefault(false)
        if (!alive) {
            EngineProvider.clear()
            watch.shutdown()
        }
    }

    fun stop() {
        EngineProvider.clear()
        watch.shutdownNow()
        runCatching { Python.getInstance().getModule("formcut_android").callAttr("stop") }
    }
}
