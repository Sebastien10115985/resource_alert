# 招标信息数据源与接入方案

> 版本：v0.1 ｜ 日期：2026-12-17 ｜ 状态：数据源已公开调研，接入方案待评审
> 适用范围：管理员后台 Web 页、Android App 各新增一个独立 Tab，展示"招标信息"。
> 关注领域：**通信 / 软件（信息化）/ 基金公司 / 工业物联网** 四类。
> 本文只写**已在公开渠道核实或明确标注"待实测"**的内容；延续本项目一贯原则——不虚构接口、不承诺未验证平台的可用性、不绕过登录和验证码。

---

## 0. 一句话结论（先回答"去哪搜数据"）

- **免费、可合规程序化的主力源**：`中国政府采购网(ccgp)` + `运营商三家采购网(移动/电信/联通)` + `人民银行集中采购中心(jzcg)` + `金采网(cfcpn)`，全部是**公开页面、免登录**，按关键词限速抓取即可覆盖四类关注领域。
- **补充源**：`基金公司官网采购公示栏`（静态 HTML，最规范的是中银基金的月度表）、`深圳公共资源交易/阳光采购`（南方、安信等基金聚集地）、`南方电网/中烟`等央企采购平台（工业物联网项目）。
- **权威底座**：`中国招标投标公共服务平台(cebpubservice)` 和 `全国公共资源交易平台(ggzy)` 是数据源头，但前者搜索有VAPTCHA、后者列表有验证码——**只取公开首页/详情页做去重基线，不硬闯列表**。
- **想省事、要稳定结构化数据**：采购商业 API（标探 typebid / 蓝寰 / APISpace / 剑鱼），按年付费，合规最稳。
- **不存在**"官方对公众免费开放的批量招标 API"。网上说的"数据接口规范"（ccgp、cebpub）都是给地方分网/交易平台**对接上报**用的，不是给第三方爬取用的，别踩这个坑。

> 重要认知：招标信息和现有"标的库"是**两个不同维度**。标的是"在挂的可买资产"（土地/房产/股权），招标是"待投标的机会线索"（采购人/预算/开标时间/公告类型）。建议**独立建表、独立采集器、独立 API、独立 Tab**，复用现有的采集调度框架和去重基础设施即可。

---

## 1. 数据源全景（决策用）

### 1.1 三条获取路径对比

| 路径 | 代表 | 成本 | 稳定性 | 合规性 | 建议 |
|---|---|---|---|---|---|
| ① 公开页面限速采集 | ccgp、运营商三站、jzcg、基金官网 | 免费 | 中（改版/限流需维护） | 高（只抓匿名公开页） | **一期主力** |
| ② 商业数据 API | 标探、蓝寰、APISpace、剑鱼 | 数千~20万/年 | 高（结构化、有 SLA） | 高（授权调用） | 三期评估/要规模时走 |
| ③ 市级数据开放平台申请制 | 温州/衢州/金华 data 开放平台 | 免费但需申请 | 中 | 高（官方授权） | 补漏，覆盖有限，不做主力 |

### 1.2 国家级底座平台（四类都能覆盖，优先级最高）

| 平台 | 网址 | 列表获取方式 | 登录/验证码 | 抓取可行性与要点 |
|---|---|---|---|---|
| **中国政府采购网**（中央主网） | `www.ccgp.gov.cn`；搜索 `search.ccgp.gov.cn` | 搜索页 `bxsearch?searchtype=1&page_index=1&bidSort=0&pinMu=0&bidType=0&dbselect=bidx&kw=关键词`（参数来自社区实测，**上线前需人工点选抓包复核**）；无公开 API/RSS | 免登录；**有 IP 频率限制**（官方留言确认查询过多会封 IP 段，需打 400-810-1996 解封）；robots.txt 实测 404 | **一期第一源**。请求间隔 ≥3~4 秒、单线程；用"关键词×公告类型"矩阵取首页，不深翻 |
| **中国招标投标公共服务平台** | `www.cebpubservice.com` / `.cn` | 搜索接口 `getStringMethod.do`（JSON）；详情走 `/detail/open` 中转页；无公开 RSS | 免登录；**搜索接口已启用 VAPTCHA**——每会话仅首次查询免验证，翻页/换词即弹验证码 | 数据源头之一（各省交易平台都往这里推）。**每个"关键词×业务类型"开新会话只取首页**；不翻页硬刚。另有付费"信息API"和面向交易平台的"直连对接"(connect.cebpubservice.com)，后者需签协议，不适合我们 |
| **全国公共资源交易平台** | `www.ggzy.gov.cn`；数据服务 `data.ggzy.gov.cn` | 详情页静态 HTML 可直连；列表接口 `getTradList` 有验证码+限流；"接口服务"为申请制 | 详情页免登录；列表有风控 | **现有 `collectors/ggzy.py` 已接入**（throttled 组，风控即降级）。作为去重基线，不做列表主力 |

> **别踩的坑**：ccgp《数据接口规范》(财信〔2024〕8号，现行 v1.2) 和 cebpub《直连对接系统》都是**发布方/地方分网/交易平台上报数据**的通道，个人和普通企业拿不到，不要按"公开 API"去申请。

---

## 2. 四类关注领域的数据源清单

### 2.1 通信（运营商 + 通信设备/工程）

| 平台 | 网址 | 列表/详情接口 | 登录/验证码 | 抓取要点 |
|---|---|---|---|---|
| **中国移动采购与招标网** | `b2b.10086.cn` | 列表接口 `api-b2b/api-sync-es/common`（POST，返回 JSON：uuid/id/publishType/name/publishDate/companyTypeName）；详情 `POST /api-b2b/api-sync-es/white_list_api/b2b/publish/queryDetail`，`noticeContent` 为 base64 的 PDF/doc | 公告免登录；Vue SPA；站点仍用较老 TLS 套件，`urllib`/`fetch` 直连可能握手失败 | 社区已有 playwright 拦截 XHR 的成熟做法可借鉴。公告详情页 URL 模式：`#/noticeDetail?publishId=&publishUuid=&publishType=&publishOneType=`。避开"系统停机公告"窗口 |
| **中国电信阳光采购网** | `caigou.chinatelecom.com.cn` | 详情 URL 含 `docTypeCode`（`TenderAnnouncement` 招标 / `CompareSelect` 询比 / `PurchaseAnnounceBasic` 采购公告）+ `securityViewCode` + `id` | 公告免登录；领标书/异议/CA 才需注册 | **最适合按 docTypeCode 分栏批量拉**。公告明确"仅在本网 + cebpubservice 发布"，双源交叉可补漏 |
| **中国联通采购与招标网** | `www.chinaunicombidding.cn`（详情 `/bidInformation/detail?id=`）；首页 `uscm.chinaunicom.cn:18008` | 列表按"集团/分公司/子公司"三级栏目；无公开 API/RSS | 公告免登录；投标/领文件才需注册 | 季度招标采购计划公告（如"2026Q4第三批"）是**前瞻性线索**，建议单列。电子交易 `www.cuecp.cn` 需注册，不碰 |

### 2.2 软件 / 信息化

**核心方法：软件类不是专门平台，而是"关键词 + 公告类型"在底座平台上筛选。** 用 `信息化 / 软件开发 / 系统集成 / 信创 / 网络安全等级保护 / 数据治理 / 云平台 / 算力 / 数据中心` 等词在 ccgp、运营商三站、ggzy 上跑。

| 渠道 | 网址 | 特点 |
|---|---|---|
| **人民银行集中采购中心** | `jzcg.pbc.gov.cn` | **金融 IT 采购最易批量**：freecms 静态页，URL 含 `noticeType` 分类参数，公告 HTML 规整。成方金科、中国银联、金融基础数据中心等采购都在这 |
| **中国金融集中采购网（金采网）** | `www.cfcpn.com` | 银行/资管采购公告与供应商征集集中地；公告公开可读，报名需免费注册。四类里的"基金公司"大量落地在这里 |
| **南方电网供应链统一服务平台** | `www.bidding.csg.cn` | 有"信息化/软件研发"类目；工业物联网项目（物联网设备接入、能源工业互联网）也在这 |
| **中烟电子采购平台** | `cgjy.tobacco.com.cn` | 信息化 + 智能物联系统类项目 |
| 运营商 IT 子公司 | 中电信数智 / 联通数字科技 / 中移集成 | 走对应运营商三站，用"软件/平台/系统/云"关键词 |
| 商业聚合（备选） | 剑鱼标讯 `jianyu360.cn`、千里马、采招网 | 均无免费 API（剑鱼企业版 5~20 万/年）；只做人工查或三期采购评估 |

### 2.3 基金公司（公募/资管）

**这一类最分散——没有统一的基金行业招标平台**，按三条线拼：

| 渠道 | 网址 / 实例（已核实） | 接入特征 |
|---|---|---|
| **基金公司官网采购公示栏** | 华安基金 `huaan.com.cn/purchase_disclosure.html`（逐条公告+邮箱报名）；中银基金 `bocim.com/Info/305700`（月度"集中采购项目公示"表格：项目/中选供应商/价格/采购方式） | 静态 HTML、免登录、无验证码，**最适合自建爬虫**。中银的月度表格结构化最好。但各家栏目路径不一，需逐家配 URL |
| **集团/金控采购门户** | 光大证券集采 `purms.ebscn.com`（光大保德信基金）；太平保险集采 `eps.cntaiping.com`（太平基金）；财信金控 `pms.hnchasing.com`（财信基金，需注册+500元标书费） | 公告页公开可读；报名/下载标书要注册，不碰登录墙 |
| **属地公共资源交易中心** | 深圳公共资源交易 `szggzy.com`、深圳阳光采购 `ygcg.szexgrp.com`——南方基金（机房租赁 YG26ZG0054143）、安信基金（IT 审计）均由深国招代理挂此 | 交易中心公开列表免登录；公告载明"仅在本平台发布" |
| **行业集中采购** | 金采网 `cfcpn.com` + 人民银行集采 `jzcg.pbc.gov.cn` | 见 §2.2，是覆盖基金 IT 采购的最高性价比入口 |

> 落地建议：按中基协公募基金公司名单（约 150 家）建一张"官网采购公示 URL 配置表"，低频巡检；高频标的（机房、投研系统、桌面服务、数据库授权）叠加金采网 + 深圳阳光采购 + jzcg 三处关键词订阅。

### 2.4 工业物联网

**同样没有专属平台**，靠"关键词 × 平台"组合：

- **第一落点 ccgp**：直接检索"工业物联网"命中高校与科研院所项目（太原理工"工业物联网安全监控系统"、北理工"工业物联网接入及智能计算系统"、北邮"工业物联网试验环境"，预算可达千万级）。
- **央企/行业平台**：南方电网 `bidding.csg.cn`（物联网设备接入应用支撑、能源工业互联网）、陕西 `ggzy.shaanxi.gov.cn`（油田生产物联网）、中烟 `cgjy.tobacco.com.cn`（设备智能物联系统）、电信 `caigou.chinatelecom.com.cn`（天翼物联/智慧园区物联网系统集成）。
- **关键词变体库（防漏召）**：`工业物联网 / 物联网平台 / 物联感知 / 智能物联 / 设备联网 / 边缘计算网关 / MES / 能源工业互联网 / 智慧园区 / 传感器集成`。用 "关键词 × 公告类型 × 平台" 三向矩阵跑，不要单关键词。

### 2.5 域划分速查（一条公告打标到哪一类）

| 域 | 命中关键词（标题/正文） | 主要来源平台 |
|---|---|---|
| 通信 | 基站/传输/光网/核心网/5G/网络优化/通信工程/语音/短信网关 | 运营商三站 + ccgp |
| 软件 | 软件开发/系统集成/信创/云平台/数据治理/网络安全/等保/算力/数据库/投研系统 | ccgp + jzcg + 运营商三站 |
| 基金 | 基金公司名 + 采购/招标（Wind/数据库授权/投研/机房/桌面服务） | 基金官网 + 金采网 + 深圳阳光采购 |
| 工业物联网 | 见 §2.4 关键词变体库 | ccgp + 南网/中烟/陕西 ggzy |

> 一条公告可同时命中多域（如"电信物联网平台"=通信+软件+工业物联网），建议 `domains` 存数组，Tab 内按域筛选。

---

## 3. 付费 API 备选（要规模/要稳定时）

| 服务 | 地址 | 形态与价格（公开口径） | 备注 |
|---|---|---|---|
| **标探 typebid** | `typebid.com/v1`（REST GET）+ `/mcp` | `Authorization: Bearer bt_…`；VIP 800 次/天、SVIP 3,000、企业版 20,000；金额单位万元 | **最具性价比、最易接**。示例：`GET /v1/notices?q=物联网&prov=440000&size=5`。覆盖全国公共资源交易平台工程建设/政府采购公告 |
| **APISpace 全国招投标查询** | `23330.o.apispace.com/project-info/project-list` | POST form + `X-APISpace-Token`；项目列表/详情/结构化三接口 | 返回带 `collectUrl` 原始来源链接，可回溯校验 |
| **蓝寰数据（标讯开放平台）** | `gdweilao.com/solutions/data-platform` | 检索 API + 订阅推送 + 历史整包 + 私有化；120+ 字段；未登录每天免费体验 1 次 | 自报 1200 万+条、日增 2000+；仅公开渠道、保留来源快照 |
| **剑鱼标讯** | `jianyu360.cn/front/dataMarket/dataInterface` | 企业 API 定制，5~20 万元/年 | 自报覆盖 9000+ 源站，按行业/地域/规模/时间返回 |
| 企查查标找找 | 企查查开放平台 | 会员制 / API 约 1 元/次 | 补充渠道 |

> 数据量为各平台**自报营销口径**，引用时须注明；选型前用免费版/试用验证"通信/软件/基金/工业物联网"四类在本地的实际召回率再付费。

---

## 4. 合规红线（必须遵守，写进实现和 PR 说明）

1. **只抓匿名公开页**：不越登录墙、不伪造 Cookie/身份、不识别或破解验证码、不突破技术措施。触碰即违反《反不正当竞争法》(2025 修订) 的"绕过技术措施"红线；国家数据局解读的"四不"原则——不非法侵入、不干扰服务、不破坏技术措施、不损害他人权益。
2. **限速和退避**：ccgp ≥3~4 秒/请求、单线程；其余源 ≥0.5 秒；遇 403/429 退避 10~30 分钟。不做规模化替代性转载（官方公告普遍声明"其他媒介转载无效"）。
3. **个人信息最小化**：联系人/电话/邮箱属个人信息，非必要不入库；确需展示则脱敏、限定用途、设留存期限。
4. **保留来源与时间戳**：每条公告存原始 URL、来源平台、公告编号、采集时间，供核查；`robots.txt` 404（未声明）按社区惯例处理，但保持礼貌。
5. **不做实质替代**：采集结果用于"线索发现/内部提醒"，不原样对外提供竞品式检索服务。

---

## 5. 落地方案：后台 Web 与 App 各开一个独立 Tab

### 5.1 数据模型（独立于 listings，新建表）

在 `server/db/store.py` 的 `SCHEMA` 增加：

```sql
CREATE TABLE IF NOT EXISTS bidding_notices (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,              -- ccgp | cmcc | telecom | unicom | jzcg | cfcpn | fund_site | ggzy | ...
    external_id TEXT NOT NULL,
    notice_type TEXT,                  -- 招标公告/询比/竞争性谈判/资格预审/采购计划/中标公示...
    domains TEXT,                      -- JSON 数组：["通信","软件","工业物联网"]
    title TEXT,
    purchaser TEXT,                    -- 采购人/招标人
    agency TEXT,                       -- 招标代理
    budget_yuan REAL, budget_text TEXT,
    province TEXT, city TEXT,
    deadline TEXT,                     -- 投标截止/开标时间
    publish_date TEXT,
    fund_company TEXT,                 -- 命中基金公司时填公司名
    url TEXT NOT NULL,
    content TEXT,                      -- 公告正文（或摘要）
    collected_at TEXT,
    raw TEXT,
    UNIQUE(source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_bidding_publish ON bidding_notices(publish_date);
CREATE INDEX IF NOT EXISTS idx_bidding_domains ON bidding_notices(domains);
```

### 5.2 采集器与配置（复用现有框架）

- 新增 `server/collectors/bidding/` 子包，基类继承 `collectors/base.py::BaseCollector`（`get()` / `polite_sleep()` / `collect()`）。
- 每个源一个 Adapter：`bidding_ccgp.py`、`bidding_cmcc.py`、`bidding_telecom.py`、`bidding_unicom.py`、`bidding_jzcg.py`、`bidding_cfcpn.py`、`bidding_fund_site.py`（配置表驱动）、`bidding_ggzy_detail.py`。
- `collectors/filter.py` 增加 `classify_bidding_domain(title, content) -> list[str]`（§2.5 关键词矩阵）与结果类剔除（中标公示/成交结果默认不入库，与现有"已成交不入库"一致）。
- `config.yaml` 增加 `bidding:` 段：`enabled`、`keywords`（按域分组）、`notice_types`、`fresh_days`、`sources.<name>.{enabled, group, interval, ...}`；沿用 `group: open/throttled` 与 `cooldown_sec`。
- 调度入口 `run_daily.py` 增加一步：跑招标采集器 → 写 `bidding_notices` → 域打标。**建议与现有标的库同频（每日 07:30），不额外增加对同一站点的请求次数**（ccgp 本就限速，别叠加）。

### 5.3 API（新增，不动现有 `/api/recommendations` 等）

在 `server/api/main.py` 注册新路由（或新建 `api/bidding.py` 再 `include_router`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/bidding/notices?domain=&source=&fund_company=&keyword=&days=&page=` | 招标列表（分页、按域/来源/基金公司/关键词筛选） |
| GET | `/api/bidding/notices/{id}` | 详情（含正文、原始链接） |
| GET | `/api/bidding/stats` | 各域/各来源条数、最近采集时间 |
| GET | `/api/admin/bidding/notices` / `/stats` | 后台用只读接口（可与 App 共用） |

### 5.4 后台 Web Tab（改 `server/api/admin.py` 内嵌 HTML）

现有后台是 `admin.py` 里的单文件 HTML，Tab 机制已现成（`switchTab(t)` + `.tabs button[data-tab]` + `section.panel#panel-*`）。新增一个 Tab 只需三步：

1. 在 `.tabs` 里加：`<button data-tab="bidding" onclick="switchTab('bidding')">招标信息</button>`（放在"推送客户"前）。
2. 加一个 `section.panel#panel-bidding`：筛选行（域下拉、来源下拉、基金公司输入、关键词、时间范围）+ 表格（域标签/公告类型/标题/采购人/预算/截止/来源/操作）+ 分页。
3. JS 加 `loadBidding(page)` 调 `/api/admin/bidding/notices`，并在 `loadAll()` 里调用；详情复用现有 modal 或新开一个。

### 5.5 Android Tab（改 `MainActivity.kt`）

现有底部导航在 `MainActivity.kt` 的 `items` 列表 + `when(selectedIndex)`，新增第 4 个 Tab：

1. `items` 加 `NavItem("招标", Icons.Filled.Gavel)`（需 import `Icons.Filled.Gavel`）。
2. `when(selectedIndex)` 增加分支：`3 -> BiddingScreen(...)`。
3. 新增 `ui/screen/BiddingScreen.kt`（列表 + 域筛选 Chips + 关键词搜索 + 下拉刷新），在 `data/model/` 加 `BiddingNotice`，`data/network/ApiService.kt` 加 `GET /api/bidding/notices` 与 Retrofit 接口，`MainViewModel` 加对应 state 与加载方法，Room 可缓存最近 N 条供离线看。
4. 详情用浏览器打开原始公告（延续现有"原公告用浏览器打开"约定），不在 App 内套壳。

---

## 6. 实施分期建议

| 阶段 | 内容 | 产出 |
|---|---|---|
| **一期（推荐 MVP）** | ccgp 关键词矩阵（≥4s 限速）+ 运营商三站（移动 JSON / 电信 docTypeCode / 联通栏目）+ jzcg + 金采网；域打标；独立表/API；后台 Tab + App Tab 打通 | 四类各能稳定出数，端到端可见 |
| **二期** | cebpub 每组合只取首页（避 VAPTCHA）、基金公司官网 URL 配置表（先接 10~20 家大的）、深圳阳光采购、南网/中烟；增量与去重完善 | 覆盖面与召回率提升 |
| **三期** | 评估付费 API（优先标探：单价低、REST+MCP、结构化好）；按四类实际召回率决定是否采购；深链/推送订阅 | 规模化与稳定性 |

---

## 7. 待实测/未确认项（如实标注，不写成结论）

### 7.1 逐源实测结论（2026-12-17，本机真实 HTTP 请求）

| 源 | 实测 URL | HTTP / 返回 | 能否抓取 | 原因 |
|---|---|---|---|---|
| **华安基金** | `https://www.huaan.com.cn/purchase_disclosure.html` | 200，标题+正文同页 | ✅ 抓到 60 条 | `<a onclick="aClick(id)">标题</a>` + `<ul id=id>正文</ul>`，结构稳定 |
| **人民银行集采 jzcg** | 接口 `https://jzcg.pbc.gov.cn/freecms/rest/v1/notice/selectInfoMoreChannel.do?siteId=9e9a312c-…&channel=4081b14c-…&purchasingtype=1&currPage=1&pageSize=20&noticeType=00101,001052,001053&selectTimeName=noticeTime` | 200，JSON，total=601（总行）/685（分支） | ✅ 抓到 33 条（首轮） | 已攻克：首页是导航壳无公告链接，真正的公告走这个前端 AJAX 接口，字段结构化（采购人/预算/代理/开标时间/详情 pageurl）。采集器 `collectors/bidding/jzcg.py` |
| **中国政府采购网 ccgp** | `https://search.ccgp.gov.cn/bxsearch?searchtype=1&page_index=1&bidSort=0&pinMu=0&bidType=0&dbselect=bidx&kw=工业物联网` | 200 但标题=**「频繁访问!中国政府采购网」**；主站 `https://www.ccgp.gov.cn/` 返回 **403** | ❌ 0 条 | **本机出口 IP 被限流/封禁**，返回的是限流页而非搜索结果；采集器识别后优雅降级记 `blocked`，不绕过。这是最可能"换环境就能用"的源（详见 §7.2） |
| **中烟电子采购** | `https://cgjy.tobacco.com.cn/zcfwzb/index.jhtml`（+ zbhwzb/zchwzb） | 200，静态栏目页 | ✅ 抓到 4 条（领域过滤后） | 标题在 `<span title>` 属性里；采集器 `collectors/bidding/tobacco.py`。命中软件（云平台续保/监管平台运维）、工业物联网（量产线设备） |
| jzcg 首页（旧方案） | `https://jzcg.pbc.gov.cn/` | 200 | ❌ 0 条 | 首页只有栏目导航链接（`/freecms/site/templet/...` 栏目入口），无具体公告；旧 `bidding_generic` 配了首页 + `link_contains` 过滤条件，全部落空——**这是之前只有华安一个源的直接原因**，已用 jzcg 专用接口采集器取代 |
| 中银基金 | `https://www.bocim.com/Channel/280868` → `/Info/305953` | 200，月度公示表格 | ⚠️ 不接入 | 公示的是**采购结果**（已中选供应商/价格），按"已成交不入库"规则排除——对投标机会无价值 |
| 中国移动 / 电信 | `b2b.10086.cn` / `caigou.chinatelecom.com.cn` | 200 但仅 835 / 1930 字节 | ⚠️ 待逆向接口 | 纯 SPA 骨架，公告走 JS 接口（移动 `api-sync-es/common`、电信详情页 docTypeCode），需单独逆向；老 TLS 套件直连有风险 |
| 中国联通 | `https://www.chinaunicombidding.cn/` | **412 Precondition Failed** | ❌ | 站点要求特定请求头/证书校验，直连被拒 |
| 金采网 | `https://www.cfcpn.com/` | 502（代理隧道失败） | ❌ | 本机网络出口到该站不通 |
| 深圳阳光采购 | `https://ygcg.szexgrp.com/` | 200，SPA（0 链接） | ⚠️ 待逆向 | 数据在前端接口，需抓包 |
| 南方电网 | `https://www.bidding.csg.cn/` | 200，首页仅入口 | ⚠️ 待逆向 | 标讯在 `/zbcg/index.jhtml` 子栏目，需进一步探测 |
| 中招公共服务平台 | `https://www.cebpubservice.com/` | 200，首页是新闻 | ⚠️ 待逆向 | 公告查询接口有 VAPTCHA（每会话首查免验证），不适合批量 |

> **结论**：之前"只有华安一个源"的根因是——① jzcg 只配了导航首页、没配真正的 JSON 接口；② ccgp 在本机被限流封 IP。本轮已修复①（jzcg 接口采集器 33 条）、新增中烟（4 条），现在共 4 个可用源；②需换出口 IP / 住宅代理 / 授权 API，按合规原则不硬闯验证码。

### 7.2 ccgp 限流：会禁多久、能否绕过（2026-12-17 实测分析）

**现象**：本机出口 IP 访问 ccgp 搜索页返回「频繁访问!中国政府采购网」（HTTP 200 但内容是限流提示），主站 `www.ccgp.gov.cn` 直接 403。你手动浏览器能访问，说明是**服务器端针对本机出口 IP 的限流**，不是站点故障、也不是采集器解析问题。

**一般禁多久**（行业经验，非官方承诺）：
- 轻度限流（短时间请求过多）：通常 **数分钟到 30 分钟**自动解除；
- 中度（持续高频）：可能 **数小时**；
- 重度/多次触发：可能升级为 **1~24 小时**甚至更久，ccgp 官方留言回复过"查询次数过多会封 IP 段，需拨 400-810-1996 解封"——说明存在自动封禁 + 人工解封两级机制。
- 具体时长站点未公开，取决于触发阈值和被封次数。

**合规的应对办法（推荐，按优先级）**：
1. **换干净出口 IP**：把采集部署到独立公网 IP 的云服务器（尤其非机房 IP 段），或让当前机器换网络出口；本机是共享/被标记 IP 才会中招。这是最有效、最合规的办法。
2. **大幅降低频率**：ccgp 单机请求间隔已设 4 秒，若仍触发可加大到 10~30 秒、减少关键词数量、只在凌晨低峰跑。
3. **用官方授权数据通道**：ccgp 有《数据接口规范》(v1.2) 面向地方分网/财政厅公函申请对接；cebpub 有付费"信息API"和"直连对接系统"——走授权渠道最稳，但要走申请/付费。
4. **换商业 API**：标探/蓝寰/APISpace 等已合规聚合了 ccgp 及全国公共资源数据（见 §3），按次付费、无 IP 封禁问题。这是"要规模又省事"的首选。
5. **浏览器手动兜底**：你手动能访问，可定期手工在 ccgp 搜关注关键词、把结果链接给我做补充录入（非自动化，合规）。

**不做的（违反合规红线）**：伪造 Cookie/身份、识别或破解验证码、IP 代理池轮换规避封禁、绕过技术措施——这些触碰《反不正当竞争法》(2025 修订) 与项目合规原则（§4），一律不做。采集器已做到"命中限流页即识别并降级为 0 条、记录 blocked"，不硬闯。

1. ccgp `bxsearch` 的完整参数清单**无公开文档**，来自社区项目与页面实测，网站改版可能失效——上线前人工点选抓包复核一次。
2. 移动 `api-sync-es/common` 的接口路径/参数来自社区 playwright 教程，老 TLS 直连可能失败——需在本机验证直连是否可行，不行再考虑 playwright（注意不绕验证码、不伪造身份）。
3. 全国公共资源交易平台"接口服务"的具体申请门槛与开通周期未获公开文档——如需走需在 `data.ggzy.gov.cn` 在线申请页确认。
4. 各商业 API 报价来自官网/第三方测评，采购前需向厂商询价并试用验证四类召回率。
5. 基金公司官网栏目路径逐家不同——配置表需人工梳理，先做规模大、公示规范的头部公司。

---

## 8. 参考来源（本次调研主要出处）

- 中国政府采购网 数据标准及规范：`ccgp.gov.cn/sjbzjgf`；IP 封禁留言：`ccgp.gov.cn/zxly`
- 中国招标投标公共服务平台 直连对接：`cebpubservice.com/system/joint`；TenderCrawler（VAPTCHA 实测）：`github.com/ir-st/TenderCrawler`
- 全国公共资源交易平台 数据服务：`data.ggzy.gov.cn`
- 运营商：移动 `b2b.10086.cn`（社区 playwright/油猴脚本实测）、电信 `caigou.chinatelecom.com.cn`、联通 `chinaunicombidding.cn`
- 金融：金采网 `cfcpn.com`、人民银行集采 `jzcg.pbc.gov.cn`、华安/中银基金官网采购公示
- 付费 API：`typebid.com/docs/api`、`gdweilao.com/solutions/data-platform`、`apispace.com`、`jianyu360.cn`
- 合规：最高检《爬取数据须遵规》`spp.gov.cn`、国家数据局《自动化程序收集公开数据的合法边界》`nda.gov.cn`

---

## 9. 编码落地清单（已实现，独立于标的库）

招标信息与标的库**完全分离**：独立表 `bidding_notices`、独立采集器包、独立 API、独立 Tab。现有标的库的采集/评分/推荐/三个 Tab 逻辑均未改动。

### 9.1 服务端新增/改动文件

| 文件 | 改动 | 说明 |
|---|---|---|
| `server/common.py` | 新增 `BiddingNotice` dataclass | 招标 Schema，与标的 `Listing` 并列，互不干扰 |
| `server/db/store.py` | 新增 `bidding_notices` 表 + `upsert_bidding/bidding_notices/bidding_detail/bidding_stats` | 独立 CRUD，按 `(source, external_id)` 去重 |
| `server/collectors/bidding/` | 新增子包：`base.py` / `filter.py` / `ccgp.py` / `generic.py` / `huaan.py` / `jzcg.py` / `tobacco.py` | 基类、领域打标与结果过滤、ccgp、通用静态页、华安基金、人民银行集采 JSON 接口、中烟静态栏目页采集器 |
| `server/collectors/bidding/filter.py` | 领域关键词表 | 通信/软件/基金/工业物联网四类打标 + 中标/成交结果类剔除 |
| `server/run_bidding.py` | 新增 | 招标专用采集入口（与 `run_daily.py` 解耦，不触发标的评分/推送） |
| `server/api/bidding.py` | 新增 | 5 个只读 API（App 端 3 + 后台端 2），已注册到 `main.py` |

### 9.2 后台 Web（改 `server/api/admin.py`）

新增「招标信息」Tab（在「变更记录」与「推送客户」之间）：领域/来源/基金公司/关键词/时间筛选 + 分页列表 + 详情弹窗（含正文）；复用现有 `switchTab`/modal 机制，原有 5 个 Tab 不变。

### 9.3 Android（改 4 个文件 + 新增 1 个）

| 文件 | 改动 |
|---|---|
| `data/model/Listing.kt` | 追加 `BiddingNotice` / `BiddingPage` / `BiddingStats` |
| `data/network/ApiService.kt` | 追加 3 个招标接口 |
| `viewmodel/MainViewModel.kt` | 追加招标 state + 并发加载 + `setBiddingDomain` 筛选 |
| `ui/screen/BiddingScreen.kt` | **新增**：领域筛选 Chips + 卡片列表 + 点击打开原公告 |
| `MainActivity.kt` | 底部导航加第 4 项「招标」（Gavel 图标），原「我的」顺延为第 4 位 |

### 9.4 统一启动入口与缓存（2026-12-17 补充）

**数据独立，入口统一**：招标与标的在存储/采集器/API/Tab 四层完全独立、互不干扰，但**采集执行收敛为一个入口**——`run_daily.py` 一次运行同时完成标的更新与招标采集。调度器也只有一个 job。

- **一个常驻进程、两个独立 job 并发**：`scheduler.py` 一个进程拉起，两个 job 在**同一时刻 07:30 并发触发**——标的库（调 `run_daily.py --only-listings`）与招标（调 `run_bidding.py`）各占线程池一个 worker，作为独立进程并行跑。标的采集慢（十几个站点）、招标快，并发总时长取决于较慢者；某 job 失败不影响另一个。SQLite 写连接已设 `timeout=30`，避免并发写锁冲突；关闭时 `shutdown(wait=True)` 等两个采集跑完再退出（不中途腰斩）。
- **手动统一入口**：直接跑 `run_daily.py`（不带 `--only-listings`）时，流程为「标的采集/评分/优选/推送 → 招标采集/入库/写缓存」，一条命令两者都跑；招标段通过 `collect_bidding(cfg, store)` 复用同一份配置与 Store，失败做异常隔离，不影响标的库主流程。`--dry` 时两者都不采集。`--only-listings` 只跑标的、跳过招标段，专供 scheduler 的标的 job 用，避免招标被重复采集。
- **何时采集**：`scheduler.py` 常驻进程——你只需拉起这**一个**进程。WorkBuddy/系统 cron 若不用常驻进程，则配两条命令（`run_daily.py --only-listings` 与 `run_bidding.py`）。App/后台不会自行采集，只展示结果。
- **缓存文件**：招标采集每轮把所有源抓到的条目 + 各源状态写入 `data/bidding_cache.json`（含时间戳）。API 在数据库为空时**自动从该缓存兜底**读取，所以即使某轮被限流抓到 0 条，上次成功抓取的数据仍可见。缓存是纯 JSON，可直接打开核对。
- **新增可用源**：`bidding_huaan`（华安基金采购公示）——标题+正文同页、无登录无验证码，实测一轮抓到 **60 条真实公告**（基金 60 / 软件 42 / 通信 8），已入库并写缓存。ccgp 本机直连命中「频繁访问」限流页，按合规设计降级为 0 条并记 `blocked`，不绕过。
- **单独调试（可选）**：`run_bidding.py` 保留为独立入口，只跑招标不碰标的库，供排查用；日常不需要它。

### 9.5 运行方式

```bash
cd server
# 手动一次性跑两者（统一入口：标的+招标一次跑完，招标结果写 data/bidding_cache.json）
.venv\Scripts\python.exe run_daily.py            # 两者都采集 + 推送
.venv\Scripts\python.exe run_daily.py --no-push  # 两者都采集，不推送（验证推荐用）
# 单独调试
.venv\Scripts\python.exe run_daily.py --only-listings  # 只跑标的（scheduler 标的 job 用）
.venv\Scripts\python.exe run_bidding.py --stats        # 只看招标统计

# 定时（只需拉起这一个进程，内部两个 job 同一时刻 07:30 并发：标的 + 招标）
.venv\Scripts\python.exe scheduler.py

# 启动 API 服务（标的/招标接口都在这里）
.venv\Scripts\python.exe -m uvicorn api.main:app --host 0.0.0.0 --port 8000
# 后台：http://localhost:8000/admin  →「招标信息」Tab
# App 接口：/api/bidding/notices?domain=工业物联网&days=30
```

### 9.6 验证记录

- 服务端：招标表 CRUD、去重、领域筛选、统计、5 个 API 路由全部通过（OpenAPI 可见）；临时测试数据已清理。
- Android：`gradlew :app:compileDebugKotlin` **BUILD SUCCESSFUL**（仅有一条既有的 Theme.kt deprecated 警告，与本次无关）。
- 采集：`run_bidding.py` 实跑一轮——华安基金抓到 60 条真实公告并写缓存；ccgp 命中「频繁访问」限流页，按合规设计返回 0 条、记为 `blocked`，未绕过。
- HTTP 端到端：启动 uvicorn 后 `curl` 验证 `/admin` 页面含「招标信息」Tab、`/api/admin/bidding/stats` 返回 60 条、`/api/bidding/notices?domain=软件` 返回真实条目。

> **后台看不到 Tab / 数据怎么办**：① 代码改过必须**重启 uvicorn**（HTML 在启动时加载），旧进程看不到新 Tab；② 浏览器 `Ctrl+F5` 强刷清缓存；③ 确认访问的是本机 `http://localhost:8000/admin` 而非旧端口；④ 数据是"已采集"结果，首次需先跑一次 `run_daily.py`（统一入口已包含招标采集）。
