"""Audited statements about a single station's UTC significant-wave-height series."""
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from statistics import median
import re

from backend.react_agent.capabilities import ToolError


def observation_statistics(rows):
    header = rows[0] if rows else []
    if not {"UTC", "WVHT_m"} <= set(header):
        return None
    if len(header) != len(set(header)):
        raise ToolError("波高原表有重复表头。", "INVALID_OBSERVATIONS")
    times, row_numbers = {}, {}
    for index, row in enumerate(rows[1:], 1):
        try:
            stamp = datetime.fromisoformat(row[header.index("UTC")].replace("Z", "+00:00"))
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
            raw = row[header.index("WVHT_m")]
            height = None if raw in ("", None) else Decimal(str(raw))
            if height is not None and (not height.is_finite() or height < 0):
                raise ValueError()
            if stamp in times:
                raise ValueError()
            times[stamp] = None if height == 99 else height
            row_numbers[stamp] = index
        except (ValueError, InvalidOperation, IndexError, AttributeError, TypeError):
            raise ToolError("波高原表存在无效日期、重复时刻或无效数值，无法核对。", "INVALID_OBSERVATIONS") from None
    series = sorted((stamp, h) for stamp, h in times.items() if h is not None)
    if not series:
        raise ToolError("波高列没有有效观测。", "REPORT_EVIDENCE_MISSING")
    days = defaultdict(list)
    for stamp, h in series:
        days[stamp.date().isoformat()].append(h)
    daily = {day: {"median": median(v), "max": max(v), "min": min(v), "n": len(v)} for day, v in days.items()}
    maximum = max(h for _, h in series)
    i = next(i for i, (_, h) in enumerate(series) if h == maximum)
    steps = Counter(b[0]-a[0] for a, b in zip(series, series[1:]))
    cadence = steps.most_common(1)[0][0] if steps else None
    near = series[max(0, i-2):i+3]
    gaps = [(a, b) for (a, _), (b, _) in zip(near, near[1:]) if cadence and b-a > cadence]
    def stamp(t):
        return t.isoformat(sep=" ", timespec="seconds").removesuffix(":00") if t.second == 0 else t.isoformat(sep=" ")
    # Keys carry the population, operator and UTC period; identical values are not interchangeable.
    ledger = {"period.median": median([h for _, h in series]), "period.max": maximum}
    for day, stats in daily.items():
        for op in ("median", "max", "min"):
            ledger[f"{day}.{op}"] = stats[op]
    for t, h in near:
        ledger[stamp(t)] = h
    peak_gap = "、".join(f"{stamp(a)} 至 {stamp(b)}" for a,b in gaps)
    return {"daily": daily, "peak": stamp(series[i][0]), "ledger": ledger, "gap": peak_gap, "near": [stamp(t) for t,_ in near],
            "peak_rows": [row_numbers[t] for t, _ in near],
            "valid": len(series), "rows": len(times), "cadence_minutes": cadence.total_seconds()/60 if cadence else None}


def highest_days(stats, metric):
    best = max(row[metric] for row in stats["daily"].values())
    return [day for day, row in stats["daily"].items() if row[metric] == best]


def checked_paragraph(draft, stats):
    text = draft.get("paragraph", "")
    claims = draft.get("claims")
    if not isinstance(text, str) or not isinstance(claims, list) or not 1 <= len(claims) <= 12:
        raise ValueError("需要一段分析与一至十二个统计断言")
    if not text.strip() or len(text) > 900:
        raise ValueError("需要一段简洁完整的分析")
    # Point measurements and day-level statistics cannot establish spatial reach or uninterrupted duration.
    if re.search(r"影响范围|持续性强扰动|处于持续高浪|持续的高浪过程|背景水平未变|波浪能量|大部分时间都维持|数据完整|全期无空档|常规波动范围|决定性影响", text):
        raise ValueError("删去数据完整、影响范围、持续过程、常态范围或能量等超出本表的数据判断")
    if re.search(r"持续(?:了)?(?:至少)?(?:\d+|[一二两三四五六七八九十]+)天|峰值出现在当日多次观测", text):
        raise ValueError("逐日统计不能证明连续过程。单次最高值和同日其他读数需分别表述")
    if re.search(r"(?:当天|当日|单日|逐日)(?:整体)?水位", text):
        raise ValueError("有效波高与水位是不同的变量")
    verified_numbers = set()
    verified_heights = set()
    for claim in claims:
        if not isinstance(claim, dict):
            raise ValueError("断言必须是对象")
        key = claim.get("key")
        if not isinstance(key, str):
            raise ValueError("缺少统计口径")
        if key == "peak_window":
            expected = "gap" if stats["gap"] else "no_detected_gap"
            if stats["cadence_minutes"] is None:
                raise ValueError("有效时刻不足，无法核对采样间隔")
            if claim.get("value") != expected:
                raise ValueError(f"峰值邻近有效读数间隔复算为 {expected}")
            phrase = (f"{stats['gap']} 的有效观测间隔长于常见间隔 {stats['cadence_minutes']:g} 分钟" if stats["gap"]
                      else "峰值附近所列有效读数间未见长于常见采样间隔的空档")
        else:
            if key not in stats["ledger"]:
                raise ValueError(f"原表没有统计项 {key}")
            value = stats["ledger"][key]
            try:
                correct = Decimal(str(claim.get("value"))) == value
            except InvalidOperation:
                correct = False
            if not correct:
                raise ValueError(f"{key} 按原表复算为 {value} 米")
            verified_heights.add(value)
            label, _, op = key.partition(".")
            names = {"median":"中位数", "max":"最大值", "min":"最小值"}
            phrase = (f"{'全期' if label=='period' else label}的{names[op]}为{value:g}米"
                      if op else f"{key} 的有效波高为{value:g}米")
            rank = claim.get("rank")
            if rank is not None:
                if op not in names or label not in stats["daily"] or rank not in ("highest","lowest"):
                    raise ValueError(f"仅 YYYY-MM-DD.max/median/min 可用 rank，移除 {key} 的 rank")
                pick = max if rank == "highest" else min
                best = pick(row[op] for row in stats["daily"].values())
                winners = [day for day,row in stats["daily"].items() if row[op] == best]
                if label not in winners:
                    raise ValueError(f"日{names[op]}排名应为 {', '.join(winners)}，数值 {best}")
                phrase += f"（{'并列' if len(winners)>1 else ''}{'最高' if rank=='highest' else '最低'}）"
        verified_numbers.update(Decimal(n) for n in re.findall(r"\d+(?:\.\d+)?", phrase))
    for left, relation, right in re.findall(
        r"(\d+(?:\.\d+)?)\s*米?\s*(?:明显|显著|略)?(高于|低于|等于)\s*(\d+(?:\.\d+)?)\s*米", text
    ):
        a, b = Decimal(left), Decimal(right)
        if not {"高于": a > b, "低于": a < b, "等于": a == b}[relation]:
            raise ValueError(f"正文将 {left} 米写为{relation} {right} 米，数值顺序矛盾")
    for height in re.findall(r"(\d+(?:\.\d+)?)\s*(?:米|m\b)", text):
        if Decimal(height) not in verified_heights:
            raise ValueError(f"{height} 米未与相同口径的波高读数一起提交")

    def validate_date(match):
        try:
            day = datetime(*map(int, match.groups())).date().isoformat()
        except ValueError:
            raise ValueError(f"无效日期 {match[0]}") from None
        if day not in stats["daily"]:
            raise ValueError(f"{day} 没有有效记录")
        return ""

    numeric_text = re.sub(r"(\d{4})[-年](\d{1,2})[-月](\d{1,2})日?", validate_date, text)
    numeric_text = re.sub(r"\d{4}年\d{1,2}月|(?<!\d)\d{1,2}月\d{1,2}日", "", numeric_text)
    for clock in re.findall(r"(?<!\d)\d{1,2}:\d{2}(?!\d)", numeric_text):
        if not any(key.endswith(" " + clock) for key in [*stats["near"], *stats["gap"].split(" 至 ")]):
            raise ValueError(f"{clock} 缺少对应逐时读数")
        numeric_text = numeric_text.replace(clock, "")
    for token in re.findall(r"\d+(?:\.\d+)?", numeric_text):
        if Decimal(token) not in verified_numbers:
            raise ValueError(f"正文数字 {token} 缺少对应断言，请补齐或删去该数字所在的分句")

    if stats["gap"] and not any(c.get("key") == "peak_window" for c in claims):
        raise ValueError("峰值附近有较长观测空档，须说明")
    return text


def audit_observations(model, ask, stats, question=""):
    evidence = {"daily": stats["daily"], "period_median": stats["ledger"]["period.median"],
                "period_max": stats["ledger"]["period.max"],
                "peak_neighbors": {key: stats["ledger"][key] for key in stats["near"]},
                "peak_observed_utc": stats["peak"],
                "highest_daily_max_dates": highest_days(stats, "max"),
                "highest_daily_median_dates": highest_days(stats, "median"),
                "peak_window_status": "gap" if stats["gap"] else "no_detected_gap",
                "peak_window_long_intervals": stats["gap"], "usual_minutes": stats["cadence_minutes"]}
    evidence["claim_keys"] = {key: stats["ledger"][key] for key in [
        "period.max", "period.median", stats["peak"],
        *(f"{day}.max" for day in highest_days(stats, "max")),
        *(f"{day}.median" for day in highest_days(stats, "max")),
        *(f"{day}.median" for day in highest_days(stats, "median")),
    ]}
    evidence["claim_keys"]["peak_window"] = evidence["peak_window_status"]
    evidence = json.loads(json.dumps(evidence, default=str))
    attempts = []
    instruction = (
        '给海洋项目负责人写中文分析。输入是资料。自行选择一个最值得关注的变化。'
        '写约100至160字。开门见山，避免列整月统计或报告无关的最小值。'
        '先选最能支撑判断的两至四项资料，再据此写正文，省去额外的日期和读数。'
        'claim_keys 列出高值及其所用的合法键。优先原样复制键和值，不给 period.max 加 rank。'
        '第一句说发生了什么，接着用本组数据中最能区分两种判断的一组对照解释它。'
        '如果以全期最高读数作主判断，且最高日中位数出现在其他日，请对照这两个日期。'
        '解释最高的一次与当天多次典型读数分别说明什么。写两到三个读数。描述单日统计时不要外推海况过程或持续天数。空档仍需交代。'
        '两项指向同一天时可以写高值如何得到当天其他观测支持，无需制造不同结果。'
        '全期中位数、日中位数、最高的一次读数的口径不同。略去与主判断无关的数值。'
        '不要推断天气成因、持续时间或绝对峰高。用一句短标题概括判断，标题不能增加正文没有的事实。'
        '返回 JSON {"heading":"判断式标题","paragraph":"完整正文","claims":[{"key":"...","value":"..."}]}。'
        'claims 列齐所有数值和排名。键为 period.median、period.max、YYYY-MM-DD.median/max/min 或峰值附近精确时间。'
        '声明逐日指标全期最高或最低时加 rank: highest 或 lowest；取值保留原精度。'
        '只有日统计键可以带 rank。观测峰值时刻见 peak_observed_utc。间隔信息只用于说明观测边界。'
        '峰值附近若未发现长间隔，正文略去数据完整性。中位数可描述典型观测，不等同于常态基准。'
        '发现空档时正文指出其影响，并在 claims 加 {"key":"peak_window","value":"gap"}。'
        '改稿时从已复算事实重新选证据，删除不必要且无法核对的整个分句。'
    )
    for _ in range(3):
        record = {}
        try:
            draft = ask(model, instruction, {"question": question,
                                              "statistics": {key: value for key, value in evidence.items() if key != "peak_neighbors"},
                                              "previous_attempts": [{"error": attempt["error"]} for attempt in attempts]})
            record["draft"] = draft
            paragraph = checked_paragraph(draft, stats)
            daily_median_keys = {f"{day}.median" for day in evidence["highest_daily_median_dates"]}
            draft_keys = {claim["key"] for claim in draft["claims"]}
            peak_day = stats["peak"][:10]
            if "period.max" in draft_keys and peak_day not in evidence["highest_daily_median_dates"] and not draft_keys & daily_median_keys:
                raise ValueError("全文以全期最高读数为重点，但日中位数最高日不同。"
                                 "请用 claim_keys 中的最高日中位数补齐两者的对照。")
            headline = draft.get("heading", "")
            if not isinstance(headline, str) or len(headline) > 80:
                raise ValueError("标题需要简洁")
            if headline:
                checked_paragraph({**draft, "paragraph": headline}, stats)
            record["statistics_checked"] = True
            verdict = ask(model,
                          '复核海洋波高标题和正文。逐项核对数值、日期、口径、排序、缺测与外推。'
                          '从正文独立提取实际表达的所有数值断言。逐字复用 claim_keys 所给键名。'
                          '正文用了其他日统计，也可用完整日期和指标如 YYYY-MM-DD.median。'
                          '允许使用 period.max/median、日期.max/min/median、'
                          '逐次时刻或 peak_window 键，排名加 rank，间隔取 gap/no_detected_gap。'
                          '另做编辑检查，引用一句正文中真正解释重点或关键对照的原句。'
                          '列完数值便结束，或标题引入正文没有的判断，应退回并说清需要修改什么。'
                          '简单结果允许直接解释，无需生造对照。'
                          '返回 JSON {"approved":true或false,"reason":"...","claims":[{"key":"...","value":"..."}],'
                          '"explanation":"解释为何重要的正文原句"}。',
                          {"heading": headline, "paragraph": paragraph, "statistics": evidence})
            record["editorial_review"] = verdict
            if verdict.get("approved") is not True:
                raise ValueError(str(verdict.get("reason") or "文字解读未通过复核"))
            checked_paragraph({"paragraph": paragraph, "claims": verdict.get("claims")}, stats)
            explanation = verdict.get("explanation")
            if not isinstance(explanation, str) or not explanation.strip() or explanation.strip() not in paragraph:
                raise ValueError("补写一句解释，说明这组证据为何会改变判断")
            record["review_claims"] = verdict["claims"]
        except (ValueError, ToolError) as exc:
            record["error"] = str(exc)
            attempts.append(record)
            continue
        attempts.append(record)
        return paragraph, attempts
    return None, attempts
