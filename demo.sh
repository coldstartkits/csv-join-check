#!/bin/sh
# Two small exports with the problems real ones have, and what the check says
# about joining them. Nothing outside a temp directory is touched.
set -u

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

cat > "$work/orders.csv" <<'CSV'
order_id,customer_id,total
1001,C-01,24.00
1002,C-02,12.50
1003,C-03,7.00
1004,C-04,99.00
1005,C-05,3.20
1006,C-01,8.00
CSV

cat > "$work/customers.csv" <<'CSV'
customer_id,name
C-01,Ada
C-02,Grace
C-02,Grace Hopper (duplicate row)
C-05,Alan
C-06,Edsger
C-07, Barbara
CSV

echo "Two exports: six orders, six customer rows. Someone is about to join them"
echo "on customer_id and expect six rows back."
echo
python3 "$here/csv_join_check.py" "$work/orders.csv" "$work/customers.csv" --on customer_id
status=$?
echo
echo "Exit code $status means the join would not return what they expect."
echo "Nothing was joined; the check only reads the key columns."
exit 0
