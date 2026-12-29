package com.qassa.qassa_retail

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.EventChannel
import io.flutter.plugin.common.MethodChannel

/**
 * The handheld's own scan engine: its maker's service sends each code as a broadcast, and the app is told which one to listen to.
 * What arrives is only a text from outside; the app treats it as something a person typed (see cleanCode in lib/core/scan.dart).
 */
class MainActivity : FlutterActivity() {
    private var action: String? = null
    private var extra: String? = null
    private var sink: EventChannel.EventSink? = null
    private var receiver: BroadcastReceiver? = null

    override fun configureFlutterEngine(engine: FlutterEngine) {
        super.configureFlutterEngine(engine)
        val messenger = engine.dartExecutor.binaryMessenger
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
        // "Zebra TC21": so that someone knows their own device in the list of devices. Not an identifier.
        MethodChannel(messenger, "qassa/device").setMethodCallHandler { call, result ->
            if (call.method == "name") result.success("${Build.MANUFACTURER} ${Build.MODEL}".trim().take(80)) else result.notImplemented()
        }
        EventChannel(messenger, "qassa/scan").setStreamHandler(object : EventChannel.StreamHandler {
            override fun onListen(arguments: Any?, events: EventChannel.EventSink?) {
                sink = events
                listen()
            }

            override fun onCancel(arguments: Any?) {
                sink = null
                stop()
            }
        })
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
            registerReceiver(r, filter, Context.RECEIVER_EXPORTED) // the scan service is another app
        } else {
            @Suppress("UnspecifiedRegisterReceiverFlag")
            registerReceiver(r, filter)
        }
        receiver = r
    }

    private fun stop() {
        receiver?.let { unregisterReceiver(it) }
        receiver = null
    }

    override fun onDestroy() {
        stop()
        super.onDestroy()
    }
}
