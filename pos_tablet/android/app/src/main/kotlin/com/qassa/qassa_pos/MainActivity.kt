package com.qassa.qassa_pos

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbEndpoint
import android.hardware.usb.UsbInterface
import android.hardware.usb.UsbManager
import android.os.Build
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/** USB receipt printers: list them, ask the user's permission once, and send ESC/POS bytes over the bulk OUT endpoint. */
class MainActivity : FlutterActivity() {
    private val action = "com.qassa.qassa_pos.USB_PERMISSION"

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "qassa/usb").setMethodCallHandler { call, result ->
            val usb = getSystemService(Context.USB_SERVICE) as UsbManager
            when (call.method) {
                "list" -> result.success(usb.deviceList.values.filter { outEndpoint(it) != null }.map {
                    mapOf("name" to (it.productName ?: it.deviceName), "vendorId" to it.vendorId, "productId" to it.productId)
                })
                "print" -> {
                    val vid = call.argument<Int>("vendorId")!!
                    val pid = call.argument<Int>("productId")!!
                    val bytes = call.argument<ByteArray>("bytes")!!
                    val dev = usb.deviceList.values.firstOrNull { it.vendorId == vid && it.productId == pid }
                    if (dev == null) { result.error("usb_not_found", "USB printer not connected", null); return@setMethodCallHandler }
                    if (usb.hasPermission(dev)) send(usb, dev, bytes, result)
                    else askPermission(usb, dev) { ok -> if (ok) send(usb, dev, bytes, result) else result.error("usb_denied", "USB permission denied", null) }
                }
                else -> result.notImplemented()
            }
        }
    }

    private fun outEndpoint(d: UsbDevice): Pair<UsbInterface, UsbEndpoint>? {
        for (i in 0 until d.interfaceCount) {
            val itf = d.getInterface(i)
            for (e in 0 until itf.endpointCount) {
                val ep = itf.getEndpoint(e)
                if (ep.type == UsbConstants.USB_ENDPOINT_XFER_BULK && ep.direction == UsbConstants.USB_DIR_OUT &&
                    (itf.interfaceClass == UsbConstants.USB_CLASS_PRINTER || itf.interfaceClass == UsbConstants.USB_CLASS_VENDOR_SPEC)) return itf to ep
            }
        }
        return null
    }

    private fun send(usb: UsbManager, dev: UsbDevice, bytes: ByteArray, result: MethodChannel.Result) {
        val (itf, ep) = outEndpoint(dev) ?: run { result.error("usb_no_endpoint", "Not a printer", null); return }
        val conn = usb.openDevice(dev) ?: run { result.error("usb_open_failed", "Cannot open the printer", null); return }
        Thread {
            try {
                conn.claimInterface(itf, true)
                var off = 0
                while (off < bytes.size) {
                    val n = minOf(16384, bytes.size - off)
                    val sent = conn.bulkTransfer(ep, bytes, off, n, 5000)
                    if (sent <= 0) throw RuntimeException("usb_write_failed")
                    off += sent
                }
                runOnUiThread { result.success(true) }
            } catch (e: Exception) {
                runOnUiThread { result.error("usb_write_failed", e.message, null) }
            } finally {
                conn.releaseInterface(itf); conn.close()
            }
        }.start()
    }

    private fun askPermission(usb: UsbManager, dev: UsbDevice, done: (Boolean) -> Unit) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                if (i.action != action) return
                unregisterReceiver(this)
                done(i.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false))
            }
        }
        val filter = IntentFilter(action)
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED) else registerReceiver(receiver, filter)
        val flags = if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        usb.requestPermission(dev, PendingIntent.getBroadcast(this, 0, Intent(action).setPackage(packageName), flags))
    }
}
