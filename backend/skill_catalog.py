"""Maintain the Chinese skill index and compare a pinned OceanMind checkout."""
import argparse
import ast
import hashlib
import re
import subprocess
from pathlib import Path

from .react_agent.skill_catalog import CATALOG, CATEGORIES, ROOT, ROWS, analysis_entries


def render():
    lines = ["# Pisces-Agent 技能目录", "", "从研究问题找到本地执行入口或 OceanMind 方法原文。"
             "「已接入」可以按规程执行，「已验证」的适用范围见具体算例，「仅参考」可用于了解方法。",
             "", f"OceanMind 固定版本 `{CATALOG['upstream_commit']}`。", ""]
    for category in CATEGORIES:
        lines.extend([f"## {category}", "", "| 名称与来源 | 状态 | 适用问题 | 所需数据 | 预期产物 |",
                      "| --- | --- | --- | --- | --- |"])
        for r in ROWS:
            if r['category'] != category:
                continue
            link = r.get('path') or r['reference_path']
            source = r['source']
            if 'reference_path' in r:
                source = f"[OceanMind 原文]({r['url']})"
            lines.append(f"| [{r['name']}]({link}) · {source} · `{r['id']}` | {r['status']} | "
                         f"{r['question']} | {r['data']} | {r['output']} |")
        lines.append("")
        for r in ROWS:
            if r['category'] != category or 'entry' not in r:
                continue
            e = r['entry']
            invocation = e.get('endpoint') or f"{e['tool']}(name={e['name']!r}" + (
                f", topic={e['topic']!r})" if 'topic' in e else ")")
            lines.append(f"- **{r['name']}** · `{invocation}`")
            for link in r.get('adaptations', []):
                lines.append(f"  - 适配 `{link['id']}` 的范围为{link['scope']}。")
            if v := r.get('verification'):
                lines.append(f"  - {v['scope']} 复跑命令为 `python -m unittest {v['test']}`。")
        lines.append("")
    lines.extend(["## 维护方法", "", "在仓库根目录使用项目 Python 运行以下命令。", "",
                  "1. 在自建技能下编写规程，在 `skills/catalog.json` 登记一个主分类、真实入口、所需工具和中英文关键词。变量与地域变体优先沿用同一专题。",
                  "2. 适配 OceanMind 时保留上游快照，另建本地规程，在 adaptations 写入上游 ID 和已覆盖范围。"
                  "固定超阈值事件与按多年同期基准判定的海洋热浪分别登记。",
                  "3. 运行 `python -m backend.skill_catalog build` 更新此页，再运行 `python -m backend.skill_catalog check`。"
                  "如本机存在 skills/oceanmind-upstream，检查会同时核对其完整 ID 集与文件摘要。",
                  "4. 用 `python -m backend.skill_catalog diff --repo /path/to/OceanMind --commit <40位提交号>` "
                  "列出新提交与目录的差异及关联专题。复核后更新固定链接、摘要和本机快照，再生成目录。",
                  "5. 晋升已验证时登记可复跑的测试名称和实际断言范围。例如均匀流断面反向应反号，"
                  "同月距平应核对分组、单位与目标减基准的数值。上游版本更新独立于本地验证状态。"])
    return "\n".join(lines) + "\n"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check():
    from backend.api.main import app
    from backend.react_agent.agent import build_agent, new_task

    registered = set()

    class Inventory:
        def decide(self, context):
            registered.update(tool["name"] for tool in context["tools"])
            return {"action": "finish", "answer": "目录检查"}

    build_agent(Inventory(), {}, ocean_skill=True)(new_task("检查技能入口"))
    routes = {f"{method} {route.path}" for route in app.routes for method in getattr(route, "methods", [])}
    refs = {r['id']: r for r in ROWS if r['source'] == 'OceanMind'}
    require(len({r['id'] for r in ROWS}) == len(ROWS), "重复的技能 ID")
    keys = [key for key, _ in analysis_entries()]
    require(len(set(keys)) == len(keys), "重复的加载入口")
    commit = CATALOG['upstream_commit']
    require(re.fullmatch('[0-9a-f]{40}', commit), "上游提交号无效")
    for r in ROWS:
        ident = r['id']
        require(r['category'] in CATEGORIES and all(r.get(k) for k in ('name','question','data','output','keywords')), ident)
        if ident in refs:
            require(r['status'] == '仅参考' and 'entry' not in r and 'path' not in r, ident)
            require(r['url'] == f"https://github.com/YangLabHKUST/OceanMind/blob/{commit}/skills/{ident}/SKILL.md"
                    and re.fullmatch('[a-f0-9]{64}', r['sha256']), ident)
            name = ident.replace('_', '-')
            require(r['reference_path'] == f"oceanmind-ant/{name}/SKILL.md", ident)
            converted = (ROOT / r['reference_path']).resolve()
            require(converted.is_relative_to(ROOT / 'oceanmind-ant') and converted.is_file()
                    and f"\nname: {name}\n" in converted.read_text(encoding='utf-8'), ident)
            continue
        require(r['source'] == 'Pisces' and r['status'] in ('已验证','已接入'), ident)
        path = (ROOT / r['path']).resolve()
        require(path.is_relative_to(ROOT) and path.is_file()
                and all(not path.is_relative_to(ROOT / folder) for folder in ('oceanmind-upstream', 'oceanmind-ant')), ident)
        entry = r['entry']
        if entry.get('tool'):
            require(entry['tool'] == 'load_analysis_skill' and entry['tool'] in r['required_tools']
                    and set(r['required_tools']) <= registered, ident)
        else:
            require(entry['service'] == 'report' and entry['endpoint'] in routes, ident)
        for link in r.get('adaptations', []):
            require(link['id'] in refs and link['scope'].strip(), ident)
        if r['status'] == '已验证':
            v = r['verification']
            module, cls, method = v['test'].rsplit('.', 2)
            tree = ast.parse((ROOT.parent / (module.replace('.', '/') + '.py')).read_text())
            require(v['scope'] and any(isinstance(c, ast.ClassDef) and c.name == cls and
                    any(isinstance(m, ast.FunctionDef) and m.name == method for m in c.body) for c in tree.body), ident)
    mirror = ROOT / 'oceanmind-upstream'
    if mirror.exists():
        actual = {p.parent.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in mirror.glob('*/SKILL.md')}
        require(actual == {i: r['sha256'] for i, r in refs.items()}, "上游快照与目录不一致")
    require((ROOT / 'README.md').read_text() == render(), "请重新生成 README")
    print(f"目录一致：{len(ROWS)-len(refs)} 项本地，{len(refs)} 项参考；本机快照{'已核对' if mirror.exists() else '未安装'}。")


def diff(repo, commit):
    require(re.fullmatch('[0-9a-f]{40}', commit), "请提供完整 Git 提交号")
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args])
    paths = git('ls-tree', '-r', '--name-only', commit, 'skills').decode().splitlines()
    updated = {p.split('/')[1]: hashlib.sha256(git('show', f'{commit}:{p}')).hexdigest()
               for p in paths if re.fullmatch(r'skills/[^/]+/SKILL\.md', p)}
    require(updated, "指定提交没有上游规程")
    current = {r['id']: r['sha256'] for r in ROWS if r['source'] == 'OceanMind'}
    for label, ids in [('新增', updated.keys()-current.keys()), ('变更', {i for i in current.keys() & updated.keys()
                      if current[i] != updated[i]}), ('移除', current.keys()-updated.keys())]:
        print(f"{label} {len(ids)} 项")
        for ident in sorted(ids):
            links = [r['id'] for r in ROWS if any(a['id'] == ident for a in r.get('adaptations', []))]
            print(f"  {ident}  关联专题 {'、'.join(links) or '无'}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('build', 'check'):
        commands.add_parser(name)
    comparison = commands.add_parser('diff')
    comparison.add_argument('--repo', type=Path, required=True)
    comparison.add_argument('--commit', required=True)
    args = parser.parse_args()
    if args.command == 'build':
        (ROOT / 'README.md').write_text(render(), encoding='utf-8')
    elif args.command == 'check':
        check()
    else:
        diff(args.repo, args.commit)
