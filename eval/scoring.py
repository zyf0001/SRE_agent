"""agent 评测与无工具基线共用的根因判定逻辑。"""

from agent.app.models.schemas import FAILURE_CATEGORIES

__all__ = ["FAILURE_CATEGORIES", "root_cause_correct"]

# 混合型故障（延迟加错误）用其中任一类别描述都算正确。
_ACCEPTED = {"mixed": {"availability", "latency"}}


def root_cause_correct(case: dict, service: str, category: str) -> bool:
    # 两部分都是结构化答案：此前对整段散文做子串匹配，会把 "payment is failing;
    # catalog looks healthy" 判成 catalog 诊断，还会让 "processing delay" 匹配不上延迟。
    accepted = _ACCEPTED.get(case["category"], {case["category"]})
    return service.strip().lower() == case["expected_service"] and category.strip().lower() in accepted
