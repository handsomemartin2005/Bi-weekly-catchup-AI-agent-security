# M1 Pipeline Composition Overlay

基线版本 `1.0.0-design.2`；组合版本 `1.0.0-composition.1`；D-02 已于 2026-11-17 获用户批准。

本目录当前仅新增 `pipeline_manifest.yaml` 设计配置，不包含检测器或 loader 实现。为保持原始交付的完整性，原 manifest、DETECTION_POLICY、303 个二级文件、8 个跨类文件、4 个 validator 定义文件仍位于 `../sources/agent_privacy_m1_dictionary_v1/dictionary/`，没有复制后修改或覆盖源 ZIP。

`source_root` 相对于 pipeline_manifest 所在目录解析；文件条目的 path、referenced_by 相对于 source_root。Phase 0 loader 必须将解析后的路径限制在该固定根内，再核对版本/哈希，不能接受任意外部路径。固定执行顺序为：

`REGEX → DICTIONARY → CONTEXT → VALIDATION → CROSS_CATEGORY_LINKAGE → MULTI_LABEL_MERGE`。

登记内容为：8 个 cross 文件（含 rule_id/类别/版本/哈希）、4 个 validator 定义文件、8 个有定义的 validator ID 以及 3 个被引用但缺定义的 ID。源文件无内置 version 时 `declared_file_version=null`，artifact_version 继承 M1 manifest 1.0.0 并标记来源。所有实现尚未开始，implementation_version/implementation_sha256 均为 null。

`valid_calendar_date`、`calendar_date_parse`、`iban_country_length` 明确 UNRESOLVED，文件/定义版本/hash 也为 null，不虚构来源。缺少定义或可执行 validator 时，候选必须 UNKNOWN/CANDIDATE，不能 PASS 或借此 CONFIRMED。声明了算法说明不等于 validator 已实现。

跨类别阶段仅增加带来源和置信度的关系候选，不凭共现断言同一人。词表匹配与最终二级确认分离；确认必须有独立子类消歧依据，原 C1–C9 与多标签政策不变。对应接口模型为 `DATA_SCHEMA` 中的 PipelineManifest；本轮静态核对不代表该流水线已可执行。
