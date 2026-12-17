
# Performance test pipeline (GitHub Actions + Taurus + JMeter + BlazeMeter)

Each test run uses **one column** of the test data CSV and **all of its rows**.
Columns rotate automatically:

| Run | Column |
|---|---|
| TEST-01 | A |
| TEST-02 | B |
| TEST-03 | C |
| TEST-04 | D |
| TEST-05 | A (starts over) |

The column is picked by `select_column.py` (Python), not by JSR223 / Groovy in the .jmx.

## Files

```
.
├── .github/workflows/ptest-automation.yml   pipeline (Actions tab -> Ptest Automation)
├── performance-test.jmx                     your JMeter test plan
├── Users.csv                                your test data: header A,B,C,D + usernames
├── application_cicd.yml                     Taurus: load profile, pass/fail, BlazeMeter
├── select_column.py                         picks the column, writes selected_users.csv
├── column-state.json                        rotation state, committed by the pipeline
├── requirements.txt                         Taurus version
├── .gitignore                               ignores selected_users.csv and artifacts/
└── README.md
```

`selected_users.csv` is generated on every run and not committed. `users.csv` and
`Users.csv` are both found automatically.

## What performance-test.jmx needs

1. No JSR223 elements for loading or assigning usernames (delete the setUp loader
   and the PreProcessor).
2. One **CSV Data Set Config**:

| Field | Value |
|---|---|
| Filename | `${__P(users_file,selected_users.csv)}` |
| File encoding | `UTF-8` |
| Variable Names | *(empty: the header gives USERNAME, username, selectedValue)* |
| Ignore first line | `False` |
| Delimiter | `,` |
| Allow quoted data? | `True` |
| Recycle on EOF? | `True` |
| Stop thread on EOF? | `False` |
| Sharing mode | `All threads` |

3. Requests use `${USERNAME}`. If they need a password, use `${__P(user_password)}`
   and add the `PTEST_USER_PASSWORD` secret.

The pipeline warns if the .jmx does not read `selected_users.csv` or still has JSR223.

## What one run does

1. Checks out the latest commit, installs Python, Java 17 and Taurus.
2. `select_column.py` picks the column (next in rotation, or the one typed in
   **test_column**), checks it has at least as many usernames as threads, and writes
   `selected_users.csv`.
3. Taurus runs `performance-test.jmx` with `application_cicd.yml`. BlazeMeter shows the
   report as `TEST-NN_<column>`, e.g. `TEST-02_B`.
4. JMeter logs and results are attached to the run.
5. `column-state.json` is committed, so the next run uses the next column.
   A failed test still counts (its column was used). A cancelled run does not.

Runs on the same branch queue one after another, so two runs never share a column.

## One-time setup

1. **Repository secrets** (Settings -> Secrets and variables -> Actions):
   - `BLAZEMETER_API_KEY_ID`, `BLAZEMETER_API_KEY_SECRET`
   - `PTEST_USER_PASSWORD` (optional)
2. **Branch protection**: the pipeline commits `column-state.json`; if the branch is
   protected, allow `github-actions[bot]` to bypass the rule.
3. **application_cicd.yml**: BlazeMeter `project` and `test`, JMeter `version`, load
   profile, and pass/fail limits with your transaction names.

## Running

Actions -> **Ptest Automation** -> Run workflow:

| Input | Meaning |
|---|---|
| test_column | Empty = next column. `C` = use column C now; the rotation continues from C |
| build_no | Optional, recorded in `column-state.json` |
| concurrency | Optional thread count, overrides `application_cicd.yml` |
| hold_for | Optional test length (`15m`, `1h`), overrides `application_cicd.yml` |

## Common tasks

```bash
python3 select_column.py --dry-run          # which test number and column come next
python3 select_column.py --column A         # write selected_users.csv for column A (local)
pip install -r requirements.txt
bzt application_cicd.yml                    # local run; nothing is sent to BlazeMeter
git checkout column-state.json              # undo the local state change before committing
```

**Start over at TEST-01 / column A:** commit this as `column-state.json`:

```json
{ "last_test_no": 0, "last_column_index": -1, "last_column": null, "history": [] }
```
