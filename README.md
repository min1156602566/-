# 三月七 QQ 聊天机器人

一个基于 [NoneBot2](https://nonebot.dev/) + OneBot v11 的 QQ 聊天机器人，人设是《崩坏：星穹铁道》的三月七。私聊直接聊天，群聊 @ 或用「三月七」开头即可搭话。

## 功能

- 三月七人设陪聊，回复短、口语化，符合 QQ 聊天节奏
- 每个会话保留最近若干轮上下文，超出自动遗忘
- 群聊 @ 触发、名字前缀触发，私聊直接触发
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
  llm.py                     # OpenAI 兼容 LLM 客户端（重试、超时）
  memory.py                  # 会话记忆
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
| `MARCH7TH_MAX_REPLY_CHARS` | `160` | 单条回复最长字符数 |
| `MARCH7TH_MAX_INPUT_CHARS` | `500` | 单条输入最长字符数 |
| `MARCH7TH_ENABLE_CORPUS` | `true` | 是否按输入检索语料并注入提示词 |
| `MARCH7TH_ENABLE_GROUP` | `true` | 是否响应群聊 |
| `MARCH7TH_ENABLE_PRIVATE` | `true` | 是否响应私聊 |
| `MARCH7TH_TEMPERATURE` | `0.95` | 生成温度，越高越跳脱 |
| `MARCH7TH_SYSTEM_EXTRA` | 空 | 追加到人设提示词末尾的额外要求 |

## 语料库分层

语料按可信度分层，按输入内容动态挑选，单次注入上限约 1100 字。

| 层 | 内容 | 触发条件 |
| --- | --- | --- |
| 1 | 日常语音、初次见面、称呼、角色印象 | 关键词命中，未命中时退回风格锚点 |
| 2 | 战斗语音、脆弱时刻台词 | 输入含孤独、危险、告别等情绪词 |
| 3 | 角色故事、光锥文本、剧情设定 | 询问过去、记忆、拍照、同伴等话题 |
| 4 | 长夜月语音与人格对峙 | 输入提到长夜月、翁法罗斯、永夜之帷 |

长夜月模式会额外切换语气提示，回复后即回到常态，不会污染日常对话。

## 部署提示

- `.env` 已被 `.gitignore` 忽略，不要把密钥提交到仓库。
- 机器人账号建议开启设备锁并单独使用，避免与主号混用。
- 群聊里默认只在 @ 或「三月七」开头时回复，减少打扰。
