package com.kwg.resourcealart.data.network

import com.kwg.resourcealart.BuildConfig
import com.kwg.resourcealart.data.model.BiddingNotice
import com.kwg.resourcealart.data.model.BiddingPage
import com.kwg.resourcealart.data.model.BiddingStats
import com.kwg.resourcealart.data.model.ChangePage
import com.kwg.resourcealart.data.model.Listing
import com.kwg.resourcealart.data.model.PortalMeResponse
import com.kwg.resourcealart.data.model.PortalOkResponse
import com.kwg.resourcealart.data.model.PortalSaveRequest
import com.kwg.resourcealart.data.model.RecommendationPage
import com.kwg.resourcealart.data.model.Stats
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

interface ApiService {
    /** 每日优选列表，category=B/C，不传则返回全部 */
    @GET("api/recommendations")
    suspend fun recommendations(
        @Query("date") date: String? = null,
        @Query("category") category: String? = null,
        @Query("page") page: Int = 1,
        @Query("page_size") pageSize: Int = 50,
    ): RecommendationPage

    @GET("api/listings/{id}")
    suspend fun listingDetail(@Path("id") id: String): Listing

    @GET("api/changes")
    suspend fun changes(@Query("days") days: Int = 7): ChangePage

    @GET("api/stats")
    suspend fun stats(): Stats

    // ---- 招标信息（独立于标的库）----
    @GET("api/bidding/notices")
    suspend fun biddingNotices(
        @Query("domain") domain: String? = null,
        @Query("source") source: String? = null,
        @Query("fund_company") fundCompany: String? = null,
        @Query("keyword") keyword: String? = null,
        @Query("days") days: Int = 0,
        @Query("page") page: Int = 1,
        @Query("page_size") pageSize: Int = 50,
    ): BiddingPage

    @GET("api/bidding/notices/{id}")
    suspend fun biddingDetail(@Path("id") id: String): BiddingNotice

    @GET("api/bidding/stats")
    suspend fun biddingStats(): BiddingStats

    // ---- 客户自助推送配置（配置码走请求头，不进 URL）----
    @GET("api/portal/me")
    suspend fun portalMe(@Header("X-Config-Code") code: String): PortalMeResponse

    @PUT("api/portal/me")
    suspend fun portalSave(
        @Header("X-Config-Code") code: String,
        @Body body: PortalSaveRequest,
    ): PortalOkResponse

    @POST("api/portal/test")
    suspend fun portalTest(@Header("X-Config-Code") code: String): PortalOkResponse

    @DELETE("api/portal/me")
    suspend fun portalUnbind(@Header("X-Config-Code") code: String): PortalOkResponse
}

object ApiClient {
    private val json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
        isLenient = true
    }

    /** baseUrl 来自 BuildConfig（本地调试）；正式上线可切换为云服务域名 */
    val api: ApiService by lazy {
        Retrofit.Builder()
            .baseUrl(BuildConfig.API_BASE_URL + "/")
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()
            .create(ApiService::class.java)
    }
}
