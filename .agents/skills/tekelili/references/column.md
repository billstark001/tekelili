# Can we remove the alias when we rename a column?

A database migration changes `users.old_name` to `users.new_name`. The question is which occurrences of `old_name` can change. In this exercise the project uses the predicate `读取` for reads.

Run from the installed skill directory with its matching `tkll` on PATH. [Setup](../scripts/setup.sh) creates one temporary project and previews and applies a fixed batch there. It prints the directory for follow-up. Warnings about missing relocation context are expected for a one-line query.

```sh
work=$(sh scripts/setup.sh column) && (
  set -e
  cd "$work"
  pwd
  tkll find --target api
  cat contract.md
  tkll find --source query.sql:1:8
  tkll find --source query.sql:1:20
  tkll expand column --incoming --relation 读取
  tkll status reads
  tkll status outputs
  cat query.sql
  grep -n old_name *.sql
  tkll find --source report.sql:1
  tkll find --target report
  ls
)
```

The contract ties the output key to legacy client retirement. Positions 8–15 identify the column read by the query. Positions 20–27 identify the result field. The API serializes that name directly. Keep the contract on the API so it survives later changes to the query.

A compatible proposal is `SELECT new_name AS old_name FROM users`. No retirement evidence is provided. The report uses `${table}` and the deployment configuration is absent. If that variable resolves to `users`, check the report for migration. If it resolves to `archive_users`, this rename alone gives no reason to change the report.

Stop with a proposed SQL change and a request for the deployment mapping. Do not count the report as a confirmed reader. Only the disposable setup writes anything. If setup conflicts, start again in a fresh directory and inspect the new receipt with `tkll history`.
