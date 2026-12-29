package com.qassa.qassa_pos

import android.app.PendingIntent
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbManager
import android.os.Build
import com.dantsu.escposprinter.connection.DeviceConnection
import com.dantsu.escposprinter.connection.bluetooth.BluetoothConnection
import com.dantsu.escposprinter.connection.bluetooth.BluetoothConnections
import com.dantsu.escposprinter.connection.tcp.TcpConnection
import com.dantsu.escposprinter.connection.usb.UsbConnection
import com.dantsu.escposprinter.connection.usb.UsbPrintersConnections
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Receipt printers on Android through DantSu ESCPOS-ThermalPrinter-Android (its Bluetooth, TCP and USB connections).
 * The app draws the receipt and sends ready ESC/POS bytes; the library opens the connection, writes them, and waits
 * long enough for the printer to take them before closing.
 */
class MainActivity : FlutterActivity() {
    private val usbAction = "com.qassa.qassa_pos.USB_PERMISSION"
    private var scans: ScanEngine? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        scans = ScanEngine(this, flutterEngine.dartExecutor.binaryMessenger)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "qassa/escpos").setMethodCallHandler { call, result ->
            try {
                when (call.method) {
                    "list" -> result.success(when (call.argument<String>("link")) {
                        "bluetooth" -> bluetoothPrinters()
                        "usb" -> usbPrinters()
                        else -> emptyList<Map<String, Any>>()
                    })
                    "print" -> {
                        val link = call.argument<String>("link")!!
                        val address = call.argument<String>("address")!!
                        val bytes = call.argument<ByteArray>("bytes")!!
                        when (link) {
                            "network" -> {
                                val parts = address.split(":")
                                send(TcpConnection(parts[0], parts.getOrNull(1)?.toIntOrNull() ?: 9100, 5000), bytes, result)
                            }
                            "bluetooth" -> {
                                val c = bluetoothConnection(address)
                                if (c == null) result.error("bluetooth_not_paired", "Printer not paired", null) else send(c, bytes, result)
                            }
                            "usb" -> {
                                val usb = getSystemService(Context.USB_SERVICE) as UsbManager
                                val ids = address.split(":").map { it.toInt() }
                                val dev = usb.deviceList.values.firstOrNull { it.vendorId == ids[0] && it.productId == ids[1] }
                                when {
                                    dev == null -> result.error("usb_not_found", "USB printer not connected", null)
                                    usb.hasPermission(dev) -> send(UsbConnection(usb, dev), bytes, result)
                                    else -> askUsbPermission(usb, dev) { ok ->
                                        if (ok) send(UsbConnection(usb, dev), bytes, result) else result.error("usb_denied", "USB permission denied", null)
                                    }
                                }
                            }
                            else -> result.error("link_unknown", link, null)
                        }
                    }
                    else -> result.notImplemented()
                }
            } catch (e: SecurityException) {
                result.error("bluetooth_permission", e.message, null)
            }
        }
    }

    override fun onDestroy() {
        scans?.stop()
        super.onDestroy()
    }

    /** Paired Bluetooth devices (printers report various device classes, so all paired devices are offered). */
    private fun bluetoothPrinters(): List<Map<String, Any>> =
        (BluetoothConnections().list ?: emptyArray()).map { mapOf("name" to (it.device.name ?: it.device.address), "address" to it.device.address) }

    private fun bluetoothConnection(address: String): BluetoothConnection? {
        val adapter = (getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager).adapter ?: return null
        val dev = adapter.bondedDevices?.firstOrNull { it.address == address } ?: return null
        return BluetoothConnection(dev)
    }

    private fun usbPrinters(): List<Map<String, Any>> =
        (UsbPrintersConnections(this).list ?: emptyArray()).map {
            val d = it.device
            mapOf("name" to (d.productName ?: d.deviceName), "vendorId" to d.vendorId, "productId" to d.productId)
        }

    /** Connect, write, send (the library waits for the printer to take the bytes), disconnect — off the UI thread. */
    private fun send(conn: DeviceConnection, bytes: ByteArray, result: MethodChannel.Result) {
        Thread {
            try {
                conn.connect()
                conn.write(bytes)
                conn.send()
                runOnUiThread { result.success(true) }
            } catch (e: Exception) {
                runOnUiThread { result.error("print_failed", e.message ?: e.javaClass.simpleName, null) }
            } finally {
                try { conn.disconnect() } catch (_: Exception) {}
            }
        }.start()
    }

    private fun askUsbPermission(usb: UsbManager, dev: UsbDevice, done: (Boolean) -> Unit) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, i: Intent) {
                if (i.action != usbAction) return
                unregisterReceiver(this)
                done(i.getBooleanExtra(UsbManager.EXTRA_PERMISSION_GRANTED, false))
            }
        }
        val filter = IntentFilter(usbAction)
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED) else registerReceiver(receiver, filter)
        val flags = if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
        usb.requestPermission(dev, PendingIntent.getBroadcast(this, 0, Intent(usbAction).setPackage(packageName), flags))
    }
}
