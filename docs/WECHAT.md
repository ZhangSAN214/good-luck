# 微信通道：成员主动找你时推到微信，你在微信里回她

2026-12-05 你定：想要一个像 Dot 那样会记事、会主动找你的伴侣，主动消息走微信，并且联动圆桌。
圆桌的成员本来就有长期记忆（[BRAIN.md](BRAIN.md)、`core/memory.py`）和「主动找你」（`core/member/reach.py`），
缺的只是微信这一环。这个通道补上它：

- **推**：成员在私聊里主动找你、睡醒回你、回你从微信发的话时，消息推到你的微信，开头带名字（「克劳德：……」）。
- **收**：你在微信里直接回，就进最后找你的那位的私聊，她照常回你（再推回微信）。开头写「@名字」换人，
  发「成员」或「帮助」看现在能找谁。
- **不重复**：你 10 分钟内刚在圆桌网页上说过话，她在网页上回你就不往微信推（`web_quiet_minutes`）。
- **不刷屏**：只推半小时以内的消息（`backlog_minutes`）；第一次打开通道从那一刻开始，不补旧消息。
- **不猜**：你上次回话之后有两位以上找过你、这句又没写「@名字」时，先问你回给谁（不调用模型）。
- **锁屏不露正文**：`preview: name_only` 时只推「克劳德发来一条新消息」，正文回圆桌看。
- 群聊、成员之间的私聊、朋友圈都不推。只发给你一个人，只收你一个人发的。

## 你定的（2026-12-05）

- 想要一个像 Dot 那样会记事、会主动找你的伴侣，主动消息走微信，联动圆桌（不另做伴侣，用圆桌现有成员）。
- 微信通道是「不推送」「记录只存本地」两条原则的例外（CHAT.md、CLAUDE.md §5.1 已注明）：默认关，你自己打开；
  记录仍只存本地，经过腾讯的只有推到微信的那几句和你在微信里回的话。
- 官方 ClawBot 插件你的微信还没灰度到，先走企业微信；以后到了再换。
- 颗粒度按圆桌惯例拆阶段（和 ChatGPT、Grok 小组讨论后定）：wechat-1 通道本身，wechat-2 网页开关与自检。
  暂停时回调验证照常通过、收到的话不交给成员；网页上不填密钥。

代码：`core/wechat/`（`crypto` 加解密、`wecom` 企业微信、`relay` 转发规则、`bridge` 总开关），
服务 `service.py` 的 `wechat_*`，接口 `api/routes/chat.py`（`/wechat/callback`、`/api/wechat`），配置 `roundtable.yaml` 的 `wechat`。

## 走哪条路

| 方式 | 现在能不能用 | 说明 |
|---|---|---|
| 微信官方 ClawBot 插件 | ❌ 你的微信还没灰度到 | 个人微信原生，以后到了就在 `core/wechat/bridge.py` 的 `TRANSPORTS` 加一种，配置改 `transport` |
| 企业微信「智能机器人」 | ❌ | 企业微信的「微信插件」不支持智能机器人，个人微信里看不到它的消息 |
| **企业微信自建应用 + 微信插件**（现在用的） | ✅ | 免费、不用认证；消息出现在你微信的「企业微信」会话里，能直接回 |

自建应用要一个**公网能访问的回调地址**（你在微信里回的话由企业微信转过来）。不需要域名、不需要备案：
用服务器 IP 填 `http://IP:8000/wechat/callback` 就能通过验证，通过后才能设「企业可信 IP」，设了才能发消息。

## 第一次设置（约 30～40 分钟；先按 [SERVER.md](SERVER.md) 把圆桌装到服务器上）

**任何 Secret、Token、Key 只在服务器终端或企业微信后台里填，不要发到聊天里。**

### 1. 注册企业微信、创建应用（约 10 分钟，电脑浏览器）

1. 打开 <https://work.weixin.qq.com/> →「立即注册」，用你自己的微信扫码。企业名称随便填（如「圆桌」），不用认证。
2. 登录管理后台 →「应用管理」→「自建」→「创建应用」：名字填「圆桌」，可见范围选你自己。
3. 应用详情页记下 **AgentId**；点 Secret 旁边的「查看」，Secret 会发到你的企业微信手机端，记下来。
4. 「我的企业」页面最下面记下 **企业 ID**。
5. 「通讯录」里点你自己，记下 **账号**（形如 `FanYiChen`，不是名字）。

### 2. 微信插件：让消息进你的个人微信（约 2 分钟）

「我的企业」→「微信插件」→ 用微信扫最下面的二维码关注。
同页勾选「允许成员在微信插件中接收和回复聊天消息」（不勾的话微信里只能看、不能回）。

### 3. 服务器：开回调端口、填 key（约 10 分钟，服务器终端 root）

```bash
ufw allow 8000/tcp                      # 回调要从公网进来；除了 /wechat/callback，公网来的请求照样一律 403
nano /opt/roundtable/.env               # 填下面四行（Token 和 Key 下一步在企业微信后台随机生成）
```

```
WECOM_CORP_ID=企业ID
WECOM_APP_SECRET=应用Secret
WECOM_CALLBACK_TOKEN=下一步生成的Token
WECOM_CALLBACK_AES_KEY=下一步生成的EncodingAESKey
```

阿里云控制台 → 轻量应用服务器 → 你的服务器 →「防火墙」→「添加规则」：TCP 8000。

再建本机设置 `/opt/roundtable/config/roundtable.local.yaml`（不进 git，`git pull` 不会冲掉）：

```yaml
wechat:
  enabled: true
  agent_id: 1000002     # 换成你的 AgentId
  to_user: FanYiChen    # 换成你的账号
```

```bash
chown roundtable:roundtable /opt/roundtable/config/roundtable.local.yaml
systemctl restart roundtable
```

### 4. 企业微信后台：设回调地址和可信 IP（约 5 分钟）

1. 应用详情页 →「接收消息」→「设置 API 接收」：
   - URL：`http://你的服务器公网IP:8000/wechat/callback`
   - Token、EncodingAESKey：各点「随机获取」，**先把这两个值填进服务器的 `.env`、`systemctl restart roundtable`**，再回来点「保存」。
   - 保存成功 = 回调通了。失败看下面「出问题」。
2. 同一页最下面「企业可信 IP」：填服务器公网 IP（就是上面那个），保存。

### 5. 试一下

在微信的「企业微信」会话里找到「圆桌」，发「成员」，应该马上回你一句能找谁。
再发「@克劳德 在吗」（换成你成员的名字），她回你的话会推到微信。

在电脑或手机上打开圆桌网页 →「设置」→ 常用工具里的「微信」，能看到通道状态：正常 / 暂停 / 没设完 / 出问题，
缺哪些 `.env` 变量和设置项（只显示名字）、最近一次推送和收到的时间、最近出错，还能**暂停 / 恢复**（立刻生效，不用重启）。
`roundtable doctor` 和网页「出问题点这里」也会查微信通道（没开就不查）。

## 设置项（`roundtable.yaml` 的 `wechat`，本机改写在 `roundtable.local.yaml`）

| 项 | 默认 | 说明 |
|---|---|---|
| `enabled` | false | 总开关 |
| `agent_id` / `to_user` | 0 / 空 | 应用的 AgentId、你的账号；没填时不发 |
| `poll_seconds` | 5 | 多久看一次有没有要推的 |
| `web_quiet_minutes` | 10 | 你这么久以内在网页上说过话，网页上的回话就不推 |
| `backlog_minutes` | 30 | 只推这么久以内的消息 |
| `max_chars` | 600 | 一条最多几个字，长的切成几条 |
| `max_failures` | 3 | 同一条连续发不出去几次就跳过（之后的照常推） |

花钱：通道本身不调模型、不花钱。成员回你的话照常算聊天预算（和在网页上聊一样）；主动找你的次数还是 `chat.engine.reach` 管（每天有上限）。

## 安全

- 公网只能访问 `/wechat/callback` 这**一个路径**的 GET / POST（`api/common.py` 的 `LanGate`）；
  网页、接口、状态页从公网来照样 403，Tailscale 和登录规则不变。
- 回调处理先验企业微信的签名（Token）、时间戳（5 分钟内），再用 EncodingAESKey 解密、核对企业 ID，
  任何一样不对都 403；带 DTD 的 XML、超过 64 KB 的请求直接拒绝；同一条消息重发只收一次。
- 只认 `to_user` 发的消息，别人就算进了你的企业、给应用发消息也不理。
- 四个 key 只在 `.env`，包成 `Secret`；只有 `core/wechat/wecom.py` 取原值（架构测试登记过），错误信息脱敏。
- 消息经过腾讯的企业微信服务器（推给你的成员原话、你回的话）。聊天记录和记忆仍只存在你自己的服务器上。

## 代码

| 位置 | 内容 |
|---|---|
| `core/wechat/crypto.py` | 企业微信回调的签名与 AES 加解密（官方 WXBizMsgCrypt 算法），纯函数 |
| `core/wechat/wecom.py` | 企业微信自建应用：换 access_token（缓存、过期换新）、发应用消息、验回调 URL、解回调；只有它取 key 原值 |
| `core/wechat/relay.py` | 推哪些私聊消息（网页刚聊过不推、只推半小时内、名字开头、切段、只推名字模式）、微信里的话交给谁（@ 换人、多人时先问）；状态在 `app_settings` 的 `wechat:cursor` / `wechat:state` |
| `core/wechat/bridge.py` | 总开关：后台一轮推送、回调只认你本人、去重、非文字回提示；`TRANSPORTS` 登记接法（以后加 ClawBot） |
| `core/service.py` 的 `wechat_*`、`services/chat.py` 的 `chat_post(via=)` | 后台循环、回调交给成员（私聊消息 meta 记 `via: wechat`） |
| `api/routes/chat.py`、`api/common.py` 的 `LanGate` | `/wechat/callback`（公网唯一放行的路径）、`/api/wechat` 状态 |
| `config/sections/chat.py` 的 `WeChatRules` | 设置项 |
| `web/js/wechat.js`、`PUT /api/wechat` | 「微信」卡片：状态、缺的设置、最近推送 / 收到、暂停 / 恢复（`app_settings` 的 `wechat:paused`） |
| `core/firstaid.py` 的 `check_wechat` | doctor / 出问题点这里的微信检查：没设完、回调连续验不过（Token / Key 换了）、发不出去、暂停 |

## 已知不足

- 走的是企业微信：消息在你微信的「企业微信」会话里，不是和成员一对一的聊天窗口；一个会话里靠名字开头和「@名字」区分是谁。
- 只收文字；图片、语音、文件回圆桌发。推过去的图片和表情只显示一句占位。
- 要对公网开 8000 端口给回调用（应用内只放行一个路径并验签名）。没有专门的限流；想再加一层，可以让 ufw 只放行企业微信的回调 IP 段（企业微信「获取回调 IP」接口给的列表，会变）。
- 改 `enabled`、`agent_id`、`to_user` 要重启服务；Token / EncodingAESKey 在后台换了，`.env` 要跟着改并重启，否则回调一直验不过。
- 推送失败连续 `max_failures` 次就跳过那条（不补发）；服务停机期间的消息超过 `backlog_minutes` 也不补。
- 官方 ClawBot 还没接。

## 出问题

| 现象 | 原因 / 办法 |
|---|---|
| 后台保存回调地址提示「请求 URL 失败」 | 8000 端口没开（ufw 和阿里云防火墙两处都要）；`.env` 的 Token / Key 和后台不一致，或改完没重启；`wechat.enabled` 没开 |
| `/api/wechat` 的 `last_error` 是 60020 | 「企业可信 IP」没填服务器 IP |
| 微信里收到了但回不了 | 「微信插件」那页没勾「允许成员在微信插件中接收和回复聊天消息」 |
| 成员回了但没推到微信 | 你 10 分钟内在网页上说过话（看 `web_quiet_minutes`）；或者回话离现在超过 `backlog_minutes` |
| 「微信」卡片显示「回调连续验不过」 | 企业微信后台的 Token / EncodingAESKey 和 `.env` 不一致（多半是后台点了重新获取）：对齐后重启 |
| 发「@名字」没反应 | 那位成员现在不可用（没有可用的模型渠道），会当成普通话交给最后那位 |
