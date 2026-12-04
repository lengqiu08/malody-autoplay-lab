package com.lvc.rhythm

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.graphics.Path
import android.view.accessibility.AccessibilityEvent

/**
 * 注入端：用无障碍手势派发点击/滑动。
 *
 * 坐标从「采集帧坐标系」换到「屏幕坐标系」——采集是降采样的，
 * 换算比例由 CaptureService 设置。
 */
class AutoService : AccessibilityService() {

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
    }

    override fun onDestroy() {
        if (instance === this) instance = null
        super.onDestroy()
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}
    override fun onInterrupt() {}

    private fun dispatch(path: Path, startTime: Long, duration: Long) {
        val gesture = GestureDescription.Builder()
            .addStroke(GestureDescription.StrokeDescription(path, startTime, duration))
            .build()
        dispatchGesture(gesture, null, null)
    }

    fun tap(x: Float, y: Float) {
        val p = Path().apply { moveTo(x, y) }
        dispatch(p, 0, 24)
    }

    fun swipe(x1: Float, y1: Float, x2: Float, y2: Float, duration: Long) {
        val p = Path().apply {
            moveTo(x1, y1)
            lineTo(x2, y2)
        }
        dispatch(p, 0, duration.coerceIn(16L, 600L))
    }

    /** 解析 Python 侧发来的命令：T x y / S x1 y1 x2 y2 ms */
    fun handle(line: String) {
        val parts = line.trim().split(' ')
        if (parts.isEmpty()) return
        val sx = scaleX
        val sy = scaleY
        try {
            when (parts[0].uppercase()) {
                "T" -> if (parts.size >= 3) {
                    tap(parts[1].toFloat() * sx, parts[2].toFloat() * sy)
                }
                "S" -> if (parts.size >= 6) {
                    swipe(
                        parts[1].toFloat() * sx, parts[2].toFloat() * sy,
                        parts[3].toFloat() * sx, parts[4].toFloat() * sy,
                        parts[5].toLong()
                    )
                }
            }
        } catch (_: NumberFormatException) {
            // 忽略坏命令，不要让一条脏数据把服务打挂
        }
    }

    companion object {
        @Volatile
        var instance: AutoService? = null

        /** 采集帧 → 屏幕 的缩放比。1.0 表示不缩放。 */
        @Volatile
        var scaleX: Float = 1f

        @Volatile
        var scaleY: Float = 1f
    }
}
