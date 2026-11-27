package com.kwg.resourcealart.data.local

import android.content.Context
import android.content.SharedPreferences
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * 用 Android Keystore 的 AES-GCM 密钥加密保存配置码。
 * 密钥材料不导出、不进 SharedPreferences；密文落盘，root 后也拿不到明文凭证。
 * 配置码是客户自助改推送的唯一凭证，必须加密存储。
 */
class SecureStore(private val context: Context) {
    companion object {
        private const val KEY_ALIAS = "resource_alert_portal_code"
        private const val PREFS = "resource_alert_secure"
        private const val FIELD_CODE = "encrypted_config_code"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
    }

    private val prefs: SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun key(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        (ks.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
            .apply { init(spec) }
            .generateKey()
    }

    private fun encrypt(plain: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.ENCRYPT_MODE, key())
        }
        val iv = cipher.iv
        val data = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
        val combined = ByteArray(iv.size + data.size)
        System.arraycopy(iv, 0, combined, 0, iv.size)
        System.arraycopy(data, 0, combined, iv.size, data.size)
        return Base64.encodeToString(combined, Base64.NO_WRAP)
    }

    private fun decrypt(encoded: String): String {
        val combined = Base64.decode(encoded, Base64.NO_WRAP)
        val iv = combined.copyOfRange(0, 12)
        val data = combined.copyOfRange(12, combined.size)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
        }
        return String(cipher.doFinal(data), Charsets.UTF_8)
    }

    fun saveCode(code: String) {
        prefs.edit().putString(FIELD_CODE, encrypt(code.trim())).apply()
    }

    fun getCode(): String? = prefs.getString(FIELD_CODE, null)?.let {
        try { decrypt(it) } catch (e: Exception) { null }
    }

    fun clearCode() {
        prefs.edit().remove(FIELD_CODE).apply()
    }

    fun hasCode(): Boolean = !getCode().isNullOrBlank()
}
