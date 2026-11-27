package com.kwg.resourcealart.data.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** 客户自助配置：/api/portal/me 返回的脱敏资料 */
@Serializable
data class PortalProfile(
    val id: String = "",
    val name: String = "",
    val channel: String = "dingtalk",
    @SerialName("webhook_masked") val webhookMasked: String = "",
    @SerialName("secret_masked") val secretMasked: String = "",
    @SerialName("has_webhook") val hasWebhook: Boolean = false,
    @SerialName("has_secret") val hasSecret: Boolean = false,
    val categories: String = "B,C",
    val keyword: String = "resource",
    val enabled: Boolean = true,
)

@Serializable
data class PortalMeResponse(
    val ok: Boolean = false,
    val profile: PortalProfile = PortalProfile(),
)

/** 保存推送配置请求：留空字段表示保留服务端原值 */
@Serializable
data class PortalSaveRequest(
    val channel: String = "dingtalk",
    val webhook: String = "",
    val secret: String = "",
    val categories: String = "B,C",
    val keyword: String = "resource",
    val enabled: Boolean = true,
)

@Serializable
data class PortalOkResponse(
    val ok: Boolean = false,
    val profile: PortalProfile = PortalProfile(),
    val detail: String = "",
)

/** App 本地表单状态（不序列化到网络） */
data class PushForm(
    val code: String = "",
    val channel: String = "dingtalk",
    val webhook: String = "",
    val secret: String = "",
    val categories: String = "B,C",
    val keyword: String = "resource",
    val enabled: Boolean = true,
)
