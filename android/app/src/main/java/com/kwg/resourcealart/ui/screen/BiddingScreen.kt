package com.kwg.resourcealart.ui.screen

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.kwg.resourcealart.data.model.BiddingNotice

private val DOMAINS = listOf("全部", "通信", "软件", "基金", "工业物联网")

@Composable
fun BiddingScreen(
    items: List<BiddingNotice>,
    selectedDomain: String,
    loading: Boolean,
    onDomainChange: (String) -> Unit,
) {
    val uriHandler = LocalUriHandler.current
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 8.dp),
        ) {
            DOMAINS.forEach { dom ->
                AssistChip(
                    onClick = { onDomainChange(if (dom == "全部") "" else dom) },
                    label = { Text(dom) },
                    colors = AssistChipDefaults.assistChipColors(
                        containerColor = if (dom == selectedDomain || (dom == "全部" && selectedDomain.isBlank()))
                            MaterialTheme.colorScheme.primaryContainer
                        else MaterialTheme.colorScheme.surface,
                    ),
                    modifier = Modifier.padding(end = 6.dp),
                )
            }
        }

        when {
            loading && items.isEmpty() -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
            items.isEmpty() -> Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text(
                    "暂无招标数据，请先在后台运行 python run_bidding.py",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            else -> {
                Text(
                    "共 ${items.size} 条 · 点击卡片打开原始公告",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 4.dp),
                )
                LazyColumn(Modifier.fillMaxSize()) {
                    items(items, key = { it.id }) { n ->
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 12.dp, vertical = 5.dp)
                                .clickable(enabled = n.url.isNotBlank()) {
                                    try { uriHandler.openUri(n.url) } catch (_: Exception) { }
                                },
                        ) {
                            Column(Modifier.padding(12.dp)) {
                                Text(
                                    n.title,
                                    style = MaterialTheme.typography.bodyLarge,
                                    fontWeight = FontWeight.Medium,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                Row(Modifier.padding(top = 6.dp)) {
                                    n.domains.forEach { d ->
                                        AssistChip(
                                            onClick = {},
                                            enabled = false,
                                            label = { Text(d, style = MaterialTheme.typography.labelSmall) },
                                            modifier = Modifier.padding(end = 4.dp),
                                        )
                                    }
                                }
                                val who = n.purchaser.ifBlank { n.fundCompany }
                                if (who.isNotBlank()) {
                                    Text("采购人：$who", style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                                }
                                val budget = n.budgetText.ifBlank {
                                    n.budgetYuan?.let { "%.0f 元".format(it) } ?: ""
                                }
                                val meta = listOfNotNull(
                                    n.noticeType.ifBlank { null },
                                    budget.ifBlank { null },
                                    n.deadline.ifBlank { null }.let { if (it.isNullOrBlank()) null else "截止 $it" },
                                    n.source.ifBlank { null },
                                ).joinToString(" · ")
                                if (meta.isNotBlank()) {
                                    Text(meta, style = MaterialTheme.typography.labelSmall,
                                        color = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.padding(top = 4.dp))
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
