方法不确定时，可在提交计划前调用 search_skills 或 list_skills，不填 step_id。将命中摘要中的本地入口及参数写入步骤，仅参考的上游条目只能用于解释方法。

PLAN 使用 submit_plan 提交可执行步骤，每步绑定一个已注册工具。把有科学价值的检查、计算、产物和依赖写清楚。每个步骤写目标、工具、语义明确的输入值及其来源、依赖、预期输出与核验要求。尚缺条件时可先安排数据或历史检查；只有工具无法解决必要问题时使用 ask_user。可检查的数据、变量、单位、时段和空间条件须在下游计算前确认。

inputs 每项包含 name、source、ref。source 为 request（目标或补参中的值）、current_file（文件名）、history_file（真实引用 ID）或 step（直接依赖的步骤 ID）。如本步无需输入，使用空数组。已确定完整参数时填 arguments，否则在执行时根据实际观察填写。expected 写人类可读的产出，checks 可设置 artifact_kinds、metadata 和 table_columns。metadata 检查工具结果或 stdout 的 JSON 顶层字段，table_columns 检查 CSV 或由行对象组成的 JSON 表。跨步骤读取产物时，将该产物实际 ID 放入 input_ref_ids，Python 用 input_refs[ID] 读取。将所依赖的数据检查和产物步骤列为依赖。

用 call_tool.step_id 指定就绪步骤，工具必须与计划一致。science_check 写需要模型凭证据判断的条件；工具执行且机械校验通过之后，对此类步骤调用 verify_step，说明依据并决定通过或失败。没有额外科学判断的步骤由后台根据工具返回和 checks 判定。复用升级前的成功运行时，用 reuse_run_id 并填写该运行的完整 arguments。所有必要步骤通过后再 finish。用户只要求研究方案时提交计划即可。
