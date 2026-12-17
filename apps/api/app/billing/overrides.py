"""Per-shop exceptions to a plan, set by a superadmin (a negotiated deal, a pilot, a goodwill extension). Pure functions.

An override replaces the plan's value for one feature or limit. Anything not overridden follows the plan."""

FEATURE_KEYS = ("custom_domain", "marketplace")
LIMIT_KEYS = ("max_products", "max_staff", "ai_requests_per_month")
MAX_LIMIT = 10_000_000


def validate(obj: object) -> tuple[dict | None, list[str]]:
    """Accepts {"features": {name: bool}, "limits": {name: int >= 0 or null (unlimited)}}. Unknown names are refused."""
    if not isinstance(obj, dict):
        return None, ["Overrides must be an object."]
    errs: list[str] = []
    unknown_top = set(obj) - {"features", "limits"}
    if unknown_top:
        errs.append(f"Unknown fields: {', '.join(sorted(map(str, unknown_top)))}.")
    features = {} if obj.get("features") is None else obj["features"]
    limits = {} if obj.get("limits") is None else obj["limits"]
    if not isinstance(features, dict) or not isinstance(limits, dict):
        return None, ["features and limits must be objects."]
    clean_f: dict[str, bool] = {}
    for k, v in features.items():
        if k not in FEATURE_KEYS:
            errs.append(f"Unknown feature: {k}.")
        elif not isinstance(v, bool):
            errs.append(f"Feature {k} must be true or false.")
        else:
            clean_f[k] = v
    clean_l: dict[str, int | None] = {}
    for k, v in limits.items():
        if k not in LIMIT_KEYS:
            errs.append(f"Unknown limit: {k}.")
        elif v is None:
            clean_l[k] = None
        elif isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > MAX_LIMIT:
            errs.append(f"Limit {k} must be a whole number from 0 to {MAX_LIMIT}, or empty for unlimited.")
        else:
            clean_l[k] = v
    return (None, errs) if errs else ({"features": clean_f, "limits": clean_l}, [])


def merge(plan_features: dict, plan_limits: dict, overrides: dict | None) -> tuple[dict, dict]:
    """(features, limits) after applying overrides. An overridden limit of None means unlimited, as in plans."""
    features, limits = dict(plan_features or {}), dict(plan_limits or {})
    ov = overrides or {}
    for k, v in (ov.get("features") or {}).items():
        if k in FEATURE_KEYS:
            features[k] = bool(v)
    for k, v in (ov.get("limits") or {}).items():
        if k in LIMIT_KEYS:
            limits[k] = v
    return features, limits
