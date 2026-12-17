package com.kwg.resourcealart.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.kwg.resourcealart.data.model.BiddingNotice
import com.kwg.resourcealart.data.model.ChangeItem
import com.kwg.resourcealart.data.model.DailyRecommendations
import com.kwg.resourcealart.data.model.Listing
import com.kwg.resourcealart.data.network.ApiClient
import kotlinx.coroutines.async
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class UiState(
    val loading: Boolean = false,
    val daily: DailyRecommendations = DailyRecommendations("", emptyList(), emptyList()),
    val changes: List<ChangeItem> = emptyList(),
    val error: String? = null,
    // 招标信息（独立于标的库）
    val bidding: List<BiddingNotice> = emptyList(),
    val biddingDomain: String = "",      // 空=全部；否则 通信/软件/基金/工业物联网
    val biddingLoading: Boolean = false,
)

class MainViewModel : ViewModel() {
    private val _uiState = MutableStateFlow(UiState())
    val uiState: StateFlow<UiState> = _uiState.asStateFlow()

    init {
        refresh()
    }

    fun refresh() {
        viewModelScope.launch {
            _uiState.value = _uiState.value.copy(loading = true, biddingLoading = true, error = null)
            // 招标数据单独 try，失败不影响标的库三个 Tab
            val biddingDeferred = async {
                try {
                    ApiClient.api.biddingNotices(
                        domain = _uiState.value.biddingDomain.ifBlank { null },
                        pageSize = 100,
                    ).items
                } catch (e: Exception) {
                    emptyList<BiddingNotice>()
                }
            }
            try {
                val biz = ApiClient.api.recommendations(category = "B", pageSize = 50)
                val personal = ApiClient.api.recommendations(category = "C", pageSize = 50)
                val changes = ApiClient.api.changes(days = 7)
                val bidding = biddingDeferred.await()
                _uiState.value = _uiState.value.copy(
                    loading = false,
                    biddingLoading = false,
                    daily = DailyRecommendations(
                        date = biz.date.ifEmpty { personal.date },
                        business = biz.items,
                        personal = personal.items,
                    ),
                    changes = changes.items,
                    bidding = bidding,
                )
            } catch (e: Exception) {
                val bidding = try { biddingDeferred.await() } catch (_: Exception) { emptyList() }
                _uiState.value = _uiState.value.copy(
                    loading = false,
                    biddingLoading = false,
                    bidding = bidding,
                    error = "连接服务端失败：${e.message ?: "未知错误"}\n请确认服务端已启动且 IP 配置正确",
                )
            }
        }
    }

    /** 招标 Tab 内切换领域筛选：切换后只重拉招标数据。 */
    fun setBiddingDomain(domain: String) {
        _uiState.value = _uiState.value.copy(biddingDomain = domain, biddingLoading = true)
        viewModelScope.launch {
            try {
                val items = ApiClient.api.biddingNotices(
                    domain = domain.ifBlank { null }, pageSize = 100,
                ).items
                _uiState.value = _uiState.value.copy(bidding = items, biddingLoading = false)
            } catch (e: Exception) {
                _uiState.value = _uiState.value.copy(biddingLoading = false)
            }
        }
    }
}
