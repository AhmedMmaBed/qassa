package com.qassa.qassa_pos

import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

/**
 * The scan engine built into a handheld or a till: its maker's service sends each code as a broadcast, and the app says which one
 * to listen to (the same as in the KUW1 app). What arrives is only a text from outside, treated as something a person typed.
 */
class ScanEngine(private val activity: Activity, messenger: BinaryMessenger) : EventChannel.StreamHandler {
    private var action: String? = null
    private var extra: String? = null
    private var sink: EventChannel.EventSink? = null
    private var receiver: BroadcastReceiver? = null

    init {
        MethodChannel(messenger, "qassa/scan/setup").setMethodCallHandler { call, result ->
            if (call.method == "listen") {
                action = call.argument<String>("action")
                extra = call.argument<String>("extra")
                if (sink != null) listen()
                result.success(null)
            } else {
                result.notImplemented()
            }
        }
        EventChannel(messenger, "qassa/scan").setStreamHandler(this)
    }

    override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
        sink = events
        listen()
    }

    override fun onCancel(arguments: Any?) {
        sink = null
        stop()
    }

    private fun listen() {
        stop()
        val wanted = action ?: return
        val field = extra ?: return
        val r = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                val code = try {
                    val all = intent?.extras
                    // some makers send the characters as bytes
                    all?.getString(field) ?: all?.getByteArray(field)?.toString(Charsets.UTF_8)
                } catch (_: Exception) {
                    null
                }
                if (code != null && code.length <= 256) sink?.success(code)
            }
        }
        val filter = IntentFilter(wanted)
        filter.addCategory(Intent.CATEGORY_DEFAULT) // DataWedge adds it when set to
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            activity.registerReceiver(r, filter, Context.RECEIVER_EXPORTED) // the scan service is another app
        } else {
            @Suppress("UnspecifiedRegisterReceiverFlag")
            activity.registerReceiver(r, filter)
        }
        receiver = r
    }

    fun stop() {
        receiver?.let { activity.unregisterReceiver(it) }
        receiver = null
    }
}
