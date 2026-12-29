package ai.nodemode.formcut

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.DocumentsContract
import android.view.InputDevice
import android.view.View
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.FrameLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {
    private companion object {
        const val STAGED = "staged"
    }

    private lateinit var root: FrameLayout
    private var web: WebView? = null
    private var address: Engine.Address? = null
    private var shown = false
    private var loaded = false
    private val incoming = mutableListOf<String>()
    private val io = Executors.newSingleThreadExecutor()
    private var choosing: ValueCallback<Array<Uri>>? = null
    private var saving: Pair<String, String>? = null
    private var staged: String? = null
    private var failed = false
    private var opening: String? = null

    private val chooser = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val callback = choosing ?: return@registerForActivityResult
        choosing = null
        callback.onReceiveValue(picked(result.resultCode, result.data))
    }

    private val opener = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val id = opening ?: return@registerForActivityResult
        opening = null
        val uris = picked(result.resultCode, result.data)?.toList().orEmpty()
        io.execute {
            val paths = uris.mapNotNull { uri -> runCatching { Files.bringIn(this, uri).path }.getOrNull() }
            runOnUiThread { answer(id, JSONArray(paths).toString()) }
        }
    }

    private val saver = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val asked = saving
        val kept = staged
        saving = null
        staged = null
        val uri = result.data?.data
        if (result.resultCode != RESULT_OK || uri == null) {
            asked?.let { answer(it.first, "false") }
            return@registerForActivityResult
        }
        if (asked != null) {
            val key = address?.key
            if (key == null) answer(asked.first, "false") else write(asked.second, key, uri) { answer(asked.first, it.toString()) }
        } else if (kept != null) {
            finishSave(kept, uri)
        }
    }

    private fun write(source: String, key: String, uri: Uri, then: (Boolean) -> Unit) {
        io.execute {
            val ok = Files.copyOut(this, source, key, uri)
            if (!ok) runCatching { DocumentsContract.deleteDocument(contentResolver, uri) }
            runOnUiThread {
                if (!ok) Toast.makeText(this, R.string.save_failed, Toast.LENGTH_LONG).show()
                then(ok)
            }
        }
    }

    // Android ended the app while its save sheet was open: the engine is new, the file it was asked for is not
    private fun finishSave(path: String, uri: Uri) {
        (application as FormcutApp).engine.whenReady { result ->
            result.onSuccess {
                write(it.origin + path, it.key, uri) { ok ->
                    val name = Files.displayName(this, uri).orEmpty()
                    if (ok) Toast.makeText(this, getString(R.string.saved, name), Toast.LENGTH_LONG).show()
                }
            }.onFailure {
                runCatching { DocumentsContract.deleteDocument(contentResolver, uri) }
                Toast.makeText(this, R.string.save_failed, Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun start() {
        (application as FormcutApp).engine.whenReady { result ->
            result.onSuccess {
                root.removeAllViews()
                open(it)
            }.onFailure {
                failed = true
                say(if (it is SecretKeyError) it.message.orEmpty() else getString(R.string.engine_failed, it.message ?: it.javaClass.simpleName))
            }
        }
    }

    override fun onStart() {
        super.onStart()
        if (failed) {
            failed = false
            start()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        val asked = saving?.second?.let { Uri.parse(it) }
        val path = asked?.let { it.encodedPath.orEmpty() + (it.encodedQuery?.let { query -> "?$query" } ?: "") }
        outState.putString(STAGED, path ?: staged)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        root = FrameLayout(this).apply { setBackgroundColor(Color.rgb(10, 10, 10)) }
        setContentView(root)
        ViewCompat.setOnApplyWindowInsetsListener(root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            WindowInsetsCompat.CONSUMED
        }
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                val view = web
                if (view != null && view.canGoBack()) view.goBack() else moveTaskToBack(true)
            }
        })
        staged = savedInstanceState?.getString(STAGED)
        if (savedInstanceState == null && (intent?.flags ?: 0) and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY == 0) take(intent)
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            say(getString(R.string.webview_old))
            return
        }
        start()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        take(intent)
    }

    override fun onDestroy() {
        web?.let {
            root.removeView(it)
            it.destroy()
        }
        web = null
        if (isFinishing) (application as FormcutApp).engine.stop()
        super.onDestroy()
    }

    private fun picked(code: Int, data: Intent?): Array<Uri>? {
        val clips = data?.clipData
        return when {
            code != RESULT_OK -> null
            clips != null -> Array(clips.itemCount) { clips.getItemAt(it).uri }
            data?.data != null -> arrayOf(data.data!!)
            else -> null
        }
    }

    private fun say(text: String) {
        root.removeAllViews()
        root.addView(TextView(this).apply {
            setTextColor(Color.rgb(237, 237, 237))
            textSize = 16f
            setPadding(48, 48, 48, 48)
            this.text = text
        })
    }

    private fun shared(intent: Intent): List<Uri> = when (intent.action) {
        Intent.ACTION_VIEW -> listOfNotNull(intent.data)
        Intent.ACTION_SEND -> listOfNotNull(
            if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
            else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_STREAM)
        )
        Intent.ACTION_SEND_MULTIPLE -> (
            if (Build.VERSION.SDK_INT >= 33) intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM, Uri::class.java)
            else @Suppress("DEPRECATION") intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
        ).orEmpty()
        else -> emptyList()
    }.filter { it.scheme == "content" }

    private fun take(intent: Intent?) {
        if (intent == null) return
        val uris = shared(intent)
        if (uris.isEmpty()) return
        intent.action = Intent.ACTION_MAIN
        io.execute {
            val outcome = uris.map { uri -> runCatching { Files.bringIn(this, uri) } }
            runOnUiThread {
                val files = outcome.mapNotNull { it.getOrNull()?.path }
                outcome.firstNotNullOfOrNull { it.exceptionOrNull() }?.let { error ->
                    Toast.makeText(this, if (error is Files.TooLarge) R.string.too_large else R.string.open_failed, Toast.LENGTH_LONG).show()
                }
                if (files.isEmpty()) return@runOnUiThread
                if (loaded) hand(files) else incoming.addAll(files)
            }
        }
    }

    private fun hand(paths: List<String>) {
        val list = JSONArray(paths).toString()
        web?.evaluateJavascript("(function f(n){if(window.__formcutAndroidOpen)window.__formcutAndroidOpen($list);else if(n<120)setTimeout(function(){f(n+1)},250)})(0)", null)
    }

    private fun form(): String {
        val config = resources.configuration
        val pointer = InputDevice.getDeviceIds().any { id -> InputDevice.getDevice(id)?.supportsSource(InputDevice.SOURCE_MOUSE) == true }
        return when {
            config.screenWidthDp >= 1024 && (pointer || config.keyboard == Configuration.KEYBOARD_QWERTY) -> "desktop"
            config.smallestScreenWidthDp >= 600 -> "tablet"
            else -> "phone"
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private fun open(engine: Engine.Address) {
        address = engine
        val view = WebView(this)
        web = view
        view.setBackgroundColor(Color.rgb(10, 10, 10))
        view.visibility = View.INVISIBLE
        view.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = true
            setSupportMultipleWindows(false)
            setSupportZoom(false)
            builtInZoomControls = false
            displayZoomControls = false
            textZoom = 100
            mediaPlaybackRequiresUserGesture = false
            userAgentString = "$userAgentString FormCut-Android/${BuildConfig.VERSION_NAME}"
        }
        val platform = JSONObject().put("os", "android").put("form", form()).toString()
        WebViewCompat.addDocumentStartJavaScript(view, "window.__FORMCUT_WINDOW_KEY = ${JSONObject.quote(engine.key)}; window.__FORM_PLATFORM__ = $platform;", setOf(engine.origin))
        view.addJavascriptInterface(Bridge(), "FormcutShell")
        view.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (ours(request.url)) return false
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, request.url).addCategory(Intent.CATEGORY_BROWSABLE)) }
                return true
            }

            override fun onPageFinished(view: WebView, url: String?) {
                if (!ours(Uri.parse(url ?: ""))) return
                loaded = true
                if (incoming.isNotEmpty()) {
                    hand(incoming.toList())
                    incoming.clear()
                }
                if (!shown) {
                    shown = true
                    view.visibility = View.VISIBLE
                }
            }

            override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                root.removeView(view)
                view.destroy()
                web = null
                loaded = false
                shown = false
                recreate()
                return true
            }
        }
        view.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
                choosing?.onReceiveValue(null)
                choosing = callback
                val types = params.acceptTypes.flatMap { it.split(',') }.map { it.trim() }.filter { it.contains('/') }
                val pick = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).apply {
                    type = types.singleOrNull() ?: "*/*"
                    if (types.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
                    putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.mode == FileChooserParams.MODE_OPEN_MULTIPLE)
                }
                return try {
                    chooser.launch(pick)
                    true
                } catch (_: ActivityNotFoundException) {
                    choosing = null
                    false
                }
            }
        }
        root.addView(view, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        CookieManager.getInstance().setCookie(engine.origin, "formcut-window=${engine.key}; HttpOnly; SameSite=Strict; Path=/") {
            if (web === view) view.loadUrl(Uri.parse(engine.origin).buildUpon().path("/").build().toString())
        }
    }

    private fun ours(uri: Uri): Boolean {
        val here = address?.origin?.let { Uri.parse(it) } ?: return false
        return uri.scheme == "http" && uri.host == here.host && uri.port == here.port
    }

    private fun answer(id: String, json: String) {
        web?.evaluateJavascript("window.__formcutShellAnswer && window.__formcutShellAnswer(${JSONObject.quote(id)}, $json)", null)
    }

    private fun onPage(id: String, fallback: String, action: () -> Unit) {
        runOnUiThread {
            val view = web
            if (view == null || !ours(Uri.parse(view.url ?: ""))) answer(id, fallback) else action()
        }
    }

    inner class Bridge {
        @JavascriptInterface
        fun saveFile(id: String, url: String, name: String, mime: String) = onPage(id, "false") {
            if (!ours(Uri.parse(url))) {
                answer(id, "false")
                return@onPage
            }
            saving?.let { answer(it.first, "false") }
            saving = id to url
            val ask = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(mime.ifBlank { "application/octet-stream" })
                .putExtra(Intent.EXTRA_TITLE, File(name).name)
            try {
                saver.launch(ask)
            } catch (_: ActivityNotFoundException) {
                saving = null
                answer(id, "false")
            }
        }

        @JavascriptInterface
        fun openFiles(id: String, accept: String, multiple: Boolean) = onPage(id, "[]") {
            opening?.let { answer(it, "[]") }
            opening = id
            val types = accept.split(',').map { it.trim() }.filter { it.contains('/') }
            val pick = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).apply {
                type = types.singleOrNull() ?: "*/*"
                if (types.size > 1) putExtra(Intent.EXTRA_MIME_TYPES, types.toTypedArray())
                putExtra(Intent.EXTRA_ALLOW_MULTIPLE, multiple)
            }
            try {
                opener.launch(pick)
            } catch (_: ActivityNotFoundException) {
                opening = null
                answer(id, "[]")
            }
        }

        @JavascriptInterface
        fun termuxProbe(id: String) = onPage(id, "null") {
            Termux.probe(this@MainActivity) { state ->
                val missing = when {
                    !state.installed -> "termux"
                    !state.permitted -> "permission"
                    !state.answered -> "external"
                    else -> ""
                }
                val told = JSONObject().put("ready", state.ready()).put("missing", missing)
                    .put("found", JSONArray(state.found.map { it.program }))
                answer(id, told.toString())
            }
        }

        @JavascriptInterface
        fun termuxStart(program: String): Boolean {
            val agent = Termux.AGENTS.firstOrNull { it.program == program } ?: return false
            return Termux.start(this@MainActivity, agent.id)
        }
    }
}
