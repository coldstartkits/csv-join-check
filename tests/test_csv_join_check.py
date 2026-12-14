import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import csv_join_check  # noqa: E402


class JoinCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        return path

    def run_tool(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = csv_join_check.main(["csv_join_check.py"] + list(args))
        return code, out.getvalue(), err.getvalue()

    def analyse(self, left, right, columns=("id",)):
        left_path = self.write("left.csv", left)
        right_path = self.write("right.csv", right)
        return csv_join_check.analyse(left_path, right_path, list(columns))


class RowCounts(JoinCase):
    def test_perfect_match_is_clean(self):
        result = self.analyse("id,v\n1,a\n2,b\n", "id,w\n1,x\n2,y\n")
        self.assertEqual(result["result_rows"]["inner"], 2)
        self.assertEqual(result["result_rows"]["left"], 2)
        self.assertEqual(result["only_in_left"]["count"], 0)
        self.assertEqual(csv_join_check.warnings(result), [])

    def test_unmatched_left_key_is_counted_as_dropped_rows(self):
        result = self.analyse("id,v\n1,a\n2,b\n3,c\n", "id,w\n1,x\n2,y\n")
        self.assertEqual(result["only_in_left"]["count"], 1)
        self.assertEqual(result["result_rows"]["inner"], 2)
        self.assertEqual(result["result_rows"]["left"], 3)

    def test_unmatched_key_appearing_twice_drops_two_rows(self):
        result = self.analyse("id,v\n1,a\n9,b\n9,c\n", "id,w\n1,x\n")
        self.assertEqual(result["only_in_left"]["count"], 1)
        self.assertEqual(result["result_rows"]["left"] - result["result_rows"]["inner"], 2)

    def test_duplicate_keys_multiply_the_join(self):
        result = self.analyse("id,v\n1,a\n", "id,w\n1,x\n1,y\n")
        self.assertEqual(result["duplicate_keys"]["right"]["count"], 1)
        self.assertEqual(result["result_rows"]["inner"], 2)

    def test_duplicates_on_both_sides_multiply_together(self):
        result = self.analyse("id,v\n1,a\n1,b\n", "id,w\n1,x\n1,y\n1,z\n")
        self.assertEqual(result["result_rows"]["inner"], 6)

    def test_left_duplicates_alone_are_not_a_warning(self):
        # two orders from one customer is a many-to-one join, not a problem
        result = self.analyse("id,v\n1,a\n1,b\n", "id,w\n1,x\n")
        self.assertEqual(result["duplicate_keys"]["left"]["count"], 1)
        self.assertEqual(csv_join_check.warnings(result), [])

    def test_right_duplicates_are_a_warning(self):
        result = self.analyse("id,v\n1,a\n", "id,w\n1,x\n1,y\n")
        self.assertEqual(len(csv_join_check.warnings(result)), 1)

    def test_empty_key_rows_are_counted_and_never_match(self):
        result = self.analyse("id,v\n,a\n1,b\n", "id,w\n,x\n1,y\n")
        self.assertEqual(result["empty_keys"]["left"], 1)
        self.assertEqual(result["empty_keys"]["right"], 1)
        self.assertEqual(result["result_rows"]["inner"], 1)

    def test_rows_are_counted_even_when_a_file_is_empty_of_data(self):
        result = self.analyse("id,v\n", "id,w\n1,x\n")
        self.assertEqual(result["rows"]["left"], 0)
        self.assertEqual(result["result_rows"]["inner"], 0)


class Matching(JoinCase):
    def test_case_and_space_near_miss_is_reported(self):
        result = self.analyse("id,v\nC-01,a\n", "id,w\n c-01 ,x\n")
        self.assertEqual(result["only_in_left"]["count"], 1)
        self.assertEqual(len(result["near_misses"]), 1)
        self.assertEqual(result["near_misses"][0]["left"], "C-01")

    def test_exact_match_is_not_a_near_miss(self):
        result = self.analyse("id,v\nC-01,a\n", "id,w\nC-01,x\n")
        self.assertEqual(result["near_misses"], [])

    def test_multi_column_key(self):
        result = self.analyse("region,sku,v\nEU,A,1\nEU,B,2\nUS,A,3\n",
                              "region,sku,w\nEU,A,x\nEU,B,y\n", columns=("region", "sku"))
        self.assertEqual(result["distinct_keys"]["left"], 3)
        self.assertEqual(result["only_in_left"]["count"], 1)
        self.assertEqual(result["only_in_left"]["examples"], ["US|A"])

    def test_bom_and_quoted_comma_are_handled(self):
        left = '\ufeffid,v\n"a,b",1\n2,x\n'
        right = 'id,w\n"a,b",y\n2,z\n'
        result = self.analyse(left, right)
        self.assertEqual(result["result_rows"]["inner"], 2)
        self.assertEqual(result["only_in_left"]["count"], 0)


class ProjectionMatchesARealJoin(JoinCase):
    """The README says the row counts are computed exactly, not estimated.

    So the test performs the join the slow, obvious way and compares. If the
    arithmetic ever drifts, this fails even when every other assertion still
    agrees with the formula.
    """

    def real_join(self, left_text, right_text, column="id", columns=None):
        import csv as csv_module
        left_path = self.write("left.csv", left_text)
        right_path = self.write("right.csv", right_text)
        with open(left_path, newline="", encoding="utf-8") as handle:
            left_rows = [row for row in csv_module.DictReader(handle)]
        with open(right_path, newline="", encoding="utf-8") as handle:
            right_rows = [row for row in csv_module.DictReader(handle)]
        keys = columns or [column]
        def key(row):
            return tuple(row.get(name, "") for name in keys)
        left = [row for row in left_rows if all(part != "" for part in key(row))]
        right = [row for row in right_rows if all(part != "" for part in key(row))]
        inner = sum(1 for a in left for b in right if key(a) == key(b))
        left_join = inner + sum(1 for a in left if not any(key(a) == key(b) for b in right))
        return left_path, right_path, inner, left_join

    def test_counts_match_a_row_by_row_join(self):
        left = "id,v\n1,a\n1,b\n2,c\n3,d\n9,e\n,e\n"
        right = "id,w\n1,x\n1,y\n2,z\n4,q\n,e\n"
        left_path, right_path, inner, left_join = self.real_join(left, right)
        result = csv_join_check.analyse(left_path, right_path, ["id"])
        self.assertEqual(result["result_rows"]["inner"], inner)
        self.assertEqual(result["result_rows"]["left"], left_join)

    def test_counts_match_when_nothing_matches(self):
        left = "id,v\n1,a\n2,b\n"
        right = "id,w\n8,x\n9,y\n"
        left_path, right_path, inner, left_join = self.real_join(left, right)
        result = csv_join_check.analyse(left_path, right_path, ["id"])
        self.assertEqual(result["result_rows"]["inner"], 0)
        self.assertEqual(result["result_rows"]["left"], 2)

    def test_counts_match_on_a_composite_key(self):
        left = "region,sku,v\nEU,A,1\nEU,A,2\nEU,B,3\nUS,A,4\n"
        right = "region,sku,w\nEU,A,x\nEU,A,y\nEU,B,z\n"
        left_path, right_path, inner, left_join = self.real_join(
            left, right, columns=["region", "sku"])
        result = csv_join_check.analyse(left_path, right_path, ["region", "sku"])
        self.assertEqual(result["result_rows"]["inner"], inner)
        self.assertEqual(result["result_rows"]["left"], left_join)


class Errors(JoinCase):
    def test_missing_column_names_the_ones_that_exist(self):
        left = self.write("left.csv", "id,v\n1,a\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, err = self.run_tool(left, right, "--on", "customer")
        self.assertEqual(code, 2)
        self.assertIn("no column 'customer'", err)
        self.assertIn("'id'", err)

    def test_missing_file_exits_two(self):
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, err = self.run_tool(os.path.join(self.tmp, "nope.csv"), right, "--on", "id")
        self.assertEqual(code, 2)
        self.assertIn("no such file", err)

    def test_file_without_a_header_exits_two(self):
        empty = self.write("empty.csv", "")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, err = self.run_tool(empty, right, "--on", "id")
        self.assertEqual(code, 2)
        self.assertIn("no header", err)

    def test_missing_on_flag_is_a_usage_error(self):
        left = self.write("left.csv", "id,v\n1,a\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, err = self.run_tool(left, right)
        self.assertEqual(code, 2)
        self.assertIn("usage:", err)

    def test_one_file_is_a_usage_error(self):
        left = self.write("left.csv", "id,v\n1,a\n")
        code, _, err = self.run_tool(left, "--on", "id")
        self.assertEqual(code, 2)
        self.assertIn("usage:", err)

    def test_unknown_option_exits_two(self):
        code, _, err = self.run_tool("--explain")
        self.assertEqual(code, 2)
        self.assertIn("unknown option", err)

    def test_bad_limit_exits_two(self):
        left = self.write("left.csv", "id,v\n1,a\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, err = self.run_tool(left, right, "--on", "id", "--limit", "lots")
        self.assertEqual(code, 2)
        self.assertIn("--limit", err)


class Command(JoinCase):
    def test_clean_join_exits_zero(self):
        left = self.write("left.csv", "id,v\n1,a\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, out, _ = self.run_tool(left, right, "--on", "id")
        self.assertEqual(code, 0)
        self.assertIn("Nothing here would change the row count", out)

    def test_lost_rows_exit_one_and_say_how_many(self):
        left = self.write("left.csv", "id,v\n1,a\n2,b\n3,c\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, out, _ = self.run_tool(left, right, "--on", "id")
        self.assertEqual(code, 1)
        self.assertIn("drops 2 rows", out)

    def test_left_duplicates_alone_exit_zero(self):
        left = self.write("left.csv", "id,v\n1,a\n1,b\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, _, _ = self.run_tool(left, right, "--on", "id")
        self.assertEqual(code, 0)

    def test_json_has_the_documented_shape(self):
        left = self.write("left.csv", "id,v\n1,a\n2,b\n")
        right = self.write("right.csv", "id,w\n1,x\n")
        code, out, _ = self.run_tool(left, right, "--on", "id", "--json")
        self.assertEqual(code, 1)
        payload = json.loads(out)
        for key in ("left", "right", "on", "rows", "empty_keys", "distinct_keys", "only_in_left",
                    "only_in_right", "duplicate_keys", "result_rows", "near_misses", "warnings"):
            self.assertIn(key, payload)
        self.assertEqual(payload["on"], ["id"])
        self.assertEqual(payload["result_rows"], {"inner": 1, "left": 2})
        self.assertEqual(len(payload["warnings"]), 1)

    def test_limit_caps_the_examples(self):
        left = self.write("left.csv", "id,v\n" + "".join("%d,a\n" % n for n in range(10)))
        right = self.write("right.csv", "id,w\n0,x\n")
        code, out, _ = self.run_tool(left, right, "--on", "id", "--limit", "2")
        self.assertEqual(code, 1)
        line = [row for row in out.splitlines() if row.strip().startswith("only in left")][0]
        self.assertEqual(line.count(","), 1)

    def test_help_exits_zero(self):
        code, out, _ = self.run_tool("--help")
        self.assertEqual(code, 0)
        self.assertIn("csv-join-check", out)


def count_tests(suite):
    total = 0
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            total += count_tests(item)
        else:
            total += 1
    return total


class TheReadmeCount(unittest.TestCase):
    """The number of tests in the README has to be the number this suite runs.

    It is the first number a stranger reads on the tests line. Writing it down
    and never checking it is how a page ends up claiming a count the suite has
    left behind; adding a test now fails until the README says the new number.
    """

    def test_the_readme_states_the_number_of_tests_this_suite_runs(self):
        here = os.path.dirname(os.path.abspath(__file__))
        readme = open(os.path.join(here, "..", "README.md"), encoding="utf-8").read()
        claimed = int(re.search(r"(\d+) tests\.", readme).group(1))
        self.assertEqual(count_tests(unittest.defaultTestLoader.discover(here)), claimed)


class TheDependencies(unittest.TestCase):
    """The README says "No dependencies". This checks the sentence.

    A third-party import would only show up when someone ran the tool on a
    machine without that package, which is the worst possible time to find out.
    """

    def test_it_is_one_file(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        modules = sorted(name for name in os.listdir(root) if name.endswith(".py"))
        self.assertEqual(modules, ["csv_join_check.py"])

    def test_it_imports_only_the_standard_library(self):
        import ast
        import sys
        if not hasattr(sys, "stdlib_module_names"):
            self.skipTest("sys.stdlib_module_names arrived in Python 3.10")
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        tree = ast.parse(open(os.path.join(root, "csv_join_check.py"), encoding="utf-8").read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        outside = sorted(name for name in names if name not in sys.stdlib_module_names)
        self.assertEqual(outside, [])


if __name__ == "__main__":
    unittest.main()
