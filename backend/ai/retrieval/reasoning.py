"""Deterministic repository reasoning guidance."""

import re

INTENT_RULES = (
    (
        "impact_analysis",
        r"\b(impact|affected|affect|break|breaking|depend on|"
        r"depends on|change this|modify|remove|rename)\b",
    ),
    (
        "security",
        r"\b(security|secure|vulnerability|vulnerabilities|"
        r"injection|exploit|credential|credentials|unsafe)\b",
    ),
    (
        "debugging",
        r"\b(debug|debugging|bug|bugs|error|errors|"
        r"exception|traceback|crash|failing|failure|fails)\b",
    ),
    (
        "comparison",
        r"\b(compare|comparison|difference|versus|vs)\b",
    ),
    (
        "execution_flow",
        r"\b(call|calls|caller|callers|callee|callees|"
        r"called|execution|trace|data flow|control flow|"
        r"what happens|inherit|inherits|inheritance|subclass|subclasses|base class)\b",
    ),
    (
        "architecture",
        r"\b(architecture|structure|components|layers|"
        r"design pattern|design patterns|responsibilities)\b",
    ),
    (
        "implementation_guidance",
        r"\b(implement|improve|refactor|optimize|"
        r"optimization|suggest|recommend)\b",
    ),
    (
        "code_explanation",
        r"\b(explain|understand|how does|how do|"
        r"how is|what does|what is|purpose|works)\b",
    ),
)

GUIDANCE = {
    "impact_analysis": (
        "Identify directly supported dependents and possible "
        "affected components. Do not claim exhaustive impact "
        "or guaranteed breakage."
    ),
    "security": (
        "Distinguish observed code patterns, potential risks "
        "and confirmed vulnerabilities. Do not invent findings."
    ),
    "debugging": (
        "Separate observed behavior from possible causes. "
        "Suggest verification steps without claiming execution."
    ),
    "comparison": (
        "Compare only implementations present in the evidence. "
        "State when one side is missing."
    ),
    "execution_flow": (
        "Describe statically supported relationships. "
        "Do not present a candidate call graph as an observed "
        "runtime sequence."
    ),
    "architecture": (
        "Explain component responsibilities and supported "
        "dependencies. Do not infer undocumented architecture."
    ),
    "implementation_guidance": (
        "Ground recommendations in supplied code. "
        "Distinguish proposed changes from existing behavior."
    ),
    "code_explanation": (
        "Explain relevant behavior, inputs and outputs where "
        "supported by the supplied source excerpts."
    ),
    "repository_search": (
        "Summarize relevant repository evidence. State what could not be established."
    ),
}


def classify_intent(question):
    normalized = " ".join(question.lower().split())

    for intent, pattern in INTENT_RULES:
        if re.search(pattern, normalized):
            return intent

    return "repository_search"


def reasoning_context(question, evidence):
    intent = classify_intent(question)

    sources = evidence.get("sources", []) if evidence else []

    primary = [
        item
        for item in sources
        if item.get("context_role")
        not in {
            "symbol_context",
            "dependency_context",
        }
    ]

    symbols = [item for item in sources if item.get("context_role") == "symbol_context"]

    dependencies = [
        item for item in sources if item.get("context_role") == "dependency_context"
    ]

    limitations = []

    if not primary:
        limitations.append("No primary source excerpts supplied.")

    if not symbols:
        limitations.append("No supporting symbol relationships supplied.")

    if not dependencies:
        limitations.append("No supporting dependency excerpts supplied.")

    limitations.append("Static relationships do not establish runtime execution.")

    return {
        "intent": intent,
        "guidance": GUIDANCE[intent],
        "primary_sources": len(primary),
        "symbol_sources": len(symbols),
        "dependency_sources": len(dependencies),
        "limitations": limitations,
        "evidence_available": bool(sources),
    }
