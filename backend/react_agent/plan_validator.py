"""Validate the graph and tool bindings before a planned call can run."""
from pydantic import ValidationError


def checked_arguments(tool, arguments, tools, files, refs, dependency_artifacts=()):
    try:
        params = tools[tool][1].model_validate(arguments).model_dump()
    except ValidationError as error:
        message = "; ".join(
            f"{'.'.join(map(str, issue['loc'])) or '参数'} {issue['msg']}"
            for issue in error.errors(include_input=False, include_url=False)
        )
        raise ValueError(f"{tool} 参数无效。{message}") from None
    unavailable = set(params.get("input_ref_ids", ())) - set(refs) - set(dependency_artifacts)
    if unavailable:
        raise ValueError(f"{tool} 引用了未授权或未完成前置步骤的文件。")
    if set(params.get("files", ())) - files:
        raise ValueError(f"{tool} 的 files 必须使用本轮文件名。")
    return params


def validate_steps(steps, tools, files, refs):
    by_id = {step.id: step for step in steps}
    if len(by_id) != len(steps):
        raise ValueError("计划中的步骤 ID 必须唯一。")
    for step in steps:
        if step.tool not in tools:
            raise ValueError(f"{step.id} 使用了未注册的工具。")
        if len(set(step.depends_on)) != len(step.depends_on) or set(step.depends_on) - by_id.keys():
            raise ValueError(f"{step.id} 的依赖必须是不重复的有效步骤 ID。")
        for item in step.inputs:
            available = {"current_file": files, "history_file": refs, "step": step.depends_on}
            if item.source != "request" and item.ref not in available[item.source]:
                raise ValueError(f"{step.id} 的输入 {item.name} 缺少有效来源。")
        if step.reuse_run_id and step.arguments is None:
            raise ValueError(f"{step.id} 复用运行时须提供原来的完整参数。")

    ordered = []
    pending = set(by_id)
    while pending:
        ready = [step for step in steps if step.id in pending and not (pending & set(step.depends_on))]
        if not ready:
            raise ValueError("计划步骤存在循环依赖。")
        ordered.extend(ready)
        pending.difference_update(step.id for step in ready)
    return ordered
