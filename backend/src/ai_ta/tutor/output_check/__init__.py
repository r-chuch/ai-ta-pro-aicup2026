from ai_ta.tutor.output_check.base import (
    CheckContext,
    CheckResult,
    CheckRules,
    OutputChecker,
    Violation,
    ViolationCode,
)
from ai_ta.tutor.output_check.model_judge import ModelJudge
from ai_ta.tutor.output_check.remediation import FallbackResult, Remediator, SourceRef
from ai_ta.tutor.output_check.rewriter import rewrite_as_hint
from ai_ta.tutor.output_check.rule_based import RuleBasedChecker
from ai_ta.tutor.output_check.solution_judge import SolutionJudge, SolutionVerdict


def get_checker(name: str, rules: CheckRules) -> OutputChecker:
    if name == "rule_based":
        return RuleBasedChecker(rules)
    raise ValueError(f"未知的 output_check.checker：{name}")


__all__ = [
    "CheckContext",
    "CheckResult",
    "CheckRules",
    "FallbackResult",
    "ModelJudge",
    "OutputChecker",
    "Remediator",
    "RuleBasedChecker",
    "SolutionJudge",
    "SolutionVerdict",
    "SourceRef",
    "Violation",
    "ViolationCode",
    "get_checker",
    "rewrite_as_hint",
]
