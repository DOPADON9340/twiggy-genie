"""One bounded catalogue read for broad meal requests. Never change cart state."""
import re


def retry_filters(arguments, message, cart):
    """Remove a generic meal label only. Named dishes and restaurants stay exact."""
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip():
        return None
    policy = (cart or {}).get("policy") or {}
    diet = policy.get("diet")
    words = set(re.findall(r"\w+", query.casefold()))
    allowed = {"light", "lunch", "dinner", "breakfast", "meal", "food", "snack",
               "something", "a", "an", "for", "me", "please", "get", "some"}
    if diet in {"veg", "jain"}:
        allowed.update({"veg", "vegetarian"})
    if diet == "jain":
        allowed.add("jain")
    # Only general meal requests. Unknown terms, dish names, negations and
    # any new restriction without a structured equivalent prevent broadening.
    if not words or not words <= allowed:
        return None
    if not set(re.findall(r"\w+", message.casefold())) <= allowed:
        return None
    return {key: value for key, value in arguments.items() if key != "query"}


def no_match(cart):
    policy = (cart or {}).get("policy") or {}
    filters = []
    if policy.get("diet") in ("jain", "veg", "eggetarian"):
        filters.append({"jain": "Jain", "veg": "vegetarian",
                        "eggetarian": "eggetarian"}[policy["diet"]])
    allergens = policy.get("allergens") or []
    if allergens:
        filters.append("excluding " + ", ".join(str(a).replace("_", " ") for a in allergens))
    if policy.get("budget") is not None:
        filters.append("up to ₹" + str(policy["budget"]))
    if policy.get("max_eta_minutes") is not None:
        filters.append("within " + str(policy["max_eta_minutes"]) + " minutes")
    detail = " (" + ", ".join(filters) + ")" if filters else ""
    return ("I found no match in this search" + detail +
            ". Would you like me to try another dish with the same restrictions?")
