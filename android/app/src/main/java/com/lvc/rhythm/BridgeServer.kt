package com.lvc.rhythm

import java.io.BufferedInputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.net.ServerSocket
import java.net.Socket

/**
 * 本地桥：把采集帧推给 Python，把动作命令收回来。
 *
 * 帧格式（小端）：
 *   4 字节魔数 "LVC1" | u32 宽 | u32 高 | u32 字节数 | RGBA 像素
 * 命令格式：一行一条，T x y / S x1 y1 x2 y2 ms
 *
 * 只监听 127.0.0.1，不对外网开放。
 */
class BridgeServer(private val onCommand: (String) -> Unit) {

    private var server: ServerSocket? = null
    @Volatile private var client: Socket? = null
    private var out: DataOutputStream? = null
    @Volatile private var running = false

    fun start(port: Int = 9527) {
        if (running) return
        running = true
        Thread({
            try {
                val ss = ServerSocket(port, 1, java.net.InetAddress.getByName("127.0.0.1"))
                server = ss
                while (running) {
                    val s = ss.accept()
                    client = s
                    out = DataOutputStream(s.getOutputStream())
                    Thread({ readLoop(s) }, "lvc-read").start()
                }
            } catch (_: Exception) {
                running = false
            }
        }, "lvc-accept").start()
    }

    private fun readLoop(socket: Socket) {
        try {
            val input = DataInputStream(BufferedInputStream(socket.getInputStream()))
            val reader = input.bufferedReader()
            while (running) {
                val line = reader.readLine() ?: break
                onCommand(line)
            }
        } catch (_: Exception) {
            // 客户端断开，等下一个
        } finally {
            try { socket.close() } catch (_: Exception) {}
        }
    }

    fun sendFrame(width: Int, height: Int, data: ByteArray) {
        val o = out ?: return
        try {
            synchronized(this) {
                o.writeInt(0x4C564331) // "LVC1"
                o.writeInt(width)
                o.writeInt(height)
                o.writeInt(data.size)
                o.write(data)
                o.flush()
            }
        } catch (_: Exception) {
            out = null
            try { client?.close() } catch (_: Exception) {}
        }
    }

    fun stop() {
        running = false
        try { out?.close() } catch (_: Exception) {}
        try { client?.close() } catch (_: Exception) {}
        try { server?.close() } catch (_: Exception) {}
        out = null
        client = null
        server = null
    }
}
