package com.kwg.resourcealart.ui.screen

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.kwg.resourcealart.viewmodel.PortalViewModel

/** 客户自助推送配置页：输入运营方发的配置码，绑定自己的钉钉/企微机器人。 */
@Composable
fun PushConfigScreen(vm: PortalViewModel = viewModel(), onBack: () -> Unit) {
    val ui by vm.ui.collectAsStateWithLifecycle()
    val scroll = rememberScrollState()

    var codeInput by remember { mutableStateOf("") }
    var channel by remember { mutableStateOf("dingtalk") }
    var webhook by remember { mutableStateOf("") }
    var secret by remember { mutableStateOf("") }
    var categories by remember { mutableStateOf("B,C") }
    var keyword by remember { mutableStateOf("resource") }
    var enabled by remember { mutableStateOf(true) }

    // 配置成功后把服务端脱敏资料同步到本地表单（密钥留空，不回显）
    LaunchedEffect(ui.profile) {
        ui.profile?.let { p ->
            channel = p.channel
            categories = p.categories
            keyword = p.keyword
            enabled = p.enabled
        }
    }

    Column(Modifier.fillMaxSize().padding(16.dp).verticalScroll(scroll)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onBack) { Text("返回") }
            Text("推送设置", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        }
        Text(
            "客户自助绑定机器人：向运营方领取配置码，填入自己的 Webhook 与加签密钥。" +
                "配置码是修改推送的唯一凭证，已加密保存在本机。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 4.dp),
        )

        ui.message?.let { msg ->
            Card(Modifier.fillMaxWidth().padding(top = 12.dp)) {
                Text(msg, Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium)
                TextButton(onClick = { vm.clearMessage() }) { Text("知道了") }
            }
        }

        if (!ui.bound) {
            Card(Modifier.fillMaxWidth().padding(top = 16.dp)) {
                Column(Modifier.padding(16.dp)) {
                    Text("第 1 步：输入配置码", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = codeInput,
                        onValueChange = { codeInput = it.trim().uppercase() },
                        label = { Text("配置码（RA- 开头）") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(12.dp))
                    Button(
                        onClick = { vm.verifyCode(codeInput) },
                        enabled = !ui.busy && codeInput.isNotBlank(),
                        modifier = Modifier.fillMaxWidth(),
                    ) { Text(if (ui.busy) "验证中…" else "验证并绑定") }
                    if (ui.loading) {
                        Spacer(Modifier.height(8.dp))
                        CircularProgressIndicator()
                    }
                }
            }
        } else {
            Card(Modifier.fillMaxWidth().padding(top = 16.dp)) {
                Column(Modifier.padding(16.dp)) {
                    Text("当前客户：${ui.profile?.name ?: "—"}", style = MaterialTheme.typography.titleMedium)
                    Text("Webhook：${ui.profile?.webhookMasked ?: "未配置"}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("加签密钥：${ui.profile?.secretMasked ?: "未配置"}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }

            Card(Modifier.fillMaxWidth().padding(top = 12.dp)) {
                Column(Modifier.padding(16.dp)) {
                    Text("第 2 步：配置推送", style = MaterialTheme.typography.titleMedium)
                    Spacer(Modifier.height(8.dp))
                    Text("通道", style = MaterialTheme.typography.bodyMedium)
                    listOf("dingtalk" to "钉钉机器人", "wecom" to "企业微信", "serverchan" to "Server酱").forEach { (v, label) ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            RadioButton(selected = channel == v, onClick = { channel = v })
                            Text(label)
                        }
                    }
                    OutlinedTextField(
                        value = webhook, onValueChange = { webhook = it },
                        label = { Text(if (channel == "serverchan") "SendKey（留空保留原值）" else "Webhook URL（留空保留原值）") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = secret, onValueChange = { secret = it },
                        label = { Text("加签密钥 SEC（留空保留原值）") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    )
                    Spacer(Modifier.height(8.dp))
                    Text("推送分类", style = MaterialTheme.typography.bodyMedium)
                    listOf("B,C" to "企业 + 个人", "B" to "仅企业类", "C" to "仅个人类").forEach { (v, label) ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            RadioButton(selected = categories == v, onClick = { categories = v })
                            Text(label)
                        }
                    }
                    OutlinedTextField(
                        value = keyword, onValueChange = { keyword = it },
                        label = { Text("钉钉自定义关键词") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                    )
                    Spacer(Modifier.height(12.dp))
                    Row {
                        Button(onClick = { vm.save(channel, webhook, secret, categories, keyword, enabled) },
                            enabled = !ui.busy, modifier = Modifier.weight(1f)) {
                            Text("保存配置")
                        }
                        Spacer(Modifier.width(8.dp))
                        OutlinedButton(onClick = { vm.test() }, enabled = !ui.busy, modifier = Modifier.weight(1f)) {
                            Text("测试推送")
                        }
                    }
                    Spacer(Modifier.height(8.dp))
                    TextButton(onClick = {
                        webhook = ""; secret = ""
                        enabled = !enabled
                        vm.save(channel, "", "", categories, keyword, enabled)
                    }) {
                        Text(if (enabled) "暂停推送" else "恢复推送")
                    }
                }
            }
            TextButton(onClick = { vm.unbind() }, enabled = !ui.busy,
                modifier = Modifier.padding(top = 8.dp)) {
                Text("解绑本机配置码")
            }
        }
        Spacer(Modifier.height(24.dp))
    }
}
