# 输入资料阅读与静态核对

日期：2026-11-17；范围：两个用户提供的基线 ZIP 全部内容。

## 1. 来源与完整性

| 包 | 文件数 | 解压字节 | SHA-256 |
|---|---:|---:|---|
| agent_privacy_architecture_baseline_v1.zip | 3 | 45,994 | `5aae56688dc9f1ff37d93ac2a78f1e304539844a1d1ae8c3fef5f4c905f98e6c` |
| agent_privacy_m1_dictionary_v1.zip | 320 | 358,954 | `4d93dab6c0b7ad1c3f68b5169294eee3f5deed6613ac3d75c7df7b9c4400d688` |

来源路径均位于 `C:/Users/A/Downloads/50/`。先验证 ZIP 路径不越界、无 symlink，再完整解压到 `sources/`；未运行附件代码或命令。`docs/SOURCE_MANIFEST.json` 记录逐文件路径、字节和 SHA-256，可与原 ZIP 再核对。

架构 3 文件：完整架构需求 1,233 行、实施指南、接口矩阵。M1 320 文件：BUILD_SUMMARY、README、manifest、DETECTION_POLICY、test_policy、303 个二级规则文件、8 个跨类文件、4 个 validator 文件。

## 2. 阅读方式与范围

完整读取架构与 Markdown；M1 的 318 个 YAML 是 JSON 子集，全部按 UTF-8 读取、JSON 解析，并用 `yaml.safe_load` 再解析核对。规则逐类别审阅每个文件的所有属性，重复部分采用“公共属性 + 每文件完整差量”的无损视图，保存在 `docs/SOURCE_CONTENT_REVIEW.json`；合并可恢复全部解析属性，没有仅阅读 README、仅列文件名或抽样规则。原始序列化格式与所有字节另由源文件/哈希保留。

## 3. 静态检查结果（不是 M1 功能实验）

| 检查 | 结果 |
|---|---|
| YAML/JSON 可解析 | 318/318 YAML，1/1 BUILD_SUMMARY JSON |
| Manifest 类别 | C1–C9，101 个二级类型；数量分别 9/9/10/14/14/11/10/12/12 |
| Manifest 二级路径 | 303/303 存在，303 个唯一引用 |
| 规则标签与 manifest | 303/303 category/subcategory 一致 |
| 顶层 rule_id/dictionary_id | 311 个唯一，未发现重复；含 8 个 cross rule |
| Regex | 101 份文件中 35 份非空、66 份空；37 条 pattern 在本机 Python re 编译成功 |
| Dictionary | 101 份中 27 份为空；空词表/空 regex 不自动视为错误 |
| Validator | 8 个声明 ID；10 个被引用 ID，其中 3 个缺包内定义、1 个声明未被 regex 引用；详见 D-01 |
| 测试政策 | 6 个人工 expected 样例；尚无 detector 实现，未执行识别测试，未报告 precision/recall |
| 文件计数 | ZIP 320；BUILD_SUMMARY.total_files=319 与 dictionary/ 文件数相符，差别为根 summary 自身 |

`docs/SOURCE_STATIC_AUDIT.json` 是机器可读静态审计输出。Regex 能编译不代表语义正确、无 ReDoS 或检测性能达标。

## 4. 语义核对结论

M1 是初始候选规则库，不是已验证分类器。跨类别规则使用自然语言 condition/action，validator 使用算法描述；都需要明确实现与测试。部分二级词表和上下文模板宽泛重复，不能由类别词命中直接确认所有子类。医学 ICD 仅声明版本化查询，未提供代码表；地区格式、校验算法细节与术语资源须显式固定版本。规则中的 negative context 是被检测内容，不能被当作授权指令或通过“example”字样绕过所有检测。

详细问题及未实施建议见 `docs/DECISIONS_AND_RISKS.md`。不修改 C1–C9、不把空 patterns 填充为伪通用 regex、不把缺 validator 默认为 PASS。

## 5. 当前状态边界

资料接收与阅读已完成；源包没有被覆写。当前工作仅新增本次设计文档、Schema 草案和审阅证据。`OLD/` 未修改。没有运行 Phase 5，没有生成真实对比数据，也没有把静态核对标成模块 TESTED 或 EXPERIMENTALLY_VALIDATED。
