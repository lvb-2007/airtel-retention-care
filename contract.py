"""One contract definition, used both to write the prompt and to check the reply."""
import json

CONTRACT = {
    "reasoning": {"type": "string"},
    "customer_name": {"type": "string", "nullable": True},
    "product": {"type": "string", "nullable": True},
    "issue_type": {"type": "string", "allowed": ["billing", "technical", "cancellation", "other"]},
    "urgency": {"type": "string", "allowed": ["urgent", "normal", "low"]},
    "refund_requested": {"type": "boolean"},
    "amount_inr": {"type": "number", "nullable": True},
}


def clean_for_prompt(text):
    return " ".join(text.replace("!", "").split())


def build_prompt(text, feedback=""):
    parts = ["Write only valid JSON following this contract",
             json.dumps(CONTRACT)]
    if feedback:
        parts.append(feedback)
    parts.append("MESSAGE: " + text)
    return "\n".join(parts)


def parse(raw):
    try:
        obj = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as e:
        raise ValueError(f"not valid JSON: {e}")
    if not isinstance(obj, dict):
        raise ValueError("reply is not a JSON object")
    return obj


def _type_ok(value, kind):
    if kind == "string":
        return isinstance(value, str)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def check(result):
    problems = []
    for key, rule in CONTRACT.items():
        if key not in result:
            problems.append(f"missing key {key}")
            continue
        value = result[key]
        if value is None and rule.get("nullable"):
            continue
        if not _type_ok(value, rule["type"]):
            problems.append(f"{key} must be {rule['type']}")
        elif "allowed" in rule and value not in rule["allowed"]:
            problems.append(f"{key} must be one of {rule['allowed']}")
    return problems
