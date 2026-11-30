Local data root (git-ignored). Layout:

- `raw/`: immutable downloads exactly as received (bhavcopy zips, API dumps). Never edited.
- `clean/`: validated, typed Parquet.
- `derived/`: computed datasets (IV surfaces, factor scores), each with the code version that made it.
