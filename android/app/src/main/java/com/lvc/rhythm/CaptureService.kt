package com.lvc.rhythm

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.util.DisplayMetrics
import android.view.WindowManager

/**
 * 采集端：MediaProjection → VirtualDisplay → ImageReader。
 *
 * 分辨率按 1/3 降采样（约 400×870），Python 侧再做检测足够了，
 * 而且 loopback 上的数据量从 ~13MB/帧 降到 ~1.4MB/帧。
 */
class CaptureService : Service() {

    private var projection: MediaProjection? = null
    private var reader: ImageReader? = null
    private var virtual: android.hardware.display.VirtualDisplay? = null
    private var thread: HandlerThread? = null
    private val bridge = BridgeServer { line -> AutoService.instance?.handle(line) }
    private var lastSent = 0L
    private val minIntervalMs = 66L // ~15fps，够检测用；再高只是白烧电

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        startForegroundCompat()
        thread = HandlerThread("lvc-capture").also { it.start() }
        bridge.start(PORT)
        StatusBus.post("等待客户端连接 127.0.0.1:$PORT")
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val resultCode = intent?.getIntExtra("resultCode", 0) ?: 0
        val data = intent?.getParcelableExtra<Intent>("data")
        if (data != null && resultCode != 0) startCapture(resultCode, data)
        return START_NOT_STICKY
    }

    private fun screenSize(): Pair<Int, Int> {
        val wm = getSystemService(Context.WINDOW_SERVICE) as WindowManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = wm.currentWindowMetrics.bounds
            b.width() to b.height()
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            dm.widthPixels to dm.heightPixels
        }
    }

    private fun startCapture(resultCode: Int, data: Intent) {
        val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        projection = mpm.getMediaProjection(resultCode, data)

        val (sw, sh) = screenSize()
        val cw = (sw / 3).coerceAtLeast(160)
        val ch = (sh / 3).coerceAtLeast(160)
        AutoService.scaleX = sw.toFloat() / cw
        AutoService.scaleY = sh.toFloat() / ch

        val density = resources.displayMetrics.densityDpi
        reader = ImageReader.newInstance(cw, ch, PixelFormat.RGBA_8888, 2)
        virtual = projection?.createVirtualDisplay(
            "lvc-capture", cw, ch, density,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            reader?.surface, null, Handler(thread!!.looper)
        )

        reader?.setOnImageAvailableListener({ r ->
            val image = try { r.acquireLatestImage() } catch (_: Exception) { null } ?: return@setOnImageAvailableListener
            try {
                val now = System.currentTimeMillis()
                if (now - lastSent < minIntervalMs) return@setOnImageAvailableListener
                lastSent = now
                val plane = image.planes[0]
                val rowStride = plane.rowStride
                val pixelStride = plane.pixelStride
                val buf = plane.buffer
                val rowBytes = cw * 4
                val out = ByteArray(rowBytes * ch)
                if (rowStride == rowBytes) {
                    buf.get(out, 0, out.size.coerceAtMost(buf.remaining()))
                } else {
                    for (y in 0 until ch) {
                        val srcPos = y * rowStride
                        if (srcPos + rowBytes > buf.limit()) break
                        buf.position(srcPos)
                        buf.get(out, y * rowBytes, rowBytes)
                    }
                }
                bridge.sendFrame(cw, ch, out)
            } catch (_: Exception) {
                // 单帧失败不影响后续
            } finally {
                image.close()
            }
        }, Handler(thread!!.looper))

        StatusBus.post("采集中 ${cw}×${ch}（屏幕 ${sw}×${sh}）")
    }

    private fun startForegroundCompat() {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            nm.createNotificationChannel(
                NotificationChannel(CHANNEL, getString(R.string.notif_channel), NotificationManager.IMPORTANCE_LOW)
            )
        }
        val n: Notification = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL).setContentTitle("LVC 节奏桥").setContentText("正在采集屏幕").build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this).setContentTitle("LVC 节奏桥").setContentText("正在采集屏幕").build()
        }
        startForeground(NOTIF_ID, n)
    }

    override fun onDestroy() {
        bridge.stop()
        virtual?.release()
        reader?.close()
        projection?.stop()
        thread?.quitSafely()
        super.onDestroy()
    }

    companion object {
        const val PORT = 9527
        private const val CHANNEL = "lvc_capture"
        private const val NOTIF_ID = 42
    }
}
