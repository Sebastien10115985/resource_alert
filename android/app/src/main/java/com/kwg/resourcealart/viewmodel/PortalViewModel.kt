package com.kwg.resourcealart.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.kwg.resourcealart.data.local.SecureStore
import com.kwg.resourcealart.data.model.PortalProfile
import com.kwg.resourcealart.data.model.PortalSaveRequest
import com.kwg.resourcealart.data.network.ApiClient
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class PortalUiState(
    val loading: Boolean = false,
    val bound: Boolean = false,          // 是否已保存配置码并验证通过
    val profile: PortalProfile? = null,
    val message: String? = null,
    val busy: Boolean = false,
)

/** 客户自助推送配置状态管理。配置码加密存 Keystore，网络只走 X-Config-Code 头。 */
class PortalViewModel(app: Application) : AndroidViewModel(app) {
    private val store = SecureStore(app.applicationContext)
    private val _ui = MutableStateFlow(PortalUiState())
    val ui: StateFlow<PortalUiState> = _ui.asStateFlow()

    init {
        if (store.hasCode()) load()
    }

    private fun code(): String = store.getCode().orEmpty()

    fun load() {
        val c = code()
        if (c.isBlank()) {
            _ui.value = PortalUiState(bound = false)
            return
        }
        viewModelScope.launch {
            _ui.value = _ui.value.copy(loading = true, message = null)
            try {
                val r = ApiClient.api.portalMe(c)
                _ui.value = PortalUiState(bound = r.ok, profile = r.profile, message = null)
            } catch (e: Exception) {
                _ui.value = PortalUiState(bound = false, message = "读取配置失败：${e.message ?: "未知错误"}")
            }
        }
    }

    /** 输入配置码后验证（首次绑定入口） */
    fun verifyCode(input: String) {
        val c = input.trim()
        if (c.isBlank()) {
            _ui.value = _ui.value.copy(message = "请输入配置码")
            return
        }
        viewModelScope.launch {
            _ui.value = _ui.value.copy(busy = true, message = null)
            try {
                val r = ApiClient.api.portalMe(c)
                if (r.ok) {
                    store.saveCode(c)
                    _ui.value = PortalUiState(bound = true, profile = r.profile, message = "配置码有效")
                } else {
                    _ui.value = _ui.value.copy(busy = false, message = "配置码无效")
                }
            } catch (e: Exception) {
                _ui.value = _ui.value.copy(busy = false, message = "验证失败：${e.message ?: "网络错误"}")
            }
        }
    }

    /** 保存配置：留空字段表示保留服务端原值 */
    fun save(channel: String, webhook: String, secret: String,
             categories: String, keyword: String, enabled: Boolean) {
        val c = code()
        if (c.isBlank()) return
        viewModelScope.launch {
            _ui.value = _ui.value.copy(busy = true, message = null)
            try {
                val r = ApiClient.api.portalSave(
                    c,
                    PortalSaveRequest(channel, webhook.trim(), secret.trim(), categories, keyword.trim(), enabled),
                )
                _ui.value = PortalUiState(bound = true, profile = r.profile,
                    message = if (r.ok) "已保存，下次采集后生效" else "保存失败：${r.detail}")
            } catch (e: Exception) {
                _ui.value = _ui.value.copy(busy = false, message = "保存失败：${e.message ?: "网络错误"}")
            }
        }
    }

    fun test() {
        val c = code()
        if (c.isBlank()) return
        viewModelScope.launch {
            _ui.value = _ui.value.copy(busy = true, message = null)
            try {
                val r = ApiClient.api.portalTest(c)
                _ui.value = _ui.value.copy(busy = false,
                    message = if (r.ok) "测试消息已发送，请查看群" else "发送失败，请检查 webhook/加签/关键词")
            } catch (e: Exception) {
                _ui.value = _ui.value.copy(busy = false, message = "测试失败：${e.message ?: "网络错误"}")
            }
        }
    }

    fun unbind() {
        val c = code()
        if (c.isBlank()) return
        viewModelScope.launch {
            _ui.value = _ui.value.copy(busy = true, message = null)
            try {
                ApiClient.api.portalUnbind(c)
                store.clearCode()
                _ui.value = PortalUiState(bound = false, message = "已解绑，可重新输入配置码")
            } catch (e: Exception) {
                _ui.value = _ui.value.copy(busy = false, message = "解绑失败：${e.message ?: "网络错误"}")
            }
        }
    }

    fun clearMessage() {
        _ui.value = _ui.value.copy(message = null)
    }
}
