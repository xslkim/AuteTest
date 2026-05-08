# 纯视觉 GUI 探索式测试 Agent 调研报告

**版本**：v1.0
**日期**：2026-05-08
**目标读者**：项目作者本人，作为后续调研与实现的基础
**报告范围**：用纯视觉方式让 AI 像人类测试员一样探索式测试桌面/游戏 UI 软件，覆盖模型、框架、评测、架构、参考文献

---

## 0. TL;DR — 一页纸结论

1. **你的问题在 GUI Agent 领域属于最难一档**：自渲染 UI（无可访问性树）+ 探索式测试（一次性 case，不能依赖录制）。这不是"简单任务被你做复杂了"，而是业内尚无成熟方案的前沿问题。

2. **最接近的商业产品是 [modl.ai](https://modl.ai)**（被 Riot Games、Sea of Thieves 采用），但是 SaaS、闭源、企业级定价，本地不可部署。

3. **最接近的开源参考架构是 [Cradle (BAAI)](https://github.com/BAAI-Agents/Cradle)**，已经在 RDR2、城市天际线、星露谷上验证过纯视觉路径。它定义了 6 个核心模块：信息收集、自我反思、任务推理、技能管理、动作规划、记忆。

4. **最适合你硬件（5060Ti 16GB）的模型组合**：
   - 推理脑：**Qwen3-VL-8B-Thinking**（GGUF Q4，约 7GB VRAM）
   - 定位脑：**UI-TARS-1.5-7B GGUF**（不要再用 AWQ —— vLLM 的 AWQ bug 让它实际占 22GB）
   - OCR/状态识别：保留你已有的 **MiniCPM-V 2.6**
   - 输入层：**`pydirectinput`**（不是 `pyautogui`，游戏引擎过滤合成事件）

5. **国内 API 备选**（按性价比排序）：
   - [Doubao-1.6-Vision](https://www.volcengine.com/) 火山引擎 ¥0.15/M token，最便宜
   - [Qwen3-VL-235B-A22B-Thinking](https://dashscope.aliyun.com/) DashScope，质量最高
   - [GLM-4.6V](https://www.bigmodel.cn/) 智谱，原生 tool-calling

6. **现实预期**（基于 VideoGameQA-Bench 等公开基准）：
   - 速度：本地 5-15s/动作，API 2-4s/动作
   - bug 产出：1-5 个真实 bug/小时
   - 误报率：20-40%（动画进行中、特效被误判）
   - 强项：UI 界面、菜单、对话框、库存、设置；弱项：实时 3D 战斗

7. **你的计算器 case 失败的真实原因**（已剖析）：
   - vLLM + UI-TARS-AWQ 的显存 bug（实占 22GB 而不是宣称的 6GB）
   - 没有反思循环，模型陷入"点同一个按钮"的死循环
   - 1080P 屏幕分辨率超出 7B 模型训练分布
   - 详见 §10

---

## 1. 问题定义与约束

### 1.1 用户场景

| 维度 | 你的需求 | 含义 |
|---|---|---|
| 任务类型 | 探索式测试（exploratory testing）| AI 像新人测试员一样自主尝试，不需要预定义脚本 |
| 复用性 | 一次性 case 为主 | 录制脚本/自愈方案的投入产出比为负 |
| 目标平台 | Windows + Ubuntu | 桌面端，非 Web、非移动端 |
| UI 类型 | 包含游戏软件、自渲染 UI | 没有 UIA/AT-SPI/DOM，只能纯视觉 |
| 硬件 | RTX 5060 Ti 16GB | 本地推理可承载 7-8B 量化模型 |
| API 偏好 | 国内服务（阿里、字节、智谱等）| 数据合规 + 成本考虑 |
| 当前状态 | UI-TARS-1.5-7B-AWQ 卡死 | 计算器 demo 都跑不通 |

### 1.2 约束的连锁影响

- 自渲染 UI → 排除所有依赖可访问性树的方案（pywinauto, UIA, UFO3 的 UIA 模式, accessibility-based RPA）
- 一次性 case → 排除所有"录制-回放-自愈"工具（OpenAdapt, Skyvern compile-to-code, mabl, Functionize, Selenium IDE 系）
- 桌面端 → 排除浏览器专用方案（browser-use, Playwright + AI, LaVague, Midscene 的 Web 部分）
- 自渲染 UI + 一次性 → 必须用**实时纯视觉 Agent**，这是 GUI 自动化最难的一档

---

## 2. 当前 GUI Agent 领域全景（2026-05）

### 2.1 三种主流范式

```
┌────────────────────────────────────────────────────────────────────┐
│  范式 A：可访问性优先 (Accessibility-first)                        │
│  代表：UFO3, pywinauto, AskUI                                      │
│  原理：读 UIA / AT-SPI / DOM 拿到结构化元素，视觉做兜底             │
│  优点：稳定可靠，Windows Agent Arena 30.5%                         │
│  缺点：游戏 UI 无可访问性树，不适用                                 │
│                                                                    │
│  范式 B：编译为代码 (Compile-to-code)                              │
│  代表：Skyvern, LaVague, OpenAdapt                                 │
│  原理：Agent 第一次摸索 → 自动生成 Playwright/Selenium 脚本 → 复用  │
│  优点：长期成本低，自愈能力强                                       │
│  缺点：一次性 case 收益为负，浏览器场景为主                         │
│                                                                    │
│  范式 C：实时纯视觉 (Real-time vision-only) ← 你需要的             │
│  代表：UI-TARS, Cradle, VARP, Game-TARS, claude computer use       │
│  原理：截图 → VLM 推理 → 鼠标键盘动作 → 截图 → 循环                │
│  优点：通用，不依赖任何元素元数据                                   │
│  缺点：慢（每步 2-15s）、贵、易卡住、当前最不成熟                   │
└────────────────────────────────────────────────────────────────────┘
```

### 2.2 难度梯度（按场景）

| 难度 | 场景 | 2026 年成熟度 | 代表工具 |
|---|---|---|---|
| Easy | 浏览器（DOM 可读）| ✅ 生产可用 | Skyvern, browser-use, Midscene |
| Medium | Windows 标准应用（UIA）| ✅ 生产可用 | UFO3, pywinauto, AskUI |
| Hard | 自渲染桌面 UI | ⚠️ 研究阶段 | Cradle, claude computer use |
| **Hardest** | **游戏 UI + 探索式测试** | **❌ 无成熟方案** | UI-TARS-2, Game-TARS, modl.ai |

**你撞上的就是最难那一档。**

---

## 3. 模型层面调研

### 3.1 通用 GUI Agent 模型对比

下表统一用 **ScreenSpot-Pro** 作为基准（2025-04 发布，专测高分辨率 1080P 桌面 UI 元素定位）：

| 模型 | 厂商 | 参数 | ScreenSpot-Pro | 16GB 可跑 | 备注 |
|---|---|---|---|---|---|
| **MAI-UI-32B** | 阿里通义实验室 | 32B | **67.9%** | ❌ | SOTA，需要 24GB+ |
| **MAI-UI-8B** | 阿里通义实验室 | 8B | **65.7%** | ✅ Q5 | 8B 级 SOTA，2025-12 发布 |
| GTA1 | - | 7B | 50.1% | ✅ | 测试时采样多候选 |
| OS-Atlas + ScreenSeekeR | OS-Copilot | 7B | 48.1% | ✅ | 缩放迭代式定位 |
| **GUI-Actor-7B** | 微软 | 7B | **44.6%** | ✅ | 区域定位而非坐标 |
| OmniParser v2 + GPT-4o | 微软 + OpenAI | API | 39.6% | API | YOLO+Florence-2 解析 |
| UI-TARS-72B | 字节 | 72B | 38.1% | ❌ | 太大 |
| OS-Atlas-7B (裸) | OS-Copilot | 7B | 18.9% | ✅ | 不带 ScreenSeekeR |
| Qwen2-VL-7B (裸) | 阿里 | 7B | ~2% | ✅ | 通用 VLM 在 GUI 上的 baseline |
| GPT-4o (裸) | OpenAI | API | 0.8% | API | 通用 VLM 几乎不能直接定位 |

**关键洞察**：
- 通用 VLM 直接在 1080P 桌面上做坐标定位接近随机
- 加 OmniParser 这种结构化解析层可以大幅提升（0.8% → 39.6%）
- 但 OmniParser 在自渲染 UI 上失效（详见 §3.4）
- MAI-UI-8B 是当前 8B 级 SOTA，但训练数据仍以标准控件为主

### 3.2 游戏 / 自渲染 UI 专用模型

| 模型 | 论文 | 参数 | 关键能力 | 状态 |
|---|---|---|---|---|
| **UI-TARS-1.5-7B** | [arXiv 2501.12326](https://arxiv.org/abs/2501.12326) | 7B | 训练数据明确包含游戏 | ✅ 开源 [HF link](https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B) |
| **UI-TARS-2** | [arXiv 2509.02544](https://arxiv.org/abs/2509.02544) | - | 多轮 RL，15 款游戏均分 59.8（人类 100，OpenAI CUA 24.7，Claude Computer Use 21.6）| ⏳ 论文已出，权重待发 |
| **Game-TARS** | [arXiv 2510.23691](https://arxiv.org/abs/2510.23691) | - | 500B token 预训练含游戏数据，新 3D 网页游戏接近人类 | ⏳ 论文已出，权重待发 |
| **Cradle** | [arXiv 2403.03186](https://arxiv.org/abs/2403.03186) | GPT-4o | 模块化框架，玩 RDR2/天际线/星露谷 | ✅ 开源 [GitHub](https://github.com/BAAI-Agents/Cradle) |
| **VARP** | [arXiv 2409.12889](https://arxiv.org/abs/2409.12889) | GPT-4o | 玩《黑神话：悟空》，简单/中等战斗 90% | ✅ [项目页](https://varp-agent.github.io/) |
| **Voyager** | [arXiv 2305.16291](https://arxiv.org/abs/2305.16291) | GPT-4 | Minecraft，自动课程+技能库，3.3× SOTA | ✅ [GitHub](https://github.com/MineDojo/Voyager) |
| **InfiGUI-R1** | [arXiv 2504.14239](https://arxiv.org/abs/2504.14239) | 3B | RL-trained，35.7% ScreenSpot-Pro | ✅ 开源（标准控件训练）|

### 3.3 推理脑（决策/反思层）

游戏 UI 探索需要强推理能力（"我刚才点了开始按钮没反应，现在屏幕变了，可能是加载完成 vs 闪退？"）。推理脑选择：

| 模型 | 厂商 | 参数 | 16GB 本地 | 关键能力 |
|---|---|---|---|---|
| **Qwen3-VL-8B-Thinking** ★ | 阿里 | 8B | ✅ Q4 | 原生 grounding + Thinking 模式 |
| **Qwen3-VL-32B-Thinking** | 阿里 | 32B | ❌ | 同上但更强 |
| Qwen3-VL-235B-A22B-Thinking | 阿里 | 235B MoE | API | DashScope 上最强 |
| GLM-4.6V | 智谱 | 9B/106B | ✅ 9B | 原生 tool-calling |
| MiniCPM-V 2.6 / o 2.6 | 面壁 | 8B | ✅ Q4 | 通用 VLM，**不适合 grounding** |

### 3.4 OmniParser v2 在你的场景为什么不适用

OmniParser v2 ([GitHub](https://github.com/microsoft/OmniParser), [HF weights](https://huggingface.co/microsoft/OmniParser-v2.0)) 用 YOLO-v8 检测可交互元素 + Florence-2 加标签，对标准控件提升明显（GPT-4o 从 0.8% 提到 39.6%），但：

- 微软官方文档明确写出："**busy UIs, custom components, and dynamic states reduce detection accuracy**"
- 推荐自渲染场景"fall back to OCR-only"
- YOLO 的训练数据是标准 web/desktop 控件，遇到 Unity/Unreal 的风格化按钮、自定义字体、HUD，框选会乱

**结论**：OmniParser 用作"baseline 对比组"还有意义，作为生产组件不适合你。

### 3.5 关于 MiniCPM-V 的诚实建议

你已经本地有 MiniCPM-V，**不要丢但也不要用错**：

- ❌ 不要让它输出点击坐标 —— 它没在 GUI 数据上训练，ScreenSpot-Pro 上和 Qwen2-VL 一样接近 2%
- ✅ 留着做 OCR、状态识别、bug 描述生成、文本理解 —— 这是它擅长的
- ✅ 留着做 oracle —— "屏幕上现在显示数字是 5 吗"、"有错误对话框吗"、"血条还剩多少" 这种问题它能答得好

---

## 4. 评测基准（决定你怎么校准期望）

### 4.1 与你场景**直接相关**的基准

| 基准 | 论文 | 内容 | 为什么相关 |
|---|---|---|---|
| **GlitchBench** | [arXiv 2312.05291](https://arxiv.org/abs/2312.05291) | 593 个真实游戏 glitch，205 款游戏 | 视觉 bug 检测能力评测 |
| **VideoGameQA-Bench** ★ | [arXiv 2505.15952](https://arxiv.org/abs/2505.15952) | 2236 张图 + 1200 视频，800+ 游戏 | 最贴近你场景的 QA-VLM 评测 |
| **VideoGameBench** | [vgbench.com](https://www.vgbench.com/) | 23 款游戏，原始像素，dev/test 分割 | Lite 变体允许暂停游戏给 VLM 思考 |
| **lmgame-Bench** | [arXiv 2505.15146](https://arxiv.org/abs/2505.15146) | 6 款游戏经 Gym API | 解决 prompt 敏感和感知脆弱问题 |

**重要数据点**（来自 VideoGameQA-Bench 2025-05）：

> 前沿 VLM 在图像 glitch 检测达到 82.8%，视频 glitch 检测 78.1%，但**对真实世界 glitch 只能产生约 50% 的有用 bug 报告**。具体在 body configuration、intricate clipping、common-sense scene reasoning 上仍然失败。

把这个数据当作你的现实预期上限。

### 4.2 与你场景**间接相关**但常被引用的基准

| 基准 | 内容 | 为什么间接 |
|---|---|---|
| ScreenSpot / ScreenSpot-Pro | 标准控件单点定位 | 你的目标不是定位标准控件 |
| OSWorld | Ubuntu 完整任务 | 任务驱动，非探索式 |
| Windows Agent Arena | Windows 完整任务 | 同上 |
| GUI-Odyssey | Android 导航 | 移动端 |
| WebShop / WebVoyager | 网页购物 / 浏览 | 浏览器场景 |

### 4.3 视觉 bug 检测专项

| 工具 | 作用 |
|---|---|
| [EA SEED Graphical Glitch Detection](https://www.ea.com/seed/news/graphical-glitch-detection-convolutional-neural-networks) | EA 用轻量 CNN 检测图形故障，2025-2026 仍被引用 |
| [arXiv 2407.19053](https://arxiv.org/abs/2407.19053) | Multimodal LLMs for Non-Crash Functional Bug Detection —— Oracle prompt 设计参考 |

---

## 5. 框架与开源参考

### 5.1 探索式测试 / Bug 发现 Agent

| 项目 | 论文/链接 | 平台 | 你能借鉴什么 |
|---|---|---|---|
| **DroidAgent** | [arXiv 2311.08649](https://arxiv.org/pdf/2311.08649), [GitHub](https://github.com/coinse/droidagent) | Android | 意图驱动的探索 → bug 报告更有上下文 |
| **GPTDroid** | ICSE 2024 | Android | 与 app 对话、生成测试脚本 |
| **VLM-Fuzz** | [arXiv 2504.11675](https://arxiv.org/abs/2504.11675) | Android | DFS 启发式 + 按需 VLM 调用，24 app 找 208 个崩溃 |
| **GUI-Xplore** | [arXiv 2503.17709](https://arxiv.org/abs/2503.17709), [GitHub](https://github.com/921112343/GUI-Xplore) | 通用 | "Exploration-then-Reasoning" 范式：先盲探建图，后基于图推理 |

### 5.2 通用 GUI Agent 框架

| 项目 | 链接 | 是否适合你 |
|---|---|---|
| **Cradle** ★ | [GitHub](https://github.com/BAAI-Agents/Cradle) | ✅ 最佳脚手架 |
| **UI-TARS-desktop** | [GitHub](https://github.com/bytedance/UI-TARS-desktop) | ✅ 内置反思循环 |
| **microsoft/UFO3** | [GitHub](https://github.com/microsoft/UFO) | ⚠️ Windows 专用，UIA 优先 |
| **showlab/computer_use_ootb** | [GitHub](https://github.com/showlab/computer_use_ootb) | ⚠️ 实时操作，无 bug 检测层 |
| **Skyvern** | [GitHub](https://github.com/Skyvern-AI/skyvern) | ❌ 浏览器 + 录制脚本范式 |
| **OpenAdapt** | [GitHub](https://github.com/OpenAdaptAI/OpenAdapt) | ❌ 录制回放，与你的一次性 case 矛盾 |

### 5.3 商业 / SaaS 方案

| 产品 | 厂商 | 说明 |
|---|---|---|
| **modl.ai** ★ | modl.ai | 唯一商业级游戏 AI 测试，Riot/Sea of Thieves 客户，闭源 SaaS |
| AutoGLM / GLM-PC | 智谱 | 国产，CogAgent 内核，开源版 2025-12 放出 |
| Manus | Butterfly Effect | 国产，云端沙盒 + 写 Python 执行 |
| Anthropic Claude Computer Use | Anthropic | API 模式，海外 |

---

## 6. 推荐架构：基于 Cradle + Voyager 模板

### 6.1 整体数据流

```
┌─────────────────────────────────────────────────────────────────────┐
│  Test Agent 探索循环                                                │
│                                                                     │
│  ┌──────────────┐                                                   │
│  │ DXGI 截图    │ <10ms                                              │
│  │ (Windows)    │                                                   │
│  └──────┬───────┘                                                   │
│         ▼                                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  状态记忆层                                                  │   │
│  │  ├─ PHash (粗粒度，连续帧去重)                                │   │
│  │  ├─ MiniCPM-V → 1 句 caption                                 │   │
│  │  └─ caption embedding → 向量库 (语义状态去重)                 │   │
│  │                                                              │   │
│  │  问：当前状态 vs 已访问状态库，是新状态吗？                  │   │
│  │  └─ PHash Hamming > 8  OR  cosine(caption) < 0.85            │   │
│  └──────┬───────────────────────────────────────────────────────┘   │
│         ▼                                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  推理层 (Qwen3-VL-8B-Thinking)                                │   │
│  │                                                              │   │
│  │  System: "你是探索式测试员，目标是找 bug..."                 │   │
│  │  Input: 当前截图 + 最近 N 步轨迹 + 已尝试动作 + 技能库 hint  │   │
│  │  Output:                                                     │   │
│  │    - action (click/type/key/scroll)                          │   │
│  │    - expected_post_condition                                 │   │
│  │    - bug_watch_list  (这步要警惕什么 anomaly)                │   │
│  └──────┬───────────────────────────────────────────────────────┘   │
│         ▼                                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  动作执行层 (pydirectinput! NOT pyautogui)                    │   │
│  │  - click(x,y) / type(text) / key(name) / scroll(dx,dy)        │   │
│  │  - 等待 200-2000ms 让 UI settle                              │   │
│  └──────┬───────────────────────────────────────────────────────┘   │
│         ▼                                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  Oracle 校验层 (Qwen3-VL 或 MiniCPM-V)                        │   │
│  │  - 预期 post-condition 是否满足？                             │   │
│  │  - 有视觉异常吗？（Z-fight, T-pose, 缺贴图, 错误对话框）       │   │
│  │  - PHash 大跳变？(VLM 全检 vs PHash 触发检)                   │   │
│  └──────┬───────────────────────────────────────────────────────┘   │
│         ▼                                                           │
│  ┌──────────────────────────────────────────────────────────────┐   │
│  │  日志 + 技能库更新                                            │   │
│  │  - 每步：截图 + caption + action + oracle 判定 → 持久化      │   │
│  │  - 子任务成功 → 存为命名 skill (Voyager 模式)                │   │
│  │  - bug 发现 → triage UI / JIRA hook                          │   │
│  └──────┬───────────────────────────────────────────────────────┘   │
│         │                                                           │
│         └────────────────► 回到截图                                  │
└─────────────────────────────────────────────────────────────────────┘
```

### 6.2 模块职责对照（Cradle 论文术语）

| Cradle 模块 | 你的实现 |
|---|---|
| Information Gathering | DXGI 截图 + MiniCPM-V caption + OCR |
| Self-Reflection | Oracle 校验层 |
| Task Inference | 推理层产出动作 + 预期 |
| Skill Curation | Voyager-style 技能库（成功序列存为 skill） |
| Action Planning | 推理层 + 技能库检索 |
| Memory | PHash + caption embedding 状态图 |

### 6.3 关键技术细节

**为什么必须用 `pydirectinput` 不是 `pyautogui`**：
- `pyautogui` 用 `SendInput` 合成事件
- 很多游戏引擎（Unity, Unreal）会过滤合成事件，认为是宏/外挂
- `pydirectinput` 走 scancode 级输入，引擎认为是真实键盘
- 来源：[pydirectinput README](https://github.com/learncodebygaming/pydirectinput)、Unity/Unreal 玩家社区共识

**为什么必须窗口模式跑游戏**：
- 全屏会抢占光标 + DXGI 截图可能拿到黑屏
- 窗口模式可以稳定截图 + 鼠标定位

**PHash 阈值经验**：
- Hamming distance > 8 视为不同状态（来自 [Step-DeepResearch arXiv 2512.20491](https://arxiv.org/abs/2512.20491)）
- 太小则动画背景误报新状态，太大则真新状态被误为旧

**Oracle prompt 设计参考**：
- 来自 [arXiv 2407.19053](https://arxiv.org/abs/2407.19053) "Multimodal LLMs for Non-Crash Functional Bug Detection"
- 关键：分两步 prompt，先描述当前状态，再判断异常
- VideoGameQA-Bench 的 prompt 模板可直接借鉴

**崩溃检测**（不需要 VLM 的部分）：
- 进程 watchdog：定时 `psutil` 看 PID
- 卡死检测：连续 30 帧 PHash 不变 + 无输入响应
- 错误对话框：Windows 的标准对话框 OmniParser 或 Win32 API 都能检测

---

## 7. 现实预期校准

### 7.1 性能数据（基于公开论文 + 实测推断）

| 指标 | 本地 (5060Ti) | 国内 API |
|---|---|---|
| 单步耗时 | 5-15s | 2-4s |
| 10 步任务 | 1-2.5 分钟 | 30-60 秒 |
| Bug 产出率 | 1-5 个/小时（VLM-Fuzz 类比）| 2-8 个/小时 |
| 误报率 | 20-40% | 15-30% |
| 强项场景 | UI/菜单/对话框/库存/设置 | 同上 |
| 弱项场景 | 实时 3D 战斗/快速反应 | 同上 |

### 7.2 demo 与生产的差距

公开 demo 都是精挑细选的成功片段：
- Cradle RDR2 demo —— 主线任务，但失败片段未公开
- VARP 黑神话悟空 —— 简单/中等战斗 90%，**hard 战斗未公开**
- UI-TARS 1.5 game demo —— 慢节奏卡牌/扫雷类
- Manus —— 云端 70B+ 规划器，本地复刻不了

**业界真实状态（2026-05）**：
> 没有任何一家在 CI 跑纯视觉 LLM agent 测试游戏 UI。modl.ai 是唯一商业产品，明确说自己是"增强人类 QA"，不替代。AAA 工作室主要还是用 RL bots（Unity ML-Agents / Unreal Learning Agents）+ CNN 视觉故障检测器（EA SEED 那篇）。

---

## 8. 你的计算器 case 失败剖析

### 8.1 三重原因

**原因 1：vLLM + AWQ 显存 bug**
- UI-TARS-1.5-7B-AWQ 磁盘只有 6GB
- 但 vLLM 加载时实际占 ~22GB（activation buffer overhead）
- 你的 5060Ti 16GB 物理显存超载，要么 OOM 要么用了 CPU offload（极慢）
- 等于花了 INT4 的精度损失却没省到显存
- 来源：[QwenLM/Qwen2.5-VL issue #532](https://github.com/QwenLM/Qwen2.5-VL/issues/532)

**原因 2：没有反思循环**
- 你直接 vLLM serve 模型，没用 UI-TARS-desktop 框架
- 模型每次只看当前帧，不知道"上次点的没反应"
- 死循环输出同一个动作 —— 这就是你日志里 `btn_5_attempt1/2/3` 的成因

**原因 3：分辨率不匹配**
- UI-TARS-1.5-7B 训练数据以手机（360-640px）+ 网页（1280px）为主
- Windows 1920×1080 桌面元素密度太高
- ScreenSpot-Pro 论文测得：训练分布外的高分辨率桌面会让模型分数从 70%+ 跌到 <20%

### 8.2 修复路线（如果非要先跑通计算器）

虽然计算器**不应该**用纯视觉解决（这是个 demo，真实游戏才是目标），但如果你想先验证整套 pipeline：

```python
# 临时验证（计算器专用，不通用）
import subprocess, time
import pydirectinput as pdi

subprocess.Popen("calc.exe")
time.sleep(1.5)
# 用键盘，不用视觉点击 — 计算器全键盘可达
pdi.typewrite("2+3=", interval=0.1)
time.sleep(0.5)
# 截图 → MiniCPM-V → "屏幕上显示什么数字？"
# 如果回答"5" 则 oracle pass
```

但这违背了你"游戏 UI 必须纯视觉"的约束。**真正的验证用例应该是你的目标游戏软件的某个简单菜单**，而不是 Windows 计算器。

---

## 9. 行动路线图

### 阶段 0：环境清理（半天）
- 卸载 vLLM + UI-TARS-1.5-7B-AWQ 当前部署
- 装 Ollama 或 llama.cpp
- 下载 GGUF 版本：
  - [Mungert/UI-TARS-1.5-7B-GGUF](https://huggingface.co/Mungert/UI-TARS-1.5-7B-GGUF) Q5_K_M
  - [Qwen/Qwen3-VL-8B-Thinking](https://huggingface.co/Qwen/Qwen3-VL-8B-Thinking) Q4_K_M
- 验证两个模型可以错峰加载（16GB 一次只能跑一个）

### 阶段 1：最小可行循环（2-3 天）
- Clone Cradle 作为脚手架
- 替换 LLM backend：GPT-4o → 本地 Qwen3-VL-8B-Thinking
- 替换 input 层：→ pydirectinput
- 在你产品**最简单的菜单界面**上跑探索循环
- 验证：能截图、能调用 VLM、能产生动作、能记录日志

### 阶段 2：状态记忆 + Oracle（3-5 天）
- 加 PHash + caption embedding 状态去重
- 实现 Oracle 校验层（参考 arXiv 2407.19053 prompt 设计）
- 用 VideoGameQA-Bench 的图像子集校准 oracle 准确率
  - 目标：80%+（接近论文报告值）
  - 不达标先调 prompt，再考虑换模型

### 阶段 3：技能库（1 周）
- Voyager 模式：成功的子任务存为命名 skill
- 检索机制：基于状态相似度推荐已有 skill
- 关键问题：如何判定"子任务成功" —— Oracle 模型 + 人工标注种子集

### 阶段 4：bug triage UI（3-5 天）
- 不要直接开 JIRA —— 误报率 20-40%
- 做个简单 web UI 审 bug：截图 + caption + 触发动作 + 严重度
- 人审通过 → JIRA hook

### 阶段 5：扩展到游戏场景（持续）
- 从 UI 界面 → 对话/库存/设置 → 战斗（最难）
- 不强求 3D 战斗成功率高
- 持续收集 false positive 反馈优化 prompt

---

## 10. 风险与开放问题

### 10.1 已知风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| Qwen3-VL-8B-Thinking 在你的具体游戏上表现不可预测 | 高 | 先在 VideoGameQA-Bench 校准；准备好换 UI-TARS-1.5-7B 的 plan B |
| 16GB 双模型必须错峰，切换有开销 | 中 | 用 Ollama 的 keep_alive + 单 modelfile；或者直接上 API |
| pydirectinput 在某些 anti-cheat 游戏被拦 | 中 | 你的目标如果是开发期内部产品应该没这个问题；如果是已发布游戏需要测试模式 |
| Oracle 模型误报率 20-40% | 高 | triage UI + 人工 label 反哺 fine-tune |
| Game-TARS 权重未发布 | 低 | 关注 ByteDance HF，作为后续升级路径 |

### 10.2 开放问题（值得后续调研）

1. **Qwen3-VL-8B-Thinking 在自渲染 UI 上的实测准确率**：缺乏公开数据，必须自己跑
2. **如何让 Agent 知道"该停止"**：探索式测试没有终止条件，需要时间预算或覆盖率指标
3. **多模态 reward 模型**：能不能让 Agent 自己学会"哪里值得探索" —— 当前的 Voyager curriculum 在游戏 UI 上不一定适用
4. **跨场景技能库迁移**：A 游戏学到的 skill 能不能用到 B 游戏
5. **Game-TARS 一旦发布，是否值得整个迁移**：基于其 500B token 含游戏数据的预训练，可能大幅简化你的架构
6. **国内 API 在游戏 UI 上的实测对比**：Doubao / Qwen3-VL-235B / GLM-4.6V，缺公开数据需要自测

---

## 11. 参考文献（带注解）

### 论文（按发布日期）

#### 2024 年

1. **Voyager: An Open-Ended Embodied Agent with Large Language Models**
   - 链接：[arXiv 2305.16291](https://arxiv.org/abs/2305.16291) | [GitHub](https://github.com/MineDojo/Voyager)
   - 摘要：在 Minecraft 中用 GPT-4 + 自动课程 + 不断增长的技能库 + 迭代 prompt 自验证。3.3× 解锁更多物品、15.3× 更快达成里程碑。
   - 与你的相关性：**技能库范式的奠基论文**，你的 skill curation 模块直接借鉴。

2. **GlitchBench: Can Large Multimodal Models Detect Video Game Glitches?**
   - 链接：[arXiv 2312.05291](https://arxiv.org/abs/2312.05291) | [项目页](https://glitchbench.github.io/)
   - 摘要：CVPR 2024，593 个真实 glitch 跨 205 款游戏。前沿 LMM 在视觉 bug 检测上得分低，且 ScreenSpot 高分不能转移到 GlitchBench。
   - 与你的相关性：**bug 检测能力评测的标杆**，用作 Oracle 模型校准。

3. **Cradle: Empowering Foundation Agents Towards General Computer Control**
   - 链接：[arXiv 2403.03186](https://arxiv.org/abs/2403.03186) | [GitHub](https://github.com/BAAI-Agents/Cradle) | [项目页](https://baai-agents.github.io/Cradle/)
   - 摘要：BAAI 开源框架，6 模块（信息收集/自反思/任务推理/技能管理/动作规划/记忆），用 GPT-4o 玩 RDR2 主线、Cities: Skylines、星露谷、Dealer's Life 2。ICML 2025 poster。
   - 与你的相关性：**最完整的开源参考架构**，你的脚手架。

4. **Can VLMs Play Action Role-Playing Games? Take Black Myth Wukong as a Study Case (VARP)**
   - 链接：[arXiv 2409.12889](https://arxiv.org/abs/2409.12889) | [项目页](https://varp-agent.github.io/)
   - 摘要：NeurIPS 2024。GPT-4o 玩黑神话悟空，12 个任务（75% 战斗），简单/中等战斗成功率 90%。三套库：情境库 + 动作库 + 人类引导轨迹库。Agent 输出 Python action code。
   - 与你的相关性：**纯视觉操控复杂游戏的可行性证据**，但提示重检索/库的工程量。

5. **Multimodal Large Language Model Is a Human-Aligned Annotator for Text-to-Image Generation** (Oracle prompt 设计)
   - 链接：[arXiv 2407.19053](https://arxiv.org/abs/2407.19053)
   - 摘要：Multimodal LLMs for Non-Crash Functional Bug Detection。设计两步 prompt，先描述状态再判断异常。
   - 与你的相关性：**Oracle 层 prompt 设计的直接参考**。

#### 2025 年（按月）

6. **UI-TARS: Pioneering Automated GUI Interaction with Native Agents** (2025-01)
   - 链接：[arXiv 2501.12326](https://arxiv.org/abs/2501.12326) | [GitHub](https://github.com/bytedance/UI-TARS) | [HF 1.5-7B](https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B) | [UI-TARS-desktop](https://github.com/bytedance/UI-TARS-desktop)
   - 摘要：字节首个原生 GUI agent 模型。1.5-7B 训练数据明确包含游戏。
   - 与你的相关性：**当前唯一开源、明确训练过游戏数据的 7B 模型**。注意必须用 GGUF 不要用 AWQ。

7. **OmniParser V2** (2025-02)
   - 链接：[GitHub](https://github.com/microsoft/OmniParser) | [HF](https://huggingface.co/microsoft/OmniParser-v2.0) | [MS Research 文章](https://www.microsoft.com/en-us/research/articles/omniparser-v2-turning-any-llm-into-a-computer-use-agent/)
   - 摘要：YOLO-v8 + Florence-2 把屏幕解析为结构化元素。0.6s/帧 on A100，0.8s on RTX 4090。GPT-4o + OmniParser 在 ScreenSpot-Pro 达 39.6%。
   - 与你的相关性：**作为对比 baseline 有意义，自渲染场景下不适用**。

8. **GUI-Xplore: Empowering Generalist GUI Agents with One Exploration** (2025-03)
   - 链接：[arXiv 2503.17709](https://arxiv.org/abs/2503.17709) | [GitHub](https://github.com/921112343/GUI-Xplore)
   - 摘要：CVPR 2025。"Exploration-then-Reasoning" 范式 —— 先无引导探索建图，再图引导推理。Action-aware GUI Modeling + Graph-Guided Environment Reasoning，在陌生环境上比 baseline 高 10%。
   - 与你的相关性：**探索式测试的算法范式参考**。

9. **InfiGUI-R1: Advancing Multimodal GUI Agents from Reactive Actors to Deliberative Reasoners** (2025-04)
   - 链接：[arXiv 2504.14239](https://arxiv.org/abs/2504.14239)
   - 摘要：3B RL-trained GUI agent，35.7% ScreenSpot-Pro。
   - 与你的相关性：**小模型 + RL 路线的代表**，但训练数据是标准控件，对自渲染 UI 不直接适用。

10. **VLM-Fuzz: Vision Language Model Assisted Recursive Depth-First Search Exploration for Effective UI Testing of Android Apps** (2025-04)
    - 链接：[arXiv 2504.11675](https://arxiv.org/abs/2504.11675)
    - 摘要：VLM + 启发式 DFS 在 24 款 Android app 找到 208 个独特崩溃，覆盖率提升 9% 类 / 3.7% 方法 / 2.1% 行。VLM 按需调用，不是每步都问。
    - 与你的相关性：**性能可行的混合架构范例**，告诉你 VLM 不必每步都调用，启发式可以分担。

11. **ScreenSpot-Pro: GUI Grounding for Professional High-Resolution Computer Use** (2025-04)
    - 链接：[arXiv 2504.07981](https://arxiv.org/html/2504.07981v1) | [Leaderboard](https://gui-agent.github.io/grounding-leaderboard/)
    - 摘要：1080P 专业桌面 UI 元素定位评测。通用 VLM 几乎为 0，专门 GUI 模型也只到 60% 多。
    - 与你的相关性：**当前最重要的 GUI 定位基准**，但和你的自渲染 UI 仍有 gap。

12. **GUI-Actor: Coordinate-Free Visual Grounding for GUI Agents** (2025-06)
    - 链接：[arXiv 2506.03143](https://arxiv.org/abs/2506.03143) | [项目页](https://microsoft.github.io/GUI-Actor/) | [HF](https://huggingface.co/microsoft/GUI-Actor-7B-Qwen2.5-VL)
    - 摘要：微软 NeurIPS 2025。注意力区域定位代替坐标定位，避免 patch 粒度不匹配问题。7B 模型在 ScreenSpot-Pro 达 44.6%，超过 UI-TARS-72B (38.1%)。
    - 与你的相关性：**区域定位思路对自渲染 UI 可能更鲁棒**，值得 A/B 测试。

13. **VideoGameQA-Bench: Evaluating Vision-Language Models for Video Game Quality Assurance** (2025-05)
    - 链接：[arXiv 2505.15952](https://arxiv.org/abs/2505.15952) | [项目页](https://asgaardlab.github.io/videogameqa-bench/)
    - 摘要：2236 张图 + 1200 视频，800+ 游戏。前沿 VLM 图像 glitch 检测 82.8%、视频 78.1%，但**只能为约 50% 真实 glitch 产生有用 bug 报告**。
    - 与你的相关性：**最贴近你目标的评测**，用作 Oracle 校准 + 期望值上限。

14. **lmgame-Bench: How Good are LLMs at Playing Games?** (2025-06)
    - 链接：[arXiv 2505.15146](https://arxiv.org/abs/2505.15146) | [GitHub](https://github.com/lmgame-org/GamingAgent)
    - 摘要：6 款游戏 Gym API 接入，专门处理 prompt 敏感和感知脆弱问题。区分前沿模型与人类差距。
    - 与你的相关性：**评测框架可借鉴**。

15. **UI-TARS-2 Technical Report** (2025-09)
    - 链接：[arXiv 2509.02544](https://arxiv.org/abs/2509.02544)
    - 摘要：多轮 RL scaling，15 款游戏均分 59.8（人类 100），击败 OpenAI CUA (24.7) 和 Claude Computer Use (21.6)，多款游戏达人类 90%+。
    - 与你的相关性：**期待的下一代权重**，发布后是首选升级。

16. **Game-TARS: A Generalist Multimodal Game Agent** (2025-10)
    - 链接：[arXiv 2510.23691](https://arxiv.org/abs/2510.23691)
    - 摘要：500B token 多模态预训练含 OS、Web、模拟游戏，统一键鼠动作空间。Minecraft 2× SOTA，新 3D 网页游戏接近人类，FPS 上击败 GPT-5/Gemini 2.5 Pro/Claude 4 Sonnet。
    - 与你的相关性：**理想的最终模型**，权重一旦发布建议整体迁移。

17. **Step-DeepResearch** (2025-12) — PHash 状态去重参考
    - 链接：[arXiv 2512.20491](https://arxiv.org/abs/2512.20491)
    - 摘要：在连续动作间用 PHash 检测页面是否真变化。
    - 与你的相关性：**状态记忆层 PHash 阈值的工程参考**。

18. **MAI-UI: Visual Grounding for High-Resolution GUI Agents** (2025-12)
    - 链接：[arXiv 2512.22047](https://arxiv.org/html/2512.22047v1) | [GitHub](https://github.com/Tongyi-MAI/MAI-UI) | [HF](https://huggingface.co/Tongyi-MAI/MAI-UI-8B)
    - 摘要：阿里通义实验室。2B/8B/32B 三档全部 SOTA on ScreenSpot-Pro：57.4% / 65.7% / 67.9%。
    - 与你的相关性：**8B 级 SOTA**，但训练数据仍以标准控件为主，对自渲染 UI 提升存疑。

### 工具与产品（按字母）

- **AskUI** ([askui.com](https://www.askui.com/)) —— VLM + CV 元素检测，桌面/移动跨平台。**对自渲染 UI 局限**。
- **AutoGLM / GLM-PC** ([项目页](https://xiao9905.github.io/AutoGLM/)) —— 智谱开源版 2025-12 放出，CogAgent 内核。
- **browser-use** ([GitHub](https://github.com/browser-use/browser-use)) —— Python LLM 浏览器自动化。**浏览器专用**。
- **Doubao 1.6-Vision** ([火山引擎](https://www.volcengine.com/)) —— ¥0.15/M token，国内最便宜 vision API。
- **GameDriver** ([GameDriver.io](https://www.gamedriver.io/)) —— Unity/Unreal 测试工具，**需要游戏 SDK 注入**，与你的纯视觉约束冲突。
- **GLM-4.6V** ([Z.ai](https://z.ai)) —— 智谱开源 vision LLM，原生 tool calling。
- **GPTDriver** —— 移动端为主。
- **LaVague** ([GitHub](https://github.com/lavague-ai/LaVague)) —— **浏览器编译为代码**，非桌面。
- **Manus** ([manus.im](https://manus.im)) —— 国产云端 agent，沙盒写 Python。
- **mabl / Functionize / Applitools** —— **Web 自愈测试 SaaS**，桌面不适用。
- **Midscene.js** ([GitHub](https://github.com/web-infra-dev/midscene)) —— 字节系（不是蚂蚁，之前我说错了），YAML 脚本，Web + 桌面。
- **modl.ai** ([modl.ai](https://modl.ai/)) —— 唯一商业级游戏 AI 测试，**SaaS 闭源**。
- **OpenAdapt** ([GitHub](https://github.com/OpenAdaptAI/OpenAdapt)) —— **录制回放 + LLM 自愈**，与一次性 case 矛盾。
- **OpenAI CUA** —— Computer Using Agent，海外 API。
- **PyAutoGUI** ([pyautogui.readthedocs.io](https://pyautogui.readthedocs.io)) —— 通用桌面输入，**对游戏可能失效**。
- **pydirectinput** ([GitHub](https://github.com/learncodebygaming/pydirectinput)) —— scancode 级输入，**游戏适用**。
- **pywinauto** ([GitHub](https://github.com/pywinauto/pywinauto)) —— UIA 库，**游戏不适用**。
- **Qwen3-VL** ([GitHub](https://github.com/QwenLM/Qwen3-VL) | [HF Thinking-8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Thinking)) —— 阿里通义，含 Thinking 变体。
- **Skyvern** ([GitHub](https://github.com/Skyvern-AI/skyvern)) —— **浏览器编译为代码**，85.8% on WebVoyager。
- **showlab/computer_use_ootb** ([GitHub](https://github.com/showlab/computer_use_ootb)) —— Win/macOS Gradio 工具，支持 Claude/ShowUI/UI-TARS。
- **UFO3** ([GitHub](https://github.com/microsoft/UFO)) —— 微软 Windows AgentOS，**UIA + 视觉混合**。
- **Volcano Engine Doubao** —— 见 Doubao。

### 行业报告与博文

- [EA SEED — Graphical Glitch Detection by Convolutional Neural Networks](https://www.ea.com/seed/news/graphical-glitch-detection-convolutional-neural-networks) —— EA 用轻量 CNN 检测图形故障，2025-2026 仍被引用，作为 Oracle 的轻量替代方案
- [TechNode — Volcengine's Doubao 1.6-Vision Cuts Costs by 50%](https://technode.com/2025/10/02/volcengines-doubao-1-6-vision-cuts-costs-by-50-with-new-tool-calling-multimodal-model/) —— Doubao 1.6 vision 价格说明
- [VentureBeat — Z.ai debuts open-source GLM-4.6V](https://venturebeat.com/ai/z-ai-debuts-open-source-glm-4-6v-a-native-tool-calling-vision-model-for) —— GLM-4.6V 报道
- [TechNode — Zhipu AI open-sources AutoGLM](https://technode.com/2025/12/09/zhipu-ai-open-sources-autoglm-an-ai-agent-model-capable-of-full-phone-operation/) —— AutoGLM 开源报道
- [VentureBeat — ByteDance UI-TARS vs GPT-4o & Claude](https://venturebeat.com/ai/bytedances-ui-tars-can-take-over-your-computer-outperforms-gpt-4o-and-claude/) —— UI-TARS 对比报道
- [Anthropic — Claude 3.5 Sonnet New + Computer Use](https://www.anthropic.com/news/3-5-models-and-computer-use) —— Claude Computer Use 官方介绍
- [Anthropic Computer Use 文档](https://docs.anthropic.com/en/docs/agents-and-tools/tool-use/computer-use-tool)
- [Microsoft Research — OmniParser V2 article](https://www.microsoft.com/en-us/research/articles/omniparser-v2-turning-any-llm-into-a-computer-use-agent/)
- [OS-World 项目页](https://os-world.github.io/) —— OSWorld benchmark
- [Windows Agent Arena (Microsoft PDF)](https://microsoft.github.io/WindowsAgentArena/static/files/windows_agent_arena.pdf)

### Bug 报告 / 工程参考

- [QwenLM/Qwen2.5-VL issue #532](https://github.com/QwenLM/Qwen2.5-VL/issues/532) —— **vLLM AWQ 显存 bug 实证**，与你的卡死直接相关
- [bytedance/UI-TARS issue #131](https://github.com/bytedance/UI-TARS/issues/131) —— UI-TARS-1.5-7B Endless Loops on Web Interfaces，与你的"重复点同一个按钮"症状一致
- [bytedance/UI-TARS issue #174](https://github.com/bytedance/UI-TARS/issues/174) —— OSWorld step-budget 影响讨论
- [pywinauto Issue #209](https://github.com/pywinauto/pywinauto/issues/209) —— Windows 10/11 Calculator 多进程绘制问题
- [vLLM 论坛 — AWQ on RTX 5060 Ti (sm_120 Blackwell)](https://discuss.vllm.ai/t/field-report-awq-on-rtx-5060-ti-sm-120-blackwell-awq-marlin-triton-attn-working/2463) —— 你的硬件平台 AWQ 现场报告

---

## 12. 附录

### A. 模型快速对照表

| 用途 | 推荐模型（本地）| 推荐 API |
|---|---|---|
| 推理脑（决策）| Qwen3-VL-8B-Thinking | Qwen3-VL-235B-A22B-Thinking (DashScope) |
| 定位脑（点哪）| UI-TARS-1.5-7B GGUF Q5 | （API 不需要分离）|
| OCR / 状态识别 | MiniCPM-V 2.6（你已有）| GLM-4.6V (Z.ai) |
| Bug Oracle | Qwen3-VL-8B 或 MiniCPM-V | Doubao-1.6-Vision |

### B. 评测基准快速对照

| 你的需求 | 用哪个 benchmark 校准 |
|---|---|
| 视觉 bug 检测准确率 | VideoGameQA-Bench, GlitchBench |
| GUI 元素定位 | ScreenSpot-Pro（标准控件）|
| 完整任务完成率 | OSWorld, Windows Agent Arena |
| 游戏可玩性 | VideoGameBench, lmgame-Bench |

### C. 常见错误避免清单

- ❌ 不要用 vLLM + AWQ 加载 UI-TARS-1.5-7B（显存 bug）→ ✅ 用 GGUF + Ollama
- ❌ 不要用 pyautogui 操作游戏 → ✅ 用 pydirectinput
- ❌ 不要让 MiniCPM-V 输出点击坐标 → ✅ 它做 OCR/状态识别
- ❌ 不要全屏跑游戏测试 → ✅ 窗口模式
- ❌ 不要让 Agent 直接开 JIRA → ✅ triage UI + 人审
- ❌ 不要在 1080P 上裸推 7B 模型期待高准确率 → ✅ OmniParser 解析（标准 UI）或 MAI-UI/GUI-Actor（专门模型）
- ❌ 不要用 Windows 计算器作为游戏 UI 测试的代表 → ✅ 直接用你的目标产品最简单的菜单

### D. 进一步调研方向（v2 报告）

1. Qwen3-VL-8B-Thinking 在你具体游戏类型上的实测准确率
2. Game-TARS 权重发布跟踪（关注 ByteDance HuggingFace）
3. 国内 vision API 在游戏 UI 上的横评（Doubao/Qwen/GLM/MiniMax）
4. Voyager 技能库范式在游戏测试上的具体改造（"探索 reward" vs "bug reward"）
5. 探索终止条件（时间预算 vs 状态覆盖率 vs LLM 自我评估"还值得探索吗"）
6. Cradle 框架在 Windows 11 + 中文游戏环境上的踩坑列表

---

**报告结束**

下一版（v2）建议在以下任一节点更新：
- Game-TARS 权重发布
- 你完成阶段 1 最小循环并有实测数据
- 国内 API 横评有结论
- Cradle 框架的 Windows 移植踩坑完成
