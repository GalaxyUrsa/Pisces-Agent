#!/bin/bash
set -o pipefail
cd "$(dirname "$0")/../.." || exit 1

python=".venv/bin/python"
if [[ ! -x "$python" ]] || ! "$python" -c 'from backend.rag.evidence_index import DATABASE; raise SystemExit(not DATABASE.is_file())' 2>/dev/null; then
  printf '缺少虚拟环境或索引，请按 backend/rag/README.md 初始化。\n' >&2
  exit 1
fi

printf '海洋知识 RAG\n输入问题后按回车。输入 exit 或按 Ctrl+D 退出。\n'
while IFS= read -r -e -p 'RAG> ' question; do
  case "$question" in
    exit) break ;;
    '') continue ;;
  esac
  "$python" -m backend.rag.ocean_rag ask -- "$question" | "$python" -c '
import json
import sys

raw = sys.stdin.read()
if raw:
    result = json.loads(raw)
    print(result["answer"])
    for source in result["citations"]:
        print(f"[{source['"'"'label'"'"']}] {source['"'"'document_id'"'"']} {source['"'"'document_version'"'"']} · {source['"'"'location'"'"']}")
        print(source["url"])
' || printf '本次问答未完成，可以继续输入问题。\n' >&2
  printf '\n'
done
