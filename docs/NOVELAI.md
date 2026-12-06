# 用自己的 NovelAI 订阅画朋友圈配图

圆桌可以把成员的朋友圈配图交给 NovelAI 画：用你已有的 NovelAI 订阅，**不花 API 的钱**。默认关着。
和本地 ComfyUI 的区别：不占你电脑的显卡，圆桌跑在服务器上也能用。

## 你定的 / 现状

- 2026-12-06：你有 NovelAI 订阅，想让成员用它出图。先接成一个出图渠道，默认关，你填了 key 再开。
- **还没用真实账号测过**（请求格式按 NovelAI 网页端 V4.5 的写法和社区 SDK 写的）。第一次打开后先按下面「试一张」验证。

## 它怎么工作

- 渠道 `novelai`（`config/models.yaml`）：地址 `https://image.novelai.net`，key 读 `.env` 的 `NOVELAI_API_KEY`。
- 模型 `novelai-image`：不上桌、节电档、每张记 0 元、默认 `enabled: false`。吃**标签式提示词**（`image_prompt: tags`），
  朋友圈配图走它时用 `prompts/moment_photo_tags`（和 ComfyUI 同一份）。
- 每张记 0 元，所以出图顺序里它排在付费模型前面、本地 ComfyUI 后面（「余额与用量 → 出图先用谁」里能看到、能关、能排）。
  画失败（key 不对、点数不够、NovelAI 限流）时自动换下一个绘图模型。
- **点数（Anlas）**：Opus 订阅在 1024×1024 以内、28 步以内、一次一张时不扣点数；其他订阅每张都扣点数。
  圆桌的账本只记美元，记不了点数。为了不误扣，`free_only: true`（默认）时超出这个范围的请求**直接拒绝、不发出去**。
  不是 Opus 的话，每张约扣十几到二十点，自己留意 NovelAI 网页上的余额。

## 打开（约 5 分钟）

1. 拿 key：NovelAI 网页 → 右上角齿轮「User Settings」→「Account」→「Get Persistent API Token」，复制（`pst-` 开头）。
   **不要发到聊天里**，只填进 `.env`。
2. 填进跑圆桌那台机器的 `.env`（服务器上是 `/opt/roundtable/.env`）：

   ```
   NOVELAI_API_KEY=你复制的那串
   ```

3. 在 `config/models.local.yaml`（没有就新建）里打开模型：

   ```yaml
   model_switches:
     novelai-image: true
   ```

4. 重启圆桌（服务器：`systemctl restart roundtable`）。`roundtable models` 里能看到 `novelai-image` 可用。

## 试一张

```bash
roundtable ask --mode discussion --media image '1girl, white hair, cat ears, cafe, window light, phone photo'
```

或者在「余额与用量 → 出图先用谁」里把它排第一，等成员发一条带图的朋友圈。出不来时看 `roundtable doctor`
和那一行的「上次跳过原因」：

| 看到 | 原因 |
|---|---|
| key 无效（401） | key 填错或过期，重新拿一个 |
| 额度用完（402） | 订阅过期，或点数不够 |
| 限流（429） | NovelAI 同一账号同时只能画一张（网页上正在画时也算），歇一会儿自动再试 |
| 超出了不扣点数的范围 | 尺寸或步数改大了；要画就把 `free_only` 关掉（会扣点数） |
| 返回里没有图片 / 请求有问题（400） | NovelAI 改了接口：见下面「接口变了」 |

## 设置项（`models.yaml` 里 `novelai-image` 的 `params`，本机改写在 `models.local.yaml` 的 `model_params`）

| 项 | 默认 | 说明 |
|---|---|---|
| `width` / `height` | 832 / 1216 | 竖版，像手机照片 |
| `steps` / `scale` / `sampler` | 28 / 5.0 / k_euler_ancestral | 步数、提示词相关度、采样器 |
| `negative` | 一串常用负向标签 | 提示词里没写「negative:」行时用它 |
| `free_only` | true | 超出不扣点数范围的不发 |
| `free_max_pixels` / `free_max_steps` | 1048576 / 28 | 不扣点数的范围（NovelAI 改规则时改这里） |
| `body` | 不填 | 整个替换请求体模板（见下） |

换模型：改路由的 `model`（现在是 `nai-diffusion-4-5-full`；NovelAI 出了新模型，把名字换成新的）。

## 接口变了

请求体模板默认写在 `core/providers/novelai.py` 的 `DEFAULT_BODY`。新模型要别的字段、或者老字段改名时，
不用改代码：在 `params` 里写 `body`，把整个请求体照新的写一遍，会变的地方用占位符
`{{model}}`、`{{prompt}}`、`{{negative}}`、`{{seed}}`、`{{width}}`、`{{height}}`、`{{steps}}`、`{{scale}}`、`{{sampler}}`。

## 代码在哪

| 文件 | 做什么 |
|---|---|
| `core/providers/novelai.py` | 适配器：拆正负向、填模板、发请求、从返回的 zip 里取图；`free_only` 拦截；错误脱敏 |
| `config/models.yaml` | 渠道 `novelai`、模型 `novelai-image` |
| `tests/core/providers/test_novelai.py` | 假 HTTP 测试 |

## 已知不足

- 没用真实账号测过。
- 不支持参考图（NovelAI 的角色参考 / 氛围迁移没接）：人物长相只靠形象卡的英文 `look_tags`，会比带参考图的渠道更容易画得不像。
  表情包不走它（表情包要参考图，也没有标签版提示词）。
- 点数不进圆桌的账本和月上限。
- 用第三方程序调 NovelAI 的接口要遵守 NovelAI 的服务条款；圆桌只在成员要配图时一张一张地画，不批量刷。
