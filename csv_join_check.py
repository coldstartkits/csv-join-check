#!/usr/bin/env python3
"""csv-join-check: what will this join do to my row count?

Reads the key column of two CSVs and tells you how many rows would match,
how many would disappear in an inner join, and which keys appear more than
once and will multiply the result. Read-only, standard library only.

    python3 csv_join_check.py orders.csv customers.csv --on customer_id
    python3 csv_join_check.py left.csv right.csv --on region,sku --json

Exit codes: 0 nothing that changes the row count, 1 rows would be lost or
multiplied, 2 the files or the key column could not be read.
"""

import csv
import json
import sys

CLEAN, WARY, ERROR = 0, 1, 2


class JoinProblem(Exception):
    """A file or a key column could not be read."""


def read_keys(path, columns):
    """Return (row count, key -> count, rows with an empty key)."""
    keys = {}
    rows = 0
    empty = 0
    try:
        with open(path, encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None:
                raise JoinProblem("%s: empty file, no header row" % path)
            missing = [name for name in columns if name not in reader.fieldnames]
            if missing:
                raise JoinProblem("%s: no column %s. Columns are: %s"
                                  % (path, ", ".join(repr(name) for name in missing),
                                     ", ".join(repr(name) for name in reader.fieldnames[:12])))
            for row in reader:
                rows += 1
                key = tuple((row.get(name) or "") for name in columns)
                if any(part == "" for part in key):
                    empty += 1
                    continue
                keys[key] = keys.get(key, 0) + 1
    except FileNotFoundError:
        raise JoinProblem("%s: no such file" % path)
    except OSError as err:
        raise JoinProblem("%s: %s" % (path, err))
    except (csv.Error, UnicodeDecodeError) as err:
        raise JoinProblem("%s: not readable as CSV (%s)" % (path, err))
    return rows, keys, empty


def show(key):
    return "|".join(key)


def quote_if_spacey(text):
    return repr(text) if text != text.strip() else text


def near_miss(left_keys, right_keys, limit):
    """Keys that only fail to match because of case or surrounding spaces."""
    normalised = {}
    for key in right_keys:
        normalised.setdefault(tuple(part.strip().lower() for part in key), key)
    hits = []
    for key in left_keys:
        if key in right_keys:
            continue
        match = normalised.get(tuple(part.strip().lower() for part in key))
        if match is not None:
            hits.append((key, match))
    return hits[:limit]


def analyse(left_path, right_path, columns, limit=5):
    left_rows, left_keys, left_empty = read_keys(left_path, columns)
    right_rows, right_keys, right_empty = read_keys(right_path, columns)

    only_left = [key for key in left_keys if key not in right_keys]
    only_right = [key for key in right_keys if key not in left_keys]
    duplicate_left = sorted(((key, count) for key, count in left_keys.items() if count > 1),
                            key=lambda pair: (-pair[1], pair[0]))
    duplicate_right = sorted(((key, count) for key, count in right_keys.items() if count > 1),
                             key=lambda pair: (-pair[1], pair[0]))

    inner_rows = sum(left_keys[key] * right_keys[key] for key in left_keys if key in right_keys)
    left_join_rows = inner_rows + sum(count for key, count in left_keys.items() if key not in right_keys)

    return {
        "left": left_path,
        "right": right_path,
        "on": list(columns),
        "rows": {"left": left_rows, "right": right_rows},
        "empty_keys": {"left": left_empty, "right": right_empty},
        "distinct_keys": {"left": len(left_keys), "right": len(right_keys)},
        "only_in_left": {"count": len(only_left),
                         "examples": [quote_if_spacey(show(key)) for key in sorted(only_left)[:limit]]},
        "only_in_right": {"count": len(only_right),
                          "examples": [quote_if_spacey(show(key)) for key in sorted(only_right)[:limit]]},
        "duplicate_keys": {
            "left": {"count": len(duplicate_left),
                     "examples": ["%s x%d" % (quote_if_spacey(show(key)), count)
                                  for key, count in duplicate_left[:limit]]},
            "right": {"count": len(duplicate_right),
                      "examples": ["%s x%d" % (quote_if_spacey(show(key)), count)
                                   for key, count in duplicate_right[:limit]]},
        },
        "result_rows": {"inner": inner_rows, "left": left_join_rows},
        "near_misses": [{"left": show(a), "right": show(b)}
                        for a, b in near_miss(left_keys, right_keys, limit)],
    }


def plural(count, one, many=None):
    return one if count == 1 else (many or one + "s")


def warnings(result):
    """Only the things that change what the join returns.

    Duplicate keys on the left are normal: two orders from one customer is a
    many-to-one join, and the projected row counts already say what happens.
    Duplicate keys on the right are the trap, because a lookup table that
    should be unique silently inflates every row that matches it.
    """
    out = []
    if result["only_in_left"]["count"]:
        count = result["only_in_left"]["count"]
        dropped = result["result_rows"]["left"] - result["result_rows"]["inner"]
        out.append("%d %s on the left %s nothing on the right, so an inner join drops %d %s"
                   % (count, plural(count, "key"), plural(count, "matches", "match"),
                      dropped, plural(dropped, "row")))
    duplicates = result["duplicate_keys"]["right"]
    if duplicates["count"]:
        count = duplicates["count"]
        out.append("%d %s on the right %s more than once, so every matching row is multiplied"
                   % (count, plural(count, "key"), plural(count, "appears", "appear")))
    for side in ("left", "right"):
        if result["empty_keys"][side]:
            count = result["empty_keys"][side]
            out.append("%d %s on the %s %s an empty key and will not match anything"
                       % (count, plural(count, "row"), side,
                          plural(count, "has", "have")))
    return out


def render(result):
    out = ["csv-join-check: %s JOIN %s on %s"
           % (result["left"], result["right"], ", ".join(result["on"])), ""]
    rows = result["rows"]
    out.append("  rows            left %s   right %s"
               % (format(rows["left"], ","), format(rows["right"], ",")))
    out.append("  distinct keys   left %s   right %s"
               % (format(result["distinct_keys"]["left"], ","),
                  format(result["distinct_keys"]["right"], ",")))

    def line(label, block):
        if not block["count"]:
            out.append("  %-15s none" % label)
            return
        word = "key" if block["count"] == 1 else "keys"
        out.append("  %-15s %s %s  e.g. %s"
                   % (label, format(block["count"], ","), word, ", ".join(block["examples"])))

    line("only in left", result["only_in_left"])
    line("only in right", result["only_in_right"])
    line("dupes left", result["duplicate_keys"]["left"])
    line("dupes right", result["duplicate_keys"]["right"])
    if result["near_misses"]:
        pairs = ["%r vs %r" % (pair["left"], pair["right"]) for pair in result["near_misses"]]
        out.append("  near misses     %s %s  e.g. %s"
                   % (format(len(result["near_misses"]), ","),
                      "key" if len(result["near_misses"]) == 1 else "keys", ", ".join(pairs)))
    out.append("  result rows     inner %s   left %s"
               % (format(result["result_rows"]["inner"], ","),
                  format(result["result_rows"]["left"], ",")))

    issues = warnings(result)
    out.append("")
    if not issues:
        out.append("Nothing here would change the row count: every left key matches something,")
        out.append("the right side has no duplicate keys, and no row has an empty key.")
    else:
        for issue in issues:
            out.append("  - %s" % issue)
    return "\n".join(out)


def main(argv):
    paths, columns, as_json, limit = [], None, False, 5
    args = argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--json":
            as_json = True
            i += 1
        elif arg in ("-h", "--help"):
            print(__doc__.strip())
            return CLEAN
        elif arg in ("--on", "--limit") and i + 1 < len(args):
            if arg == "--limit":
                if not args[i + 1].isdigit() or int(args[i + 1]) < 1:
                    print("--limit needs a whole number of at least 1, got %r" % args[i + 1],
                          file=sys.stderr)
                    return ERROR
                limit = int(args[i + 1])
            else:
                columns = [name.strip() for name in args[i + 1].split(",") if name.strip()]
            i += 2
        elif arg.startswith("-"):
            print("unknown option: %s" % arg, file=sys.stderr)
            return ERROR
        else:
            paths.append(arg)
            i += 1

    if len(paths) != 2 or not columns:
        print("usage: python3 csv_join_check.py LEFT.csv RIGHT.csv --on COLUMN[,COLUMN]"
              " [--json] [--limit N]", file=sys.stderr)
        return ERROR

    try:
        result = analyse(paths[0], paths[1], columns, limit)
    except JoinProblem as err:
        print("csv-join-check: %s" % err, file=sys.stderr)
        return ERROR

    if as_json:
        result["warnings"] = warnings(result)
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    return WARY if warnings(result) else CLEAN


if __name__ == "__main__":
    sys.exit(main(sys.argv))
