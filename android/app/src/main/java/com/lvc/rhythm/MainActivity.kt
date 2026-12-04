package com.lvc.rhythm

import android.app.Activity
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/**
 * 只是一个开关面板：
 *  1) 跳转无障碍设置（注入要用）
 *  2) 申请投屏授权并启动采集服务
 *
 * 真正的逻辑在 Python 侧，App 通过 127.0.0.1:9527 把帧送出去、把动作收回来。
 */
class MainActivity : Activity() {

    private val REQ_CAPTURE = 1001

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(56, 160, 56, 56)
        }

        val title = TextView(this).apply {
            text = "LVC 节奏桥"
            textSize = 22f
        }
        val tips = TextView(this).apply {
            text = """
                1. 打开无障碍：「LVC 节奏桥」→ 开启
                2. 点「授权投屏并开始」，允许录屏
                3. 容器/电脑端连 127.0.0.1:9527

                注：帧只在本地 loopback 传输，不上传。
            """.trimIndent()
            textSize = 14f
            setPadding(0, 24, 0, 24)
        }
        val status = TextView(this).apply {
            text = "状态：空闲"
            textSize = 14f
            setPadding(0, 24, 0, 0)
        }

        root.addView(title)
        root.addView(tips)
        root.addView(Button(this).apply {
            text = "打开无障碍设置"
            setOnClickListener { startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)) }
        })
        root.addView(Button(this).apply {
            text = "授权投屏并开始"
            setOnClickListener { requestCapture() }
        })
        root.addView(Button(this).apply {
            text = "停止"
            setOnClickListener {
                stopService(Intent(this@MainActivity, CaptureService::class.java))
                status.text = "状态：已停止"
            }
        })
        root.addView(status)
        setContentView(root)
        StatusBus.listener = { s -> runOnUiThread { status.text = "状态：$s" } }
    }

    override fun onDestroy() {
        StatusBus.listener = null
        super.onDestroy()
    }

    private fun requestCapture() {
        val mpm = getSystemService(MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        startActivityForResult(mpm.createScreenCaptureIntent(), REQ_CAPTURE)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == REQ_CAPTURE && resultCode == RESULT_OK && data != null) {
            val intent = Intent(this, CaptureService::class.java)
                .putExtra("resultCode", resultCode)
                .putExtra("data", data)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(intent)
            } else {
                startService(intent)
            }
        }
    }
}

/** 服务 → 界面 的状态回传，避免用广播（Android 14 对隐式广播更严格）。 */
object StatusBus {
    @Volatile
    var listener: ((String) -> Unit)? = null

    fun post(text: String) {
        listener?.invoke(text)
    }
}
