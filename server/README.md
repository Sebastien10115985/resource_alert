# 服务端（M1 骨架）

## 目录结构
```
server/
├── config.yaml          # 所有阈值/开关/推送密钥占位（改配置不改代码）
├── requirements.txt
├── common.py            # 统一 Schema(Listing)、数值解析、配置加载
├── run_daily.py         # 采集入口：默认标的+招标一次跑完；--only-listings 只跑标的（供 scheduler）
├── run_bidding.py       # 招标采集（供 run_daily 复用；也可单独调试，--stats 看统计）
├── bidding_cache.py     # 招标结果文件缓存 data/bidding_cache.json（DB 空时 API 兜底）
├── scheduler.py         # APScheduler 常驻：一个进程两个 job 同时 07:30 并发（标的 + 招标）
├── collectors/          # 采集器：land_market / mining / ejy / ggzy / rmfysszc / property_exchanges(5家+cspea全国门户) / property_exchanges2(福建/青岛/天津/沈阳) + filter + scheduler
├── pipeline/            # classifier / scorer(旧) / value_scorer(v2) / selector / notifier
├── db/store.py          # SQLite 存储 + 变更检测 + 旧库迁移
├── rescore.py           # 用当前算法重算全库分数并回写（不重新采集）
├── api/main.py          # FastAPI，供 App 拉取
├── api/admin.py         # 后台数据查看页（/admin）+ 只读 API
└── data/listings.db     # 运行后生成
```

## 虚拟环境（重要：本机已有多个 Python 项目）

本项目依赖**只装在 `server/.venv` 里**，不污染系统 Python，也不影响你其他项目。
当前 `.venv` 基于本机 Python **3.11.6** 创建（`C:\Users\lvhe\AppData\Local\Programs\Python\Python311\python.exe`）。

首次创建（若 `.venv` 已存在可跳过）：

```bash
cd server
"/c/Users/lvhe/AppData/Local/Programs/Python/Python311/python.exe" -m venv .venv
./.venv/Scripts/python.exe -m pip install -r requirements.txt
```

日常使用两种方式，任选其一：

**方式 A — 先激活（推荐交互调试）**

- **PowerShell（你的默认终端）**：先 `cd` 到 `server`，再执行 `.ps1`
  ```powershell
  cd C:\kwg\resource_alert\server
  .\.venv\Scripts\Activate.ps1
  python --version     # 应显示 3.11.6
  ```
  > 注意：PowerShell 里**不要**执行 `activate.bat`——那是 CMD 用的，会报「无法加载模块 venv」。

- **Git Bash**：
  ```bash
  cd /c/kwg/resource_alert/server
  source .venv/Scripts/activate
  ```

- **CMD**：
  ```bat
  cd C:\kwg\resource_alert\server
  .venv\Scripts\activate.bat
  ```

**方式 B — 不激活，直接调 venv 里的解释器（推荐脚本/定时任务）**
```bash
cd server
./.venv/Scripts/python.exe run_daily.py --dry --no-push
```

## 快速开始（已激活 venv 后）

```bash
cd server

# 1) 只重算优选（不采集、不推送）——用已有数据直接验证流程
python run_daily.py --dry --no-push

# 2) 完整采集一次（约 1-3 分钟，含详情页），不推送
#    统一入口：一次同时跑「标的更新」+「招标信息采集」，两者数据独立互不干扰
python run_daily.py --no-push

# 3) 启动 API（另开一个终端，同样先激活 venv）
python -m uvicorn api.main:app --port 8000
# 浏览器打开 http://localhost:8000/docs 看接口
# 浏览器打开 http://localhost:8000/admin 看人类可读的数据后台
```

> 不激活 venv 时，把所有 `python` 换成 `.venv/Scripts/python.exe` 即可。

## 后台数据查看页（/admin）

API 服务启动后，浏览器访问 **http://localhost:8000/admin** ，后台维护人员可直接以表格方式查阅采集数据，无需懂 JSON：

- **总览**：标的总数、B/C/BC 分类数、变更数、最近优选日期；来源分布和评分分布条形图
- **标的库**：按标题/卖方/ID 搜索，按来源、分类、最低评分筛选，按评分/时间/价格排序，20 条/页翻页
- **每日优选**：按日期和 B/C 分类查看 Top-N，含排名、评分、评分理由
- **变更记录**：价格/截止时间/状态变动历史
- **详情弹窗**：全字段查看、评分理由标签、原网页链接

该页面是**只读**的，不影响 App 使用的接口；配套 API 前缀为 `/api/admin/`（overview / listings / recommendations / changes）。

## 评分算法 v2（性价比 / 风险）

`config.yaml` 的 `value_scoring.enabled: true` 时启用 v2，把五个维度**融合成单一 score**（0-100，越高越好）：

| 维度 | 含义 | 低分条件 |
|---|---|---|
| `value` 性价比 | 挂牌价 / 市场基准 | 明显超市场价值 |
| `title` 权属清晰 | 证照、出让线索 | 无证、划拨、权属不清 |
| `risk` 安全度 | 抵押查封/债务/治理义务 | 风险线索多、二次挂牌、瑕疵 |
| `seller` 挂牌方 | 政府/国资 > 产权机构 > 企业 | 卖方不可靠 |
| `time` 时效 | 剩余挂牌时间 | 已截止、不足 3 天 |

**市场价基准**：评估价优先 → 同类城市单价中位数兜底 → 同类单价中位数 → 都没有则给中性分 50 并标注「无基准」，不虚高。

**不同类型走不同算法**：`value_scoring.profiles` 按 `asset_type`（房产/土地/矿业权/二手车/股权/债权…）配置各自的权重、风险关键词、权属关键词。矿业权无价格，权重偏向权属(0.30)和安全(0.38)；二手车/设备偏性价比(0.42)。

**重算分数**（改完配置或首次升级后）：
```bash
python rescore.py --limit 5   # 抽查前 5 条明细，调参用
python rescore.py             # 全量重算 + 回写 + 重排当日推荐
```

> 当前库 1454 条已全部重算为 v2，均分 61.5。因为多数标的缺价格/评估价，性价比只能给中性分——这是数据现实，接入更多带评估价的源后会改善。旧的 B/C 评分仍在 `pipeline/scorer.py`，把 `value_scoring.enabled` 设为 false 即可回退。

## 分类：B / C / BC 双推

`pipeline/classifier.py` 按资产类型 + 金额判定三类（阈值 `filter.bc_threshold_wan` 默认 300 万，可调）：

| 分类 | 含义 | 判定 |
|---|---|---|
| **B** | 企业类 | 土地/矿业权/股权/债权；或房产 ≥300万 / 商业用途；或招租大额 |
| **C** | 个人类 | 二手车/二手设备/闲置资产；或普通房产 <300万；或小额招租 |
| **BC** | 双推 | 原本属 B 的大宗资产，**挂牌价有效且 ≤300万** → 企业和个人两个 Tab 都推荐 |

无价格的标的不降级为 BC（避免矿业权等无量价标的误推给个人）。BC 标的在 `recommendations` 表按 B、C 各存一条，`listings.category` 保留 `BC`，评分沿用企业的权重。改完分类规则后跑 `python rescore.py` 重算即可。

## 采集分组调度（反爬站点低频轮询）

`run_daily.py` 通过 `collectors/scheduler.py` 把数据源分两组抓取，节奏由 `config.yaml sources.<name>` 控制：

| 分组 | 配置 | 抓取节奏 |
|---|---|---|
| `open`（免爬） | `group: open` | 按注册顺序连续抓，站点间不额外等待；采集器内部仍按 `request_interval_sec` 礼貌间隔 |
| `throttled`（反爬/限流） | `group: throttled` + `cooldown_sec` + `max_attempts` | round-robin：每个站点抓一次就换下一个；**同一站点两次任务间隔 ≥ cooldown_sec**（默认 120 秒）；失败也计入冷却，最多重试 `max_attempts` 次 |

当前分组：`land_market` / `mining` / `ejy` / `rmfysszc` / `wuhan_ovupre` / `qinghai_cqjy` / `guizhou_cqjy` / `shenzhen_sotcbb` / `xiamen_cqjy` / `cspea_national` / `fujian_cqjy` / `qingdao_cqjy` / `tianjin_cqjy` / `shenyang_cqjy` 为 open（实测无反爬）；`ggzy` 为 throttled。

**省级交易所（property_exchanges2.py）**：福建首页栏目表格 + 静态详情页补价；青岛 `/api/dpm/web/pro/{sys}/home`（source 走路径前缀，`proPrice` 实为元）；天津 `trade.tpre.cn .../project-info` 8 业务系统；沈阳静态列表 `xmgg.htm`（详情 iframe 动态加载，仅入库标题类字段）。实测分别 40/175/233/49 条。

**cspea 全国门户**：`GET /list?c=C01..C06&s=A02,A03` 的 SSR 页面内嵌 `listData` JSON（项目编号/名称/底价万元/地区/披露期/来源交易所），详情页内嵌 `projectDetailData`（评估价/转让方/风险说明/源站链接）。列表每次返回最新 12 条且在两组缓存间轮换，`repeat: 3` 后 6 类合计去重约 65 条；`max_detail: 40` 控制详情请求量。一个源覆盖全国交易所，实测 40 条入库、33 条带评估价。

**rmfysszc（人民法院诉讼资产网）已接入**：列表走 `www1` 域 `POST /News/Handler.aspx`（`www` 主域同一接口返回错误页），返回 JSON 含标题/法院/发布日期/详情链接；详情页 `www` 域静态 `.shtml` 可直连，提取起拍价/评估价/保证金/面积/权证号，金额做了空格与"万元"归一化。只保留 `fresh_days`（默认 7 天）内的公告做每日增量，配置见 `sources.rmfysszc`。实测每轮抓 60 条（3 页），有评估价的标的值得关注（折扣 0.55~0.8 能拉开性价比分）。

**第二批产权交易机构（property_exchanges.py）已接入**：武汉光谷（`GET /index/new_getxxmm.html`）、深圳联交所（`POST /api/v1/sotcbb/local/project/list`）、厦门产权（`POST /cms/article/query` + 分类树）、青海产权（GBK `/item.do` 列表）、贵州阳光（`/project/` 静态列表），实测共 201 条入库。内蒙古/新疆/黑龙江等在 `*.ejy365.com` 子站上，由 `ejy` 源覆盖不重复接。甘肃 `gscq.com.cn` 返回 403、大连/河南 zbxsoft 接口缺公开 `source` 参数，均保持人工查看不绕过。配置见 `sources.wuhan_ovupre` 等 5 节。

**ggzy 现状**：列表接口 `getTradList` 有验证码（code 829）+ 限流（code 800），直连返回 404/风控页，**不硬闯、不绕验证码**——采集器探测到风控就优雅降级返回 0 条并记录 `blocked` 原因，调度器冷却 2 分钟后重试。详情页是静态 HTML 可直连，作为后续扩展入口。

**阿里拍卖（sf/susong.taobao.com）未接入**：实测走 mtop 网关 + token 签名（`FAIL_SYS_TOKEN_EMPTY`），未登录拿不到数据；按合规原则不做签名伪造。虽有免费官方 API（`taobao.auction.gov.*`），但当前开放平台类目不含"司法拍卖"，个人开发者申请不到权限。适合人工查或未来用带登录态的浏览器渲染方案。

调度器支持注入 `now_fn`/`sleep_fn`，单元测试用假时钟验证过轮询顺序和 2 分钟冷却，无需真等。

## 已成交标的不入库

出让结果公示、成交公示、中标结果等**已成交**信息对"发现机会"无价值，系统在三层过滤：

1. **采集源头**：mining 只采 `kyqcrgg/`（出让公告）和 `zrgs/`（转让公示），不采 `jggs/`（出让结果）；land_market 不采"交易结果公示"端点。
2. **采集器出口**：各采集器返回前统一过 `collectors/filter.py`，按标题关键词剔除结果类。
3. **存储兜底**：`Store.upsert_listing()` 对已成交标的直接拒写，防止其他来源/旧数据混入。

判定规则集中在 `collectors/filter.py` 的 `RESULT_PATTERNS` / `RESULT_URL_PATTERNS`，发现新的结果公示话术往里加即可。存量数据在切换时已清理（删除 109 条已成交及其变更记录）。

## 推送配置（可选）
当前 `push.enabled: true`。要启用，二选一：
- 在 `config.yaml` 的 `channels` 填 Webhook/sendkey；**或**
- 用环境变量（推荐，避免密钥入库）：
  - `WECOM_BOT_WEBHOOK`（企业微信机器人）
  - `DINGTALK_BOT_WEBHOOK`（钉钉机器人）
  - `SERVERCHAN_KEY`（Server酱）
然后设 `push.enabled: true`。

### 方案 A：Server酱 Turbo 转发到钉钉群（推荐，代码已就绪）
代码发的是 Turbo 格式 `POST https://sctapi.ftqq.com/{SENDKEY}.send`（`title` + `desp`），
消息落到哪个终端由 **Server酱后台的通道配置**决定，程序侧不用改。

1. **建钉钉机器人**：钉钉群 → 群设置 → 智能群助手 → 添加机器人 → 自定义，
   拿到 Webhook（`https://oapi.dingtalk.com/robot/send?access_token=xxx`）。
   安全设置二选一：
   - 加签：记下 `SEC` 开头的 secret（Server酱后台会代为签名）；
   - 自定义关键词：填 `资源` 或 `优选`（本系统推送标题为「每日资源优选 YYYY-MM-DD」，含这两个词）。
2. **配 Server酱通道**：打开 https://sct.ftqq.com 微信扫码登录 →「SendKey」页复制 `SCT` 开头的 key
   → 进入「通道配置」→ 选「钉钉群机器人」→ 粘贴 Webhook（加签模式再填 secret）→ 保存 → 点「测试」确认群里收到。
3. **接入系统**：设环境变量 `SERVERCHAN_KEY=<SCT 开头的 key>`（注意是 `SERVERCHAN_KEY`，
   不是官方文档里的 `SERVERCHAN_SENDKEY`），并把 `push.enabled` 设为 `true`。
4. **验证**：`curl -X POST "https://sctapi.ftqq.com/$SERVERCHAN_KEY.send" -d "title=测试" -d "desp=推送已通"`；
   再跑一次 `python run_daily.py`，看钉钉群是否收到当日优选。

> 注意：Server酱 Turbo 免费版每天 5 条。本系统 `already_pushed` 按「日期+通道」去重，
> 每天每通道只推 1 条，额度够用。SCT / SC3 的 key 不通用，本代码只认 Turbo 的 `SCT` 开头 key。
>
> **Server酱后台「测试」按钮收不到钉钉消息？** 若钉钉机器人设了自定义关键词（如 `resource`），
> Server酱测试按钮发的是它自带文案、不含该词，会被钉钉拦截（errcode 310000），属正常现象，
> 不代表通道配错。用真实 API 发一条标题含该词的消息即可验证：`curl -X POST
> "https://sctapi.ftqq.com/$SERVERCHAN_KEY.send" -d "title=resource 测试" -d "desp=正文"`。
> 本系统推送标题已固定带 `resource`，自动推送不受影响。

### 方案 B：钉钉机器人直连（不经 Server酱，无条数限制，已实测打通）
把钉钉 Webhook 填进环境变量 `DINGTALK_BOT_WEBHOOK`，加签密钥填进 `DINGTALK_BOT_SECRET`，
设 `push.enabled: true` 即可直推 markdown 到群。**代码已内建加签**（`_dingtalk_signed_url` 做
HMAC-SHA256 + Base64 + URL 编码，拼 `timestamp`/`sign`），无需自己改造。未加签时 `DINGTALK_BOT_SECRET` 留空。

> **关键词坑**：若建机器人时安全设置选了「自定义关键词」（如 `resource`），
> 推送正文必须包含该词才能发出去，否则钉钉返回 `errcode 310000 关键词不匹配`。
> `build_daily_markdown` 的标题已固定带小写 `resource`，普通关键词场景无需改动；
> 若你设的是别的词，把它加进标题即可。只勾「加签」则无此限制。
> `_post_json` 会读响应体的 `errcode`，HTTP 200 但业务失败也会记为推送失败。

### 方案 C：多客户订阅（后台可视化配置，推荐运营使用）

上面的环境变量是**所有者全局通道**。要给多个客户各自推送，不用改代码、不用改配置，在
`http://127.0.0.1:8000/admin` 的「推送客户」页新增即可。数据存 `data/listings.db` 的
`subscribers` 表（已在 `.gitignore`，不会进 Git）。

- 每个客户独立配置：`name / channel(dingtalk|wecom|serverchan) / webhook / secret / categories(B,C) / keyword / enabled`。
- **独立去重**：数据库中 `push_log.channel` 记为 `sub:<id>`，与全局通道互不干扰，
  每个客户每天最多收 1 条；某客户失败不影响其他客户。
- **分类过滤**：`categories=B` 只收企业类（含 BC 双推），`C` 只收个人类，`B,C` 全收。
- **密钥安全**：列表 API 只返回脱敏串；编辑时 Webhook/密钥留空表示保留原值，不会明文回显。
- **测试**：点「测试」立即发一条含关键词（`resource`）的测试消息，不受当日去重限制，
  用 response 的 `ok` 判断是否到达；若返回 false，看服务端日志里的 `errcode`（常见为签名或关键词不匹配）。

客户接入步骤：客户在自己的钉钉群建自定义机器人（安全设置勾「加签」，关键词填 `resource`）
→ 拿到 Webhook 和 `SEC` 开头的 secret → 你在后台「+ 新增客户」填入 → 点「测试」确认群里收到。
`run_daily.py` 每次执行都会读取启用中的订阅者一并推送，**不限于 07:30**；07:30 只是定时器的触发时间。

> 安全提醒：Webhook URL 本身就是凭证，泄露即可向群里推消息。后台 `/admin` 目前无鉴权，
> 仅限本机/内网使用；公网部署前需加访问口令或 IP 白名单。

对应回归测试：`python -m unittest tests.test_subscribers -v`（覆盖 CRUD、分类过滤、独立去重、测试消息关键词）。

### 方案 D：客户在手机 App 自助配置（配置码绑定，公网可用）

客户不必把 Webhook/SEC 发给你，也不必你来代填——后台给每个客户发一个**配置码**，
客户在 App「我的 → 推送设置」输入即可自己绑定、修改、测试、暂停。

**运营流程**
1. 后台「推送客户」→「+ 新增客户」，只填客户名称和备注，Webhook 留空 → 保存后系统会生成配置码（`RA-` 开头）。
2. 点表格里配置码即可复制，发给客户（钉钉私聊/邮件均可）。
3. 客户在 App 输入配置码 → 验证通过后填自己的 Webhook 与加签 SEC → 保存 → 点「测试推送」确认群里收到。
4. 客户只能读写**自己那一条**订阅，看不到也改不了别人；配置码泄露时可后台点「换码」作废旧码。

**客户专属 API**（`api/portal.py`，配置码走 `X-Config-Code` 请求头，不进 URL 日志）

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/api/portal/me` | 查自己的脱敏配置 |
| PUT | `/api/portal/me` | 改自己的配置，webhook/secret 留空=保留原值 |
| POST | `/api/portal/test` | 发一条测试消息 |
| DELETE | `/api/portal/me` | 解绑（清空凭证并停用，保留配置码可重绑） |

**密钥落点与加密**
- Webhook/SEC 最终存在服务端 `data/listings.db`（已 gitignore），App 不留存明文密钥。
- App 端配置码用 **Android Keystore AES-GCM** 加密后存 SharedPreferences（见 `SecureStore.kt`），
  密钥材料不导出；`allowBackup=false` 且排除该 pref 文件，防备份导出。

**公网部署必须 HTTPS**（当前 App 已默认禁明文 HTTP，仅 10.0.2.2/127.0.0.1/localhost 调试放行）
- 用 Caddy/Nginx 反代 Uvicorn 并配证书，例如 Caddy：
  ```
  api.example.com {
      reverse_proxy 127.0.0.1:8000
  }
  ```
- App 的 `local.properties` 里 `api.base.url=https://api.example.com` 指向域名；
  不要用公网裸 IP + HTTP，否则配置码和密钥会被中间人嗅探。
- 后台 `/admin` 与 `/api/admin/*` 目前无鉴权，**公网暴露前必须加口令或 IP 白名单**，
  否则任何人都能改所有客户配置。客户侧 `/api/portal/*` 只用配置码隔离，不涉及后台数据。

## 定时任务落地（注意用 venv 的解释器）

标的库与招标信息是两套独立数据，定时采集有两种落地方式：

- **方式 A — 一个常驻进程（推荐，最省事）**：只需拉起 `scheduler.py` 一个进程，它内部两个 job 在 **07:30 同一时刻并发触发**，各占一个 worker 线程、各起独立进程并行跑，互不阻塞：
  - 07:30 标的库：`run_daily.py --only-listings`（只跑标的，跳过招标段）
  - 07:30 招标：`run_bidding.py`（独立采招标 + 写缓存）
  - 关闭时 `Ctrl+C` 会 `shutdown(wait=True)` 等两个采集跑完再退出。
  ```
  cd C:\kwg\resource_alert\server && .venv\Scripts\python.exe scheduler.py
  ```
- **方式 B — 系统 cron / WorkBuddy 配两条命令**（无常驻进程时）：两条都设 07:30，系统会让它们并发跑（等价于方式 A 的线程池并发）：
  ```
  # 标的库（07:30）
  30 7 * * * cd /path/to/server && .venv/bin/python run_daily.py --only-listings >> data/cron.log 2>&1
  # 招标（07:30，与标的并发）
  30 7 * * * cd /path/to/server && .venv/bin/python run_bidding.py >> data/bidding_cron.log 2>&1
  ```
  WorkBuddy 同理建两条 07:30 的 recurring 自动化，命令同上。
- **手动一次性跑两者**：直接 `python run_daily.py`（不带 `--only-listings`），标的+招标一次跑完，适合临时补采。
- **启动 FastAPI 给 App 拉数据**：同样必须用 venv 的 python，否则会用到系统里另一套包版本。

## 与已验证脚本的关系
采集逻辑来自前两天的实测脚本（`collect_market_mnr.py`、`collect_ky.py`、`collect_ejy*.py`、`rank_ejy.py`），
本骨架把它们收敛为统一 Schema + 可复用 Adapter，字段/接口/评分规则保持一致。
老脚本仍在旧工作目录，可作为对照样本。
