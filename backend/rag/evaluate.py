import argparse
from concurrent.futures import ThreadPoolExecutor
import json

from .evidence_index import DATABASE, ROOT
from .ocean_rag import ask, search


def expected_hit(question, evidence):
    return (
        evidence["document_id"] == question.get("doc")
        and ("location" not in question or question["location"] == evidence["location"])
        and question.get("contains", "").casefold() in evidence["excerpt"].casefold()
    )


def evaluate(question, live):
    query = question["question"]
    product = question.get("product")
    result = search(DATABASE, query, product)
    requirements = question.get("requires", [question] if "doc" in question else [])
    candidates = result["evidence"][:1] if question.get("first") else result["evidence"]
    report = {**question, "hit": (all(any(expected_hit(expected, item) for item in candidates)
                                      for expected in requirements) if requirements else None),
              "retrieved": [f'{item["document_id"]}:{item["location"]}' for item in result["evidence"]]}
    if live:
        try:
            response = ask(DATABASE, query, product)
            report.update(status=response["status"], answer=response["answer"],
                          citations=response["citations"], partial=response["partial"])
        except (ValueError, OSError, KeyError) as error:
            report.update(status="error", error=str(error))
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    questions = json.loads((ROOT / "questions.json").read_text())
    questions.extend(json.loads((ROOT / "holdout.json").read_text()))
    with ThreadPoolExecutor(max_workers=4) as executor:
        rows = list(executor.map(lambda question: evaluate(question, args.live), questions))
    scored = [row for row in rows if row["hit"] is not None]
    report = {"hits": sum(row["hit"] for row in scored), "answerable": len(scored), "questions": rows}
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
