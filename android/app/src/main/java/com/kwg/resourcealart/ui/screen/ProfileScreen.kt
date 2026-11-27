package com.kwg.resourcealart.ui.screen

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp

@Composable
fun ProfileScreen(onRefresh: () -> Unit, onPushConfig: () -> Unit) {
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Text("我的", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Card(Modifier.fillMaxWidth().padding(top = 16.dp)) {
            Column(Modifier.padding(16.dp)) {
                Text("版本：0.1.0-M2", style = MaterialTheme.typography.bodyMedium)
                Text("数据源：土地 / 矿业权 / e交易 / 法院资产 / 全国产权门户等",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("分类阈值：300 万（企业类 B / 个人类 C / 双推 BC）", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("双推：≤300万的大宗资产同时出现在企业与个人两类", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text("推送：钉钉/企微/Server酱，可在下方自助绑定自己的机器人", style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        Button(onClick = onPushConfig, modifier = Modifier.fillMaxWidth().padding(top = 16.dp)) {
            Text("推送设置（配置码绑定）")
        }
        Text(
            "数据来自服务端每日公开采集；推送由服务端统一执行。\n收藏与个性化筛选将在后续版本开放。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(top = 16.dp),
        )
    }
}
