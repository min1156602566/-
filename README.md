# 三月七 QQ 聊天机器人

![python](https://img.shields.io/badge/python-3.10%2B-blue)
![nonebot](https://img.shields.io/badge/nonebot-2.x-1f6feb)
![onebot](https://img.shields.io/badge/onebot-v11-6f42c1)
![tests](https://img.shields.io/badge/tests-146%20passed-brightgreen)

一个基于 [NoneBot2](https://nonebot.dev/) + OneBot v11 的 QQ 聊天机器人，人设是《崩坏：星穹铁道》的三月七。私聊直接聊天，群聊 @ 或用「三月七」开头即可搭话。

## 这是什么

这是一个把「角色扮演」当成工程问题来做的聊天机器人：目标是在 QQ 群里像一个真人一样自然地聊天，保留三月七的语气和个性，同时守住群聊礼仪与记忆边界。

核心思路是把拟人化拆成可测的几块，各自解耦、分别校验：

- **人设层**：提示词固定三月七的说话方式——短句、口语、自称切换（咱 / 本姑娘 / 我），禁止 Markdown、分点、总结和客服式客套。
- **发言决策层**：群聊默认沉默窥屏，只有被点名、聊到兴趣、或情绪例外时才开口；主动开口还有滑动窗口限流。
- **节奏层**：按输入长度计算「读消息」停顿和「打字」延迟，长回复拆成最多三条，条间随机间隔，模拟真人手速。
- **记忆层**：Member / Group / Self / Transient 四作用域严格隔离，亲近语气和私密信息不会泛化到别人。
- **校验层**：生成后过风格检查，太长、重复、对陌生人过度脆弱都会带反馈重写。

`march7th_core/` 与 NoneBot 框架解耦，纯 Python 逻辑可直接单测；`src/plugins/march7th/` 只做事件适配。想换角色、换框架，替换适配层即可。

## 亮点

- 沉默是默认行为，被点名才回，避免在群里刷屏
- 回复拆条 + 打字延迟，贴近真实聊天节奏
- 四作用域记忆带来源标注，跨群友信息不会冒认
- 分四层语料库（日常 / 情绪 / 剧情 / 长夜月），按输入动态注入
- 146 个单元与事件级测试，LLM 用桩替身，本地即可跑全量
- 任何 OpenAI 兼容接口都能接，DeepSeek、通义千问兼容模式或自建服务均可

## 功能

- 三月七人设陪聊，回复短、口语化，符合 QQ 聊天节奏
- 群聊默认沉默窥屏，被 @、被叫名字或话题命中兴趣时才开口
- 发完一条短句会按打字速度延迟，必要时拆成最多三条，模拟真人节奏
- 回复生成后做风格校验：太长、分点、总结、客服式祝福会被打回重写
- 记忆按 Member / Group / Self / Transient 四作用域隔离，亲近语气不泛化到陌生人
- 每个会话保留最近若干轮上下文，超出自动遗忘
- 发送「重置对话」清空当前会话记忆
- 戳一戳有反馈
- 全局冷却、输入清洗、回复长度限制，避免刷屏和上下文膨胀
- LLM 调用失败时给出符合人设的兜底回复，不把报错抛给用户

## 目录结构

```
bot.py                       # NoneBot 入口
march7th_core/               # 与框架解耦的核心逻辑
  config.py                  # 配置模型
  persona.py                 # 三月七人设提示词（含长夜月模式）
  corpus.py                  # 语料库：日常台词、状态语音、剧情设定、长夜月
  corpus_selector.py         # 按输入关键词与对话轮次挑选语料
  scenario.py                # 群聊模拟：设定、群成员、台词节拍与自检
  scopes.py                  # Member/Group/Self/Transient 四作用域记忆与关系层级
  decision.py                # 发言决策、风格校验、拆条与延迟
  llm.py                     # OpenAI 兼容 LLM 客户端（重试、超时）
  memory.py                  # 会话历史与群活跃窗口
  text.py                    # 文本清洗与分段
src/plugins/march7th/        # NoneBot 插件
tests/                       # 单元测试与事件级集成测试
```

## 快速开始

### 1. 安装依赖

```bash
python3 -m venv .venv
.venv/bin/pip install "nonebot2[fastapi]" "nonebot-adapter-onebot" "httpx" "pydantic"
.venv/bin/pip install pytest pytest-asyncio
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env`，至少填写 LLM 配置：

```bash
cp .env.example .env
```

```dotenv
MARCH7TH_LLM_API_KEY=你的密钥
MARCH7TH_LLM_BASE_URL=https://api.deepseek.com/v1
MARCH7TH_LLM_MODEL=deepseek-chat
```

任何 OpenAI 兼容接口都可以，比如 DeepSeek、通义千问兼容模式或自建服务。

### 3. 连接 QQ

项目使用 OneBot v11 反向 WebSocket。以 NapCat 为例：

1. 安装并登录 NapCat，用另一个 QQ 号登录机器人。
2. 在 NapCat 的「网络配置」中新增「WebSocket 服务器」。
3. 端口填 `8080`，消息格式选 `array`，Token 与 `.env` 中的 `ONEBOT_V11_ACCESS_TOKEN` 保持一致。
4. 启动本项目后，NapCat 会自动连接上来。

也可以改用 Lagrange.OneBot 或 go-cqhttp 的正向/反向 WebSocket，只需保证上报地址指向本服务。

### 4. 启动

```bash
.venv/bin/python bot.py
```

## 测试

```bash
.venv/bin/python -m pytest -q
```

测试覆盖人设提示词拼装、LLM 响应解析与重试、文本清洗与分段、会话记忆淘汰、触发规则、语料分层与筛选，以及通过 NoneBot 事件总线的私聊/群聊/失败兜底/重置命令端到端流程。

对比语料开关前后的人设表现：

```bash
.venv/bin/python tools/eval_persona.py
```

脚本会对同一批问题分别用「无语料」「有语料」两种配置各问一次，输出并排对照，方便调提示词。

## 配置项

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MARCH7TH_LLM_API_KEY` | 空 | LLM 密钥，为空时机器人只会回复兜底话术 |
| `MARCH7TH_LLM_BASE_URL` | `https://api.deepseek.com/v1` | OpenAI 兼容接口地址 |
| `MARCH7TH_LLM_MODEL` | `deepseek-chat` | 模型名 |
| `MARCH7TH_MAX_HISTORY_TURNS` | `8` | 每个会话保留的对话轮数，0 表示不记上下文 |
| `MARCH7TH_COOLDOWN_SECONDS` | `1.5` | 同一会话两次回复的最小间隔 |
| `MARCH7TH_MAX_REPLY_CHARS` | `40` | 整段回复最长字符数 |
| `MARCH7TH_MAX_INPUT_CHARS` | `500` | 单条输入最长字符数 |
| `MARCH7TH_ENABLE_CORPUS` | `true` | 是否按输入检索语料并注入提示词 |
| `MARCH7TH_ENABLE_GROUP` | `true` | 是否响应群聊 |
| `MARCH7TH_ENABLE_PRIVATE` | `true` | 是否响应私聊 |
| `MARCH7TH_TEMPERATURE` | `0.95` | 生成温度，越高越跳脱 |
| `MARCH7TH_SYSTEM_EXTRA` | 空 | 追加到人设提示词末尾的额外要求 |
| `MARCH7TH_GROUP_SILENCE` | `true` | 群聊未被点名时也走发言决策（默认沉默） |
| `MARCH7TH_MEMORY_ENABLED` | `true` | 是否启用四作用域记忆与上下文注入 |
| `MARCH7TH_STYLE_RETRY` | `1` | 风格校验不通过时的重写次数 |
| `MARCH7TH_STYLE_MAX_SINGLE_CHARS` | `20` | 单条消息字符上限 |
| `MARCH7TH_STYLE_MAX_CHUNKS` | `3` | 单次回复最多拆成几条 |
| `MARCH7TH_CHUNK_DELAY_MIN` / `MAX` | `0.8` / `2.0` | 拆条之间的随机延迟范围（秒） |
| `MARCH7TH_TYPING_CHARS_PER_SECOND` | `3.0` | 打字速度，用于计算发送前延迟 |
| `MARCH7TH_READ_DELAY_SECONDS` | `2.0` | 看到消息后的基础停顿 |
| `MARCH7TH_PACING_ENABLED` | `true` | 是否启用发送延迟与拆条间隔（测试中关闭） |
| `MARCH7TH_FOLLOW_WINDOW_SECONDS` | `180` | 说过话后多久内算「还在对话中」 |
| `MARCH7TH_PROACTIVE_WINDOW` | `20` | 主动开口冷却的滑动窗口大小 |
| `MARCH7TH_PROACTIVE_LIMIT` | `3` | 窗口内最多主动开口次数 |
| `MARCH7TH_CLOSE_PEERS` | 空 | 逗号分隔的 QQ 号，标记为 close 关系 |
| `MARCH7TH_FAMILIAR_PEERS` | 空 | 逗号分隔的 QQ 号，标记为 familiar 关系 |
| `MARCH7TH_KNOWN_PEERS` | 空 | 逗号分隔的 QQ 号，标记为 known 关系 |

## 语料库分层

语料按可信度分层，按输入内容动态挑选，单次注入上限约 1100 字。

| 层 | 内容 | 触发条件 |
| --- | --- | --- |
| 1 | 日常语音、初次见面、称呼、角色印象 | 关键词命中，未命中时退回风格锚点 |
| 2 | 战斗语音、脆弱时刻台词 | 输入含孤独、危险、告别等情绪词 |
| 3 | 角色故事、光锥文本、剧情设定 | 询问过去、记忆、拍照、同伴等话题 |
| 4 | 长夜月语音与人格对峙 | 输入提到长夜月、翁法罗斯、永夜之帷 |

长夜月模式会额外切换语气提示，回复后即回到常态，不会污染日常对话。

## 群聊行为与记忆隔离

群聊默认是窥屏状态。只有三种情况会开口：

1. 被 @，或被叫「三月七 / 小三月 / 阿七 / 三月」。
2. 最近 3 分钟内说过话，且有人接着聊或命中兴趣关键词（拍照、相机、过去、星星、果汁、列车、六相冰、同伴）。
3. 情绪例外：当前说话人在 close / familiar 层级，且内容涉及告别、一个人、难过等。

最近 20 条消息内已经主动开口 3 次后，只响应点名。沉默是正常状态。

记忆分成四个作用域，互不污染：

| 作用域 | 写入内容 | 读取时机 |
| --- | --- | --- |
| Member | 每个群成员的偏好、边界、互动摘要、关系层级 | 该成员发言时优先注入 |
| Group | 群内梗、最近话题、群级长期决定 | 当前群对话时注入 |
| Self | bot 自己的经验 | 生成前作策略参考 |
| Transient | 临时状态，默认 30 分钟过期 | 短窗口内使用 |

关系层级（close / familiar / known / stranger）是 peer × group 的属性。同一个人在群 A 是 close，在群 B 默认仍是 stranger。跨成员检索出的信息会带上来源，例如「（某位群友曾提过）喜欢拍照」，不会伪装成当前说话人说过的话。边界信息（如「不要叫我小三月」）优先级最高，会覆盖任何风格化生成。

## 群聊模拟

`tools/simulate_group.py` 会跑一段完整的「三月七误入摄影群」多角色对话：开场群友闲聊、加入提示、被追问来路、发现扫错群、聊相机、被管理提醒群规、道别。

```bash
.venv/bin/python tools/simulate_group.py
.venv/bin/python tools/simulate_group.py --json demo/group_chat.json
```

每一轮都由该角色的独立提示词生成，三月七的台词经过三道校验：不能冒认被邀请、不能说重复句、语气词不能连用；不合格会自动带反馈重写，最多三次。

`demo/index.html` 是一个静态回放页，读取 `demo/group_chat.json` 按手机聊天气泡逐条播放。启动任意静态服务器指向 `demo/` 即可预览。

## 部署提示

- `.env` 已被 `.gitignore` 忽略，不要把密钥提交到仓库。
- 机器人账号建议开启设备锁并单独使用，避免与主号混用。
- 群聊默认沉默，只在被点名、兴趣命中或情绪例外时开口，减少打扰。
- 关系层级用 `MARCH7TH_*_PEERS` 配置，不要靠昵称判断身份。
