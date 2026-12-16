"""Schema validation. Does not normalise anything."""

SCHEMA = {
    "subscriber_id": {"type": "str", "required": True},
    "plan_id": {"type": "str", "required": True, "allowed": ["P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"]},
    "contract": {"type": "str", "required": True, "allowed": ["month-to-month", "one-year", "two-year"]},
    "tenure_months": {"type": "int", "required": True, "min": 1, "max": 72},
    "monthly_charges_inr": {"type": "float", "required": True, "min": 1, "max": 3000},
    "support_calls_30d": {"type": "int", "required": True, "min": 0, "max": 20},
    "autopay": {"type": "str", "required": True, "allowed": ["Yes", "No"]},
}

MISSING_TOKENS = {"", "NA", "null", "None"}


def safe_int(value):
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        try:
            f = float(str(value).strip())
            return int(f) if f.is_integer() else None
        except (ValueError, TypeError):
            return None


def safe_float(value):
    try:
        return float(str(value).strip())
    except (ValueError, TypeError):
        return None


def is_missing(value):
    return value is None or str(value).strip() in MISSING_TOKENS


def validate_record(record, schema):
    violations = []
    for field, rules in schema.items():
        value = record.get(field)
        if is_missing(value):
            if rules.get("required"):
                violations.append((field, "required"))
            continue

        typ = rules.get("type")
        if typ == "int":
            checked = safe_int(value)
        elif typ == "float":
            checked = safe_float(value)
        else:
            checked = value
        if checked is None:
            violations.append((field, "type"))
            continue

        if "min" in rules and checked < rules["min"]:
            violations.append((field, "min"))
        if "max" in rules and checked > rules["max"]:
            violations.append((field, "max"))
        if "allowed" in rules and value not in rules["allowed"]:
            violations.append((field, "allowed"))
    return violations