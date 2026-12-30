<div align="center">

<img src="assets/banner.zh-CN.svg" width="960" alt="TokLatch · 找出模板变动后第一个不同的词元。">

**替换聊天模板或分词器前，逐项比较渲染文本和词元 ID。**

<img src="assets/badges.zh-CN.svg" height="22" alt="TokLatch 0.1.2 · Python · 标准库 · Ruff">

[English](README.md) · **简体中文** · [CI](https://github.com/llwwx/TokLatch/actions/workflows/ci.yml) · [许可](LICENSE)

[为什么需要 TokLatch？](#为什么需要-toklatch) · [快速上手](#快速上手) · [解读结果](#解读结果) · [输入、输出与退出码](#输入输出与退出码) · [发布前验证](#发布前验证)

</div>

**一分钟核算上下文余量** · 工具调用的提示词渲染后，还能为回答留出多少空间？在仓库根目录用 Python 3.10+ 检查合成快照，无需模型和分词器。

```bash
python toklatch.py budget examples/reference.json --context 24 --reserve 4
```

```text
Token budget FAILED  cases=4  failed=1  prompt_limit=20
  tool_schema: tokens=21 remaining=-1 issues=context_overflow
```

预期退出 `1`。预留 4 个 Token 后可输入 20 个，工具用例实际需要 21 个，超出 1 个。这里只核算采集到的输入。检查文本和 ID 是否一致，另用 `compare`。

## 为什么需要 TokLatch？

在大模型工程实践中，**你编写的 `messages` 字典并不是模型真正接收到的输入**。中间经过了 Jinja `chat_template` 渲染、工具调用 JSON Schema 序列化、特殊控制符切分以及 `add_generation_prompt` 拼接。

以下常见变更极易引入**静默提示词退化（Silent Prompt Regression）**且不会抛出任何异常：
- **升级 `transformers` 或 `tokenizers` 版本**：空白符裁剪规则（`{%- ... -%}`）或特殊 Token 拆分行为发生细微变化。
- **修改 Jinja 对话模板**：多轮对话或工具调用分支漏掉 `<assistant>` 生成起始标记、换行符或 `<end>` 闭合符。
- **跨推理引擎迁移**（Hugging Face ↔ `vLLM` ↔ `llama.cpp` ↔ `SGLang`）：不同后端对同一套对话输入渲染出的实际字符或 Token ID 不一致。

TokLatch 在 CPU 上离线锁定**字符串 + Token ID** 双层精确一致性，第一时间定位首个差异位置。

### 核心工程特性

- **零依赖核心对比**：快照校验、差异定位与终端彩色树形报告 **100% 仅依赖 Python 3.10+ 标准库**，单文件实现（`toklatch.py`），易于审计与内嵌。
- **文本与 Token 双层独立定位**：纯文本差异与纯 Token ID 差异（例如特殊标记被当作普通文本切分 vs. 单个特殊 Token）分别独立报告零基偏移（`char[i]`、`token[i]`）及上下文片段。
- **SHA-256 输入防篡改锁（`case_id`）**：对每条原始测试用例计算规范化 JSON 的 SHA-256 摘要，严格拒绝缺失用例或测试输入被静默修改后的“假阳性通过”。
- **离线安全与不可变输出**：本地 Hugging Face 采集强制启用 `local_files_only=True` 与 `trust_remote_code=False`（禁止加载远程自定义代码）；`--out` 拒绝覆盖已有快照，且不提供任何可能掩盖退化的自动修复（Auto-fix）选项。

<p align="center">
  <img src="assets/concept.zh-CN.svg" width="960" alt="少一个助手标记，模型输入随之改变">
</p>

## 快速上手

仅需 Python 3.10+，无需第三方依赖。先运行仓库中的合成快照：

```bash
git clone https://github.com/llwwx/TokLatch.git
cd TokLatch
python toklatch.py compare examples/reference.json examples/altered.json --color never
```

实际输出摘要：

```text
Result: FAILED · 2 passed, 2 differed (4 total)
```

预期退出码 `1`：`generate` 和 `multi_turn` 两个用例缺失 assistant 生成引导标记；`completed` 与 `tool_schema` 完全一致。工具会同时定位首个不同字符和 Token 索引。

安装为 CLI，或直接在干净的相同快照上验证：

```bash
python -m pip install .
toklatch compare examples/reference.json examples/reference.json
toklatch inspect examples/reference.json --case tool_schema
```

相同快照比较退出码为 `0`。若只需要机器可读结果，追加 `--json`。本地 Hugging Face 分词器采集需要可选的 `.[hf]` 扩展（见后文）。

<p align="center">
  <img src="assets/demo.zh-CN.svg" width="960" alt="快照比较 · generate 用例">
</p>

## 解读结果

先确认两份快照来自同一请求。如果 `case_id` 不同，该用例会标为 `different_input`，不再比较字符与词元偏移。

```python
from toklatch import compare, load_json

diff = compare(load_json("examples/reference.json"), load_json("examples/altered.json"))
case = next(c for c in diff["cases"] if c["name"] == "generate")
assert case["text_diff"]["index"] == 43
assert case["token_diff"]["index"] == 7
```

安装后可将这条命令加入 CI，检查示例是否通过。

```bash
python -m unittest discover -s tests -p test_toklatch.py
```

## 输入、输出与退出码

| 项目 | 约束 |
| --- | --- |
| `schema_version` | 必须为整数 `1`，不能用布尔值或小数代替。 |
| `name` / `case_id` | 用例名唯一，输入摘要为 64 位小写十六进制字符串。 |
| `token_ids` | 一维非负整数数组，顺序参与比较。 |

`0` 成功 · `1` 存在差异、缺少用例或超出预算 · `2` 输入无效或输出路径错误。

示例报告中的部分字段

```json
{"schema_version": 1, "left": "reference", "right": "altered", "match": false}
```

### 比较模板修改前后的长度

```bash
python toklatch.py budget examples/reference.json --context 32 --reserve 8 --baseline examples/altered.json --max-growth 0 --json
```

恢复生成标记后，`generate` 和 `multi_turn` 各增加 1 个 Token。两项都能放入上下文，但都超过了此例中允许增加 0 个的限制。每个用例独立判断。对应的 Python API 是 `check_budget(snapshot, context=32, reserve=8, baseline=old, max_growth=0)`。

- `remaining = context - reserve - tokens`。余量为零时正好放下。上下文长度必须为正，预留量在零与上下文长度之间，含两端。
- 传入基线后，即使没有限制增长，用例名缺失或 `case_id` 不一致仍会失败。仅同输入用例给出带符号的 `growth`。非负的 `--max-growth` 需要配合基线使用。
- 终端仅列出失败用例。`--json` 和 `--out NEW.json` 会列出全部用例的计数和问题，省略提示词正文与 Token ID。用例名仍可见。选择预留量时，请自行计入运行环境额外附加的 Token。

## 本地 Tokenizer 采集（可选）

内置样例在本地合成极简 `WordLevel` 分词器词表，不下载任何模型文件、不访问网络：

```bash
python -m pip install ".[hf]"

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
| `toklatch budget` | 核算上下文余量，可限制逐用例长度增长 | `--context N`, `--reserve N`, `--baseline FILE`, `--max-growth N`, `--json`, `--out FILE` |
| `toklatch inspect` | 在终端打印快照用例摘要表，或展开单条用例详情 | `--case NAME`, `--color {auto,always,never}` |

### 确定性退出码（Exit Codes）

| 退出码 | 含义 | 触发条件 |
| :---: | :--- | :--- |
| `0` | **完全一致 / 执行成功** | 两侧用例集合、`case_id` 输入哈希、渲染字符串 `text` 与 `token_ids` 完全一致（或 `budget`、`capture`、`inspect` 成功）。 |
| `1` | **检出回归差异** | 任意用例出现文本差异、Token ID 差异、输入摘要不一致（`different_input`）、单侧缺失用例或超出 Token 预算。 |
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
    rows.append(
        {
            "name": case["name"],
            "case_id": toklatch.case_id(case),  # 锁定完全相同的原始 case 对象摘要
            "text": rendered_text,
            "token_ids": token_ids,
        }
    )

snapshot = toklatch.validate_snapshot(
    {
        "schema_version": 1,
        "label": "custom-backend",
        "cases": rows,
    }
)
Path("backend.json").write_text(
    json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
)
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
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0
        with:
          python-version: "3.12"
      - name: 校验对话模板黄金快照一致性
        run: python toklatch.py compare snapshots/golden.json snapshots/candidate.json
```

## 快照格式（Schema v1）

| 字段 | 约束 |
|---|---|
| `schema_version` | 整数 `1`，不允许布尔值 |
| `label` | 快照版本标签 |
| `cases[].name` | 唯一用例名 |
| `cases[].case_id` | 原始用例的规范化 SHA-256 摘要 |
| `cases[].text` | 实际渲染字符串 |
| `cases[].token_ids` | 非负整数的一维 Token ID 序列，不允许布尔值 |

完整样例：[输入用例](examples/cases.json) · [基线快照](examples/reference.json) · [差异报告](examples/diff.json)。

## 能力边界与注意事项

- **仅证明观测用例的输入一致性**：快照匹配仅证明在所测固定用例上渲染文本与 Token ID 完全相等，不等价于模型生成行为一致、输出质量评估或 KV Cache 可复用证明。
- **内置 HF 适配器适用范围**：内置 `capture` 面向纯文本对话及 JSON 兼容的 `tools` 定义，不覆盖所有多模态 `Processor`、未知自定义关键字参数或托管平台私有序列化。验证特定推理后端时，必须由该后端真实导出分词结果。
- **敏感提示词隐私安全**：快照文件中包含明文提示词与完整 Token 序列。**切勿直接公开包含真实用户会话或业务机密提示词的快照**；本仓库 `examples/` 中的全部样例均为本地纯合成数据。

## 发布前验证

在独立环境中，从干净的仓库根目录运行。完整平台组合见 [CI 配置](.github/workflows/ci.yml)。

```bash
python -m pip install ".[dev]" build "ruff==0.17.8" "transformers==4.57.6" "tokenizers==0.22.2"
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
python -m build
python tools/check_release.py dist
```

## 开源许可

本项目采用 [Zero-Clause BSD (`0BSD`)](LICENSE) 许可证发布。
