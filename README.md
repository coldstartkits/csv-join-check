# csv-join-check

![tests](https://github.com/coldstartkits/csv-join-check/actions/workflows/tests.yml/badge.svg)

You joined two exports on `customer_id` and the row count fell from 12,000 to 9,400. Which rows did it eat?

For anyone about to join two CSVs who wants to know what the join will do to the row count before trusting the result: the keys that match nothing, the keys that appear twice, and the rows whose key is empty and will never match anything.

```
python3 csv_join_check.py orders.csv customers.csv --on customer_id
```

```
csv-join-check: orders.csv JOIN customers.csv on customer_id

  rows            left 6   right 6
  distinct keys   left 5   right 5
  only in left    2 keys  e.g. C-03, C-04
  only in right   2 keys  e.g. C-06, C-07
  dupes left      1 key  e.g. C-01 x2
  dupes right     1 key  e.g. C-02 x2
  result rows     inner 5   left 7

  - 2 keys on the left match nothing on the right, so an inner join drops 2 rows
  - 1 key on the right appears more than once, so every matching row is multiplied
```

Exit codes: `0` nothing that changes the row count, `1` rows would be dropped or multiplied, `2` a file or the key column could not be read. `--json` for machines, `--limit N` for the number of examples, `--on a,b` for a key made of more than one column.

Run `./demo.sh` for the two small exports above, with no files of your own needed.

Two limits, on the first screen rather than at the bottom: it does not perform the join, so it never writes rows out; and it matches keys exactly, so `1`, `"1"` and `1.0` are three different keys. The one tolerance it has is that it will *report* keys that differ only by case or surrounding spaces, without treating them as matches.

## What it reports

- **rows and distinct keys** on each side, so the first surprise is visible before any join
- **keys only on one side**, with examples: a key that exists only on the left disappears in an inner join
- **duplicate keys on either side**, with how many times each appears
- **rows with an empty key**, which match nothing, not even each other
- **the projected row count** for an inner join and a left join, computed exactly from the multiplicities rather than estimated
- **near misses**: keys that would match if case and surrounding spaces were ignored, which is usually a dirty export rather than a real difference

## Why the row count is not what you expect

An inner join does not return one row per key. It returns, for every key present on both sides, the number of rows on the left times the number of rows on the right. A lookup table that should have been unique but has one duplicated row turns every matching transaction into two, and nothing in the output says so.

The other silent losses are emptier: a key with a trailing space from one export, a leading zero stripped by a spreadsheet, an empty cell that looks like a value. This tool counts the first two and shows you the third, so the numbers you get back from the join stop being a surprise.

## What it does not do

- **It does not join anything.** No rows are written out, no merged file is produced. It reads the key columns of both files and reports what a join would do.
- **It does not normalise keys.** Case, spaces, leading zeros and numeric types are all significant: `"007"`, `"7"` and `7` are three keys. If your exports disagree about that, the near-miss list is a hint, not a fix.
- **CSV only.** Not Excel, not JSON, not a database table.
- **One pair at a time.** A three-way join is three checks, and the second one is against a file you have to produce first.
- **Memory grows with distinct keys**, not rows, so a file with ten million rows and two hundred distinct keys is fine, and one with a million distinct keys needs the RAM. Both files are read once, start to finish.
- **Near misses are only looked for when something already fails to match.** If every key matches, it does not go looking for keys that nearly did.

## Free, and no product behind it

This is the whole tool, not a sample of one. There is nothing to buy, no account and no email. It is the check we run before joining two exports and trusting the count, published under the MIT licence because losing rows in a join is a boring way to spend an afternoon.

## Tests

```
python3 -m unittest discover -s tests
```

26 tests. They build the CSVs in a temp directory and check the arithmetic that matters: an unmatched key dropping the rows it really drops (including when it appears twice), duplicates on both sides multiplying together, empty keys never matching, a multi-column key, a BOM and a quoted comma in a header and a key, and every exit code. One more checks that duplicate keys on the left, which are the normal many-to-one case, do not raise a warning.

Requires Python 3.8 or newer. No dependencies, no build step.

## Licence

MIT, see `LICENSE`.
