<div align="center">
  <img src="assets/banner.svg" alt="TokLatch — 大模型对话模板与分词结果黄金快照回归测试工具" width="100%">

  <p>
    <img src="assets/badge-python.svg" alt="Python 3.10+">
    <img src="assets/badge-deps.svg" alt="零核心依赖">
    <img src="assets/badge-hf.svg" alt="Hugging Face 可选">
    <img src="assets/badge-schema.svg" alt="Snapshot Schema v1">
    <a href="LICENSE"><img src="assets/badge-license.svg" alt="License: 0BSD"></a>
  </p>

  <p>
    <a href="README.md">English</a> · <strong>简体中文</strong>
  </p>

  <p>
    <a href="#为什么需要-toklatch">设计初衷</a> ·
    <a href="#快速上手">快速上手</a> ·
    <a href="#命令行参考">CLI 参考</a> ·
    <a href="#接入其他推理后端">自定义推理后端</a> ·
    <a href="#ci-持续集成门禁">CI 门禁</a> ·
    <a href="#能力边界与注意事项">能力边界</a>
  </p>
</div>

**测试真正送入模型的底层提示词与 Token 序列，而不只是业务代码里拼装的字符串。**

**TokLatch** 对固定输入场景（消息列表 `messages`、工具定义 `tools`、是否附加生成引导标记 `add_generation_prompt`）生成黄金快照（Golden Snapshot），精确对比不同模型仓库版本、Jinja 模板修订或不同推理后端输出的**实际渲染文本**与**有序 Token ID 序列**——**全程无需下载模型权重、无需 GPU、不发起任何推理或网络请求**。

<p align="center">
  <img src="assets/terminal-demo.svg" alt="TokLatch 终端差异定位输出" width="100%">
</p>

仅凭 Python 标准库即可立即体验内置回归样例：

```bash
python toklatch.py compare examples/reference.json examples/altered.json
```

## 为什么需要 TokLatch

在大模型工程实践中，**你编写的 `messages` 字典并不是模型真正接收到的输入**。中间经过了 Jinja `chat_template` 渲染、工具调用 JSON Schema 序列化、特殊控制符切分以及 `add_generation_prompt` 拼接。

以下常见变更极易引入**静默提示词退化（Silent Prompt Regression）**且不会抛出任何异常：
- **升级 `transformers` 或 `tokenizers` 版本**：空白符裁剪规则（`{%- ... -%}`）或特殊 Token 拆分行为发生细微变化。
- **修改 Jinja 对话模板**：多轮对话或工具调用分支漏掉 `<assistant>` 生成起始标记、换行符或 `<end>` 闭合符。
- **跨推理引擎迁移**（Hugging Face ↔ `vLLM` ↔ `llama.cpp` ↔ `SGLang`）：不同后端对同一套对话输入渲染出的实际字符或 Token ID 不一致。

TokLatch 在毫秒级 CPU 离线环境下锁定**字符串 + Token ID** 双层精确一致性，第一时间定位首个差异位置。

<p align="center">
  <img src="assets/workflow.svg" alt="TokLatch 工作流架构图" width="100%">
</p>

### 核心工程特性

- **零依赖核心对比**：快照校验、差异定位与终端彩色树形报告 **100% 仅依赖 Python 3.10+ 标准库**，单文件实现（`toklatch.py`），易于审计与内嵌。
- **文本与 Token 双层独立定位**：纯文本差异与纯 Token ID 差异（例如特殊标记被当作普通文本切分 vs. 单个特殊 Token）分别独立报告零基偏移（`char[i]`、`token[i]`）及上下文片段。
- **SHA-256 输入防篡改锁（`case_id`）**：对每条原始测试用例计算规范化 JSON 的 SHA-256 摘要，严格拒绝缺失用例或测试输入被静默修改后的“假阳性通过”。
- **离线安全与不可变输出**：本地 Hugging Face 采集强制启用 `local_files_only=True` 与 `trust_remote_code=False`（禁止加载远程自定义代码）；`--out` 拒绝覆盖已有快照，且不提供任何可能掩盖退化的自动修复（Auto-fix）选项。

## 安装方式

```bash
# 仅安装快照对比与查看功能（零第三方依赖）
pip install .

# 安装本地 Hugging Face Tokenizer 采集支持（已在 transformers 4.48.3 验证）
pip install ".[hf]"
```

也可以无需安装，直接在仓库根目录运行 `python toklatch.py`。

## 快速上手

内置样例在本地合成极简 `WordLevel` 分词器词表，不下载任何模型文件、不访问网络：

```bash
pip install "transformers==4.48.3" tokenizers "jinja2>=3.1.0"

# 1. 在本地生成极简测试分词器（纯离线合成词表）
python examples/build_fixture.py tiny-tokenizer

# 2. 采集基线快照（old.json）
toklatch capture --tokenizer tiny-tokenizer --cases examples/cases.json --label old --out old.json

# 3. 使用修改后的 Jinja 模板采集候选快照（故意移除了 '<assistant> ' 生成提示符）
toklatch capture --tokenizer tiny-tokenizer --cases examples/cases.json --label new --template examples/changed.jinja --out new.json

# 4. 对比两份快照（2 个生成类用例检出差异并返回退出码 1；completed 与 tool_schema 完全匹配）
toklatch compare old.json new.json

# 5. 查看快照总览或指定用例的完整渲染字符串与 Token ID
toklatch inspect old.json
toklatch inspect old.json --case tool_schema

# 6. 运行完整单元测试
python -m unittest discover -s tests -v
```

## 命令行参考

| 子命令 | 功能说明 | 常用参数 |
| :--- | :--- | :--- |
| `toklatch capture` | 读取本地 HF Tokenizer 目录渲染测试用例并保存 `v1` 快照 | `--tokenizer DIR`, `--cases FILE`, `--label STR`, `--out FILE`, `--template JINJA` |
| `toklatch compare` | 严格对比左右两份快照，存在任何差异或用例缺失时失败 | `--format {pretty,json}`, `-j / --json`, `--out FILE`, `--color {auto,always,never}` |
| `toklatch inspect` | 在终端打印快照用例摘要表，或展开单条用例详情 | `--case NAME`, `--color {auto,always,never}` |

### 确定性退出码（Exit Codes）

| 退出码 | 含义 | 触发条件 |
| :---: | :--- | :--- |
| `0` | **完全一致 / 执行成功** | 两侧用例集合、`case_id` 输入哈希、渲染字符串 `text` 与 `token_ids` 完全一致（或 `capture`/`inspect` 成功）。 |
| `1` | **检出回归差异** | 任意用例出现文本差异、Token ID 差异、输入摘要不一致（`different_input`）或单侧缺失用例。 |
| `2` | **输入或运行错误** | JSON 格式/Schema 非法、输入文件不存在、分词器渲染报错，或 `--out` 目标文件已存在。 |

旧式终端编码无法显示的字符会以转义形式输出，标签或用例名中的控制字符也会可见转义；终端显示不会影响退出码，JSON 导出保留原始文本和 Token ID。

如需输出结构化 JSON 差异报告（与 [`examples/diff.json`](examples/diff.json) 格式完全一致），传入 `--json`：

```bash
toklatch compare examples/reference.json examples/altered.json --json
```

## 接入其他推理后端

TokLatch **不绑定 Hugging Face**。你可以将 `vLLM`、`llama.cpp`、`SGLang` 或自研 C++/Rust 推理服务实际生成的提示词字符串和有序 Token ID 导出为 `schema_version=1` 的 JSON 快照：

```python
import json
from pathlib import Path
import toklatch

cases = toklatch.validate_cases(toklatch.load_json("examples/cases.json"))

rows = []
for case in cases:
    # 调用你自己的推理后端记录真实渲染字符串与精确有序的 Token ID 列表
    rendered_text, token_ids = my_backend.render_and_tokenize(
        messages=case["messages"],
        tools=case.get("tools"),
        add_generation_prompt=case.get("add_generation_prompt", False),
    )
    rows.append({
        "name": case["name"],
        "case_id": toklatch.case_id(case),  # 锁定完全相同的原始 case 对象摘要
        "text": rendered_text,
        "token_ids": token_ids,
    })

snapshot = toklatch.validate_snapshot({
    "schema_version": 1,
    "label": "custom-backend",
    "cases": rows,
})
Path("backend.json").write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
```

> **跨后端对比注意事项**
> - 必须对**完全相同的原始 `case` 字典**（含一致的可选 `tools` 与 `add_generation_prompt` 字段）调用 `toklatch.case_id(case)`。
> - 工具仅对比已导出的快照，无法逆向还原闭源托管 API 服务端隐藏的内部提示词拼接逻辑。
> - 切勿将**不同词表（Vocabulary）**下的 `token_ids` 当作语义等价对比——本工具执行的是严格的输入回归一致性校验。

## CI 持续集成门禁

在 GitHub Actions 中无需安装任何第三方依赖即可作为 PR 门禁运行：

```yaml
# .github/workflows/prompt-check.yml
name: Prompt Template Gate
on: [pull_request]

jobs:
  verify-chat-snapshots:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: 校验对话模板黄金快照一致性
        run: python toklatch.py compare snapshots/golden.json snapshots/candidate.json
```

## 能力边界与注意事项

- **仅证明观测用例的输入一致性**：快照匹配仅证明在所测固定用例上渲染文本与 Token ID 完全相等，不等价于模型生成行为一致、输出质量评估或 KV Cache 可复用证明。
- **内置 HF 适配器适用范围**：内置 `capture` 面向纯文本对话及 JSON 兼容的 `tools` 定义，不覆盖所有多模态 `Processor`、未知自定义关键字参数或托管平台私有序列化。验证特定推理后端时，必须由该后端真实导出分词结果。
- **敏感提示词隐私安全**：快照文件中包含明文提示词与完整 Token 序列。**切勿直接公开包含真实用户会话或业务机密提示词的快照**；本仓库 `examples/` 中的全部样例均为本地纯合成数据。

## 开源许可

本项目采用 [Zero-Clause BSD (`0BSD`)](LICENSE) 许可证发布。
