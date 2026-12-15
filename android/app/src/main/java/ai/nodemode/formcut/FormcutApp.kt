package ai.nodemode.formcut

import android.app.Application

class FormcutApp : Application() {
    val engine: Engine by lazy { Engine(this) }
}
