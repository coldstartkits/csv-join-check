
## v1.0.1 - 2026-12-13

No change to the tool. Three tests now prove the claim the README makes.

Added:

- Three tests that perform the join row against row in the test and compare the result with the tool's projection: duplicates on both sides, nothing matching, and a composite key. The README says the row counts are "computed exactly from the multiplicities rather than estimated"; before this, the tests compared the tool's arithmetic with the same formula written out again, which would not notice a projection that was wrong in a way the formula shared. Checked that they have teeth by dropping the multiplicity from the calculation: four tests fail.

- 29 tests, up from 26.

## v1.0.2 - 2026-12-14

The number of tests on the tests line is now checked.

Added:

- A test that reads the count out of README.md and compares it with the number of tests the suite actually runs. Writing the number down and never checking it is how a page ends up claiming a count the suite has left behind; adding a test now fails until the README says the new number. Teeth checked by adding a throwaway test and watching it fail.

- 30 tests, up from 29.
