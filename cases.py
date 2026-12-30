"""Small code-repair benchmark. Grading compares explicit allowed line replacements."""
import json
import re


def _case(id, task, language, lines, fixes):
    prompt = (
        f"{task}\n"
        "Return ONLY a JSON array of [0-based line index, replacement line] pairs. "
        "Example for a single fix: [[7, \"    return value\"]]. Replace only the buggy lines. Preserve indentation in each replacement string.\n"
        f"{language} source (line numbers are labels):\n"
        + "\n".join(f"{i}: {line}" for i, line in enumerate(lines))
    )
    return {"id": id, "prompt": prompt, "fixes": fixes}


CASES = [
    _case("python_boundary", "Fix binary search so it finds a target at the final candidate and terminates when absent.", "Python", [
        "def find(xs, target):",
        "    lo, hi = 0, len(xs) - 1",
        "    while lo < hi:",
        "        mid = (lo + hi) // 2",
        "        if xs[mid] == target:",
        "            return mid",
        "        if xs[mid] < target:",
        "            lo = mid + 1",
        "        else:",
        "            hi = mid - 1",
        "    return -1",
    ], {2: ["    while lo <= hi:"]}),
    _case("python_chunks", "Fix the final chunk so all elements are included, including when fewer than size remain. Assume size > 0.", "Python", [
        "def chunks(items, size):",
        "    for i in range(0, len(items), size):",
        "        yield items[i:i + size - 1]",
    ], {2: ["        yield items[i:i + size]", "        yield items[i:min(i + size, len(items))]"]}),
    _case("rust_sum", "Fix the accumulator so the function returns the sum of all values. Assume no overflow.", "Rust", [
        "fn total(xs: &[i32]) -> i32 {",
        "    let mut sum = 0;",
        "    for x in xs {",
        "        sum = *x;",
        "    }",
        "    sum",
        "}",
    ], {3: ["        sum += *x;", "        sum += x;", "        sum = sum + *x;"]}),
    _case("rust_empty", "Fix the function to return None for an empty slice without panicking, and Some(first) otherwise.", "Rust", [
        "fn first(xs: &[i32]) -> Option<i32> {",
        "    Some(xs[0])",
        "}",
    ], {1: ["    xs.first().copied()", "    xs.get(0).copied()", "    xs.first().cloned()"]}),
    _case("js_zero", "Fix the defaulting expression so a supplied zero is preserved and only null or undefined uses 10.", "JavaScript", [
        "function limit(options) {",
        "  return options.limit || 10;",
        "}",
    ], {1: ["  return options.limit ?? 10;"]}),
    _case("js_map", "Fix the function to return an array of doubled values without mutating the input.", "JavaScript", [
        "function doubleAll(xs) {",
        "  return xs.filter(x => x * 2);",
        "}",
    ], {1: ["  return xs.map(x => x * 2);", "  return xs.map(x => 2 * x);"]}),
    _case("sql_left_join", "Fix the query to include every customer, even customers with no orders, while counting orders per customer.", "SQL", [
        "SELECT c.id, COUNT(*) AS order_count",
        "FROM customers c",
        "INNER JOIN orders o ON o.customer_id = c.id",
        "GROUP BY c.id",
    ], {0: ["SELECT c.id, COUNT(o.id) AS order_count", "SELECT c.id, COUNT(o.customer_id) AS order_count"],
        2: ["LEFT JOIN orders o ON o.customer_id = c.id", "LEFT OUTER JOIN orders o ON o.customer_id = c.id"]}),
    _case("python_average", "Fix the mean to use true division and return None for an empty list.", "Python", [
        "def mean(xs):",
        "    if not xs:",
        "        return 0",
        "    return sum(xs) // len(xs)",
    ], {2: ["        return None"],
        3: ["    return sum(xs) / len(xs)"]}),
]


def grade(case, response):
    """Accept only a complete JSON patch using the listed alternatives."""
    if not isinstance(response, str):
        return False
    s = response.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", s, re.DOTALL | re.IGNORECASE)
    if fenced:
        s = fenced.group(1)
    try:
        patch = json.loads(s)
    except (ValueError, RecursionError):
        return False
    fixes = case["fixes"]
    if not isinstance(patch, list) or len(patch) != len(fixes):
        return False
    seen = set()
    for item in patch:
        if not isinstance(item, list) or len(item) != 2:
            return False
        index, line = item
        if type(index) is not int or index in seen or index not in fixes:
            return False
        if not isinstance(line, str) or line not in fixes[index]:
            return False
        seen.add(index)
    return seen == set(fixes)

