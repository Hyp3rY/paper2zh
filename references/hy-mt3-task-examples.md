# Hy-MT3 翻译任务指令示例（本地备份）

本文件是 paper2zh 的离线参考，保证 GitHub / ModelScope 不可访问时仍能按官方任务模板
构造 prompt。

- 来源：<https://github.com/Tencent-Hunyuan/Hy-MT3>
- 模型页：<https://www.modelscope.cn/models/Tencent-Hunyuan/Hy-MT3-7B>
- 抓取日期：2026-12-02
- 版权归腾讯混元团队所有；示例按官方 README 原样备份，仅作任务模板参考。

> 注意：`source_lang` / `target_lang` 都使用语言全称；中文 prompt 用中文全称，
> 英文 prompt 用英文全称。Hy-MT3 没有默认 system prompt。

## 官方任务示例

| Type | Chinese prompt | English prompt |
|---|---|---|
| **Default Translation** | 将以下文本翻译为 `{target_lang}`，注意**只需要输出翻译后的结果，不要额外解释**：<br><br>`{source_text}` | Translate the following text into `{target_lang}`. Note that you should **only output the translated result without any additional explanation**:<br><br>`{source_text}` |
| **Terminology** | *参考下面的翻译：*<br>`{text}` 翻译成 `{text}`<br>`{text}` 翻译成 `{text}`<br>`{text}` 翻译成 `{text}`<br>将以下文本翻译为 `{target_lang}`，注意**只需要输出翻译后的结果，不要额外解释**：<br><br>`{source_text}` | *Reference the following translations:*<br>`{text}` translates to `{text}`<br>`{text}` translates to `{text}`<br>`{text}` translates to `{text}`<br><br>Translate the following text into `{target_lang}`. Note that you must **ONLY output the translated result without any additional explanation**:<br><br>`{source_text}` |
| **Style** | 请将以下文本翻译为 `{target_lang}`。<br>注意翻译的风格要严格符合【**`{target_style}`**】<br><br>`{source_text}` | Please translate the following text into `{target_lang}`. Note that the translation style must strictly conform to [**`{target_style}`**]:<br><br>`{source_text}` |
| **Personalization** | *【待翻译文本】*<br>`{source_text}`<br><br>*【翻译任务】*<br>1、**`{user_preferences}`**<br>2、**`{user_preferences}`**<br>3、……<br>4、将【待翻译文本】翻译为 `{target_lang}`。 | *[Source Text]*<br>`{source_text}`<br><br>*[Translation Tasks]*<br>1. **`{user_preferences}`**<br>2. **`{user_preferences}`**<br>3. ...<br>4. Translate the [Source Text] into `{target_lang}`. |
| **Delimiters** | 请将以下文本准确翻译为 `{target_lang}`。<br>你必须在译文中**保留等量的分隔符，绝对不可遗漏、转义或翻译该符号，并注意分隔符的位置**。<br><br>`{source_text}` | Please accurately translate the following text into `{target_lang}`.<br>You must **retain the exact same number of delimiters in the translation. Strictly do not omit, escape, or translate these symbols, and pay close attention to their placement**.<br><br>`{source_text}` |
| **Structured Data 1** | *# 任务目标*<br>将下方 `{source_text}` 中的 `{format_type}` 格式数据翻译为 `{target_lang}`。<br><br>*# 严格约束*<br>1. **结构锁定**：绝对保持原有的 `{format_type}` 数据结构、缩进和层级完全不变。<br>2. **选择性翻译**：仅翻译面向用户展示的可见文本内容。<br>3. **禁止修改**：**严禁**翻译或更改任何代码标签、键名 (Key)、变量占位符（如 `{{var}}`、`${var}`、`%s`、`%d` 等）或代码属性。<br><br>*# 数据输入*<br>`{source_text}` | *### Task*<br>Translate the user-facing text within the following `{format_type}` data into `{target_lang}`.<br><br>*### Strict Rules*<br>1. **Structure Preservation:** You MUST preserve the original `{format_type}` data structure, nesting, hierarchy, and indentation exactly as they are.<br>2. **Selective Translation:** Translate ONLY the visible, user-facing text content/values.<br>3. **Strict Non-Translation:** NEVER translate or alter code tags, keys, properties, object names, or variable placeholders. Leave them exactly in their original English/code form.<br><br>*### Source Data*<br>`{source_text}` |
| **Structured Data 2** | *【背景信息】*<br>`{background_text}`<br><br>请结合背景信息将以下文本翻译为 `{target_lang}`。<br><br>*【待翻译文本】*<br>`{source_text}` | *[Background Information]*<br>`{background_text}`<br><br>Please translate the following text into `{target_lang}`, taking the provided background information into consideration.<br><br>*[Source Text]*<br>`{source_text}` |

## paper2zh 固定模式（v1）

`local` 检测到模型名包含 `hy-mt3` 时，固定按下面的顺序拼 user prompt：

```text
参考下面的翻译：
{term1} 翻译成 {value1}
{term2} 翻译成 {value2}
...

以下词不翻译、原样保留：
{keep1}、{keep2}、...

【上下文，仅用于理解，不要翻译】
上一段末尾（只用于理解，不要翻译）：
{previous_tail}
下一段开头（只用于理解，不要翻译）：
{next_head}

【格式要求】原文中的 $...$ 必须原样保留，数量与顺序不变；本段公式：{formula1}；{formula2}。只翻译当前段，不要解释，不要重复上下文。

将以下文本翻译为简体中文，注意只需要输出翻译后的结果，不要额外解释：

{source_text}
```

只有对应内容存在时才出现该块：

- 术语：最多 15 个，按长度优先；
- 禁译词：最多 30 个；
- 上一段上下文：最多 140 字符；
- 下一段上下文：最多 100 字符；
- 公式：最多 20 个；
- 没有术语/禁译/上下文/公式时，退化为官方 Default Translation 单块；
- `system` 固定为空字符串，不发自定义 system prompt；
- 目标语言固定写 `简体中文`。

这属于：

```text
官方 Terminology 模板
+ paper2zh 的公式/禁译/上下文附加约束
+ 官方 Default Translation 结尾
```

不是官方 Personalization/Structured Data 模板的严格实现。

### 采样参数

| 参数 | 值 |
|---|---|
| `temperature` | `0.7`（用户显式传非默认 `--temperature` 时尊重用户值） |
| `top_p` | `0.6` |
| `top_k` | `20` |
| `repetition_penalty` | `1.05` |
| `max_output_tokens` | `4096` |

LM Studio 原生接口不支持 `repetition_penalty` / `reasoning` 时，脚本会自动移除这些
可选字段后重试，不影响翻译。

### 修改约定

这份结构是 **v1 契约**：

- 改 `scripts/translate.py` 的 `_hy_mt3_prompt()`，必须同步本节；
- 改本节，必须同步 `_hy_mt3_prompt()`；
- 不要把论文专用术语写进 prompt 构造函数；
- 术语、禁译、公式数量上限若调整，也要改本节。

## 备注

- 本文件只覆盖 prompt 模板，不包含模型权重、评测数据或完整 README；
- 如果官方模板更新，以来源链接为准，再同步本文件；
- 不需要联网也能阅读本文件；`SKILL.md` 优先引用它。
