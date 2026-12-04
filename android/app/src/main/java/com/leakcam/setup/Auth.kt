package com.leakcam.setup

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Log
import java.math.BigInteger
import java.net.HttpURLConnection
import java.net.Socket
import java.net.URL
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.Principal
import java.security.PrivateKey
import java.security.cert.X509Certificate
import java.security.spec.ECGenParameterSpec
import java.util.Date
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509ExtendedKeyManager
import javax.security.auth.x500.X500Principal

/**
 * This phone's own key for the LEAKCAM server (user 2026-12-04, as the feeder's: the authentication built into the
 * app, no Google; the allowed phones listed on the server, server/auth.go). Made once in the Android Keystore (EC P-256; the private key
 * never leaves the phone's key store), its self-signed certificate shown as the TLS client certificate on every https
 * request (Api.open). The phone's code - the first 8 bytes of SHA-256 over the public key, 7F3A-91C2-0B4D-E615 - is
 * what the owner adds to the server's list; the app shows it when the server refuses the phone. A reinstall makes a
 * new key (a new code). The bench's plain HTTP server on the LAN asks for none.
 */
object PhoneKey {
    private const val ALIAS = "leakcam-phone"
    private const val STORE = "AndroidKeyStore"
    private const val TAG = "LeakcamKey"

    private val store: KeyStore by lazy { KeyStore.getInstance(STORE).apply { load(null) } }

    /** the key (private key + its certificate as one entry), made on first use; an entry without its private key
     *  (seen 2026-12-04 in the feeder app on the bench phone's first release install: getKey answered null, every handshake failed with
     *  "internal error") is deleted and made again */
    @Synchronized
    private fun entry(): KeyStore.PrivateKeyEntry {
        val e = try {
            store.getEntry(ALIAS, null)
        } catch (x: Exception) {
            Log.w(TAG, "key entry unreadable: $x")
            null
        }
        if (e is KeyStore.PrivateKeyEntry)
            return e
        if (store.containsAlias(ALIAS)) {
            Log.w(TAG, "key entry ${e?.javaClass?.simpleName} has no private key: made again")
            store.deleteEntry(ALIAS)
        }
        val g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE)
        g.initialize(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_NONE, KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA384,
                KeyProperties.DIGEST_SHA512)
            .setCertificateSubject(X500Principal("CN=LEAKCAM phone"))
            .setCertificateSerialNumber(BigInteger.ONE)
            .setCertificateNotBefore(Date(0))
            .setCertificateNotAfter(Date(4102444800000))           // 2100: the server checks no dates on it
            .build())
        g.generateKeyPair()
        Log.i(TAG, "phone key made")
        return store.getEntry(ALIAS, null) as KeyStore.PrivateKeyEntry
    }

    private fun cert(): X509Certificate = entry().certificate as X509Certificate
    private fun key(): PrivateKey = entry().privateKey

    /** the phone's code as the server's list and log have it, grouped: 7F3A-91C2-0B4D-E615 */
    val code: String by lazy {
        val sum = MessageDigest.getInstance("SHA-256").digest(cert().publicKey.encoded)   // SubjectPublicKeyInfo
        sum.take(8).joinToString("") { "%02X".format(it) }.chunked(4).joinToString("-")
    }

    /** TLS with this phone's key as the client certificate; the server's certificate checked as usual */
    val socketFactory: SSLSocketFactory by lazy {
        val km = object : X509ExtendedKeyManager() {
            override fun chooseClientAlias(t: Array<out String>?, i: Array<out Principal>?, s: Socket?) = ALIAS
            override fun getCertificateChain(alias: String?) = arrayOf(cert())
            override fun getPrivateKey(alias: String?) = key()
            override fun getClientAliases(t: String?, i: Array<out Principal>?) = arrayOf(ALIAS)
            override fun getServerAliases(t: String?, i: Array<out Principal>?) = null
            override fun chooseServerAlias(t: String?, i: Array<out Principal>?, s: Socket?) = null
        }
        SSLContext.getInstance("TLS").apply { init(arrayOf(km), null, null) }.socketFactory
    }
}

/** every request to the LEAKCAM server: BuildConfig.SERVER + path, https with this phone's key */
object Api {
    fun open(path: String): HttpURLConnection {
        val c = URL(BuildConfig.SERVER + path).openConnection() as HttpURLConnection
        if (c is HttpsURLConnection)
            c.sslSocketFactory = PhoneKey.socketFactory
        return c
    }
}
