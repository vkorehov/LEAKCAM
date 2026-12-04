package com.leakcam.setup

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.util.Log
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * The app's own updates (user 2026-12-04, as the feeder's: shared from our server, not Google Play; server/app.go,
 * android/publish.sh).
 * When the app comes to the front, at most every CHECK_MS, it asks GET <server>/v1/app; a version_code above this
 * build's offers the new version once (Download opens <server>/app/leakcam.apk in the browser, which downloads it and
 * hands it to the installer; Later: not offered again for that version). No answer, nothing published or nothing
 * newer: silent.
 */
object Update {
    private const val TAG = "LeakcamUpdate"
    private const val CHECK_MS = 6 * 3600_000L
    private const val PREFS = "update"
    private var asking = false

    fun check(a: Activity) {
        val p = a.getSharedPreferences(PREFS, Activity.MODE_PRIVATE)
        val now = System.currentTimeMillis()
        if (asking || now - p.getLong("checked", 0) < CHECK_MS)
            return
        p.edit().putLong("checked", now).apply()
        Thread {
            val got = try {
                val c = Api.open("/v1/app")
                c.connectTimeout = 5000
                c.readTimeout = 5000
                try {
                    if (c.responseCode == 200) JSONObject(c.inputStream.bufferedReader().use { it.readText() }) else null
                } finally {
                    c.disconnect()
                }
            } catch (e: Exception) {
                Log.i(TAG, "no answer: ${e.javaClass.simpleName}")
                null
            } ?: return@Thread
            val code = got.optInt("version_code")
            val name = got.optString("version_name")
            Log.i(TAG, "server has $code ($name), this is ${BuildConfig.VERSION_CODE}")
            if (code <= BuildConfig.VERSION_CODE || p.getInt("skipped", 0) == code)
                return@Thread
            val url = BuildConfig.SERVER + got.optString("url", "/app/leakcam.apk")
            a.runOnUiThread {
                if (a.isFinishing || asking)
                    return@runOnUiThread
                asking = true
                AlertDialog.Builder(a)
                    .setTitle(a.getString(R.string.update_title, name))
                    .setMessage(R.string.update_text)
                    .setPositiveButton(R.string.update_download) { _, _ ->
                        a.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    }
                    .setNegativeButton(R.string.update_later) { _, _ -> p.edit().putInt("skipped", code).apply() }
                    .setOnDismissListener { asking = false }
                    .show()
            }
        }.start()
    }
}
