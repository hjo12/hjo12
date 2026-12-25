# Public source counts

The overview describes public, non-fork repositories owned by hjo12, gaia-framework and kanban-tasker. The daily refresh discovers newly public repositories from all three owners. It includes archived projects, collaborators’ contributions, tests and examples. It skips the profile repo and excludes private projects. Repositories with no qualifying source do not contribute to the repository count. Each checked-in copy counts, including code shared across projects.

For each default branch commit, the collector downloads the public GitHub archive and runs cloc 2.06 with --by-file, --json and --skip-uniqueness. It counts code lines, excluding blanks and comments. The filters in config.toml and scripts/collect.py omit common dependency and generated paths, bundled viewer and audio scripts, documentation, metadata and non-source formats. These conventions can miss unmarked third-party or generated code. C/C++ headers are grouped with C++, Kotlin Gradle files with Kotlin and Arduino sketches with Arduino. The language count includes styles, markup and build formats.

Each refresh automatically includes new languages recognized by the pinned version of cloc that pass the source filters. The renderer checks labels for safe formatting, ranks the four largest categories and assigns chart colors. No language list needs updating. Files that cloc cannot recognize require a tool update or language definition.

Percentages use the exact line total. Rounding can cause small differences in displayed shares. The bar shows four leading categories and their combined remainder. Expand the table for exact counts. The technology panels are curated independently.

## Updating

Refresh profile runs at 05:23 UTC daily and can also be run manually from Actions on main. A read-only job validates cached counts against repository ID, commit and counting rules. It downloads and checksums cloc, skips links and never builds projects. The publishing job receives only aggregate data and writes the overview SVG variants and marked README block if changed.

To verify locally with Python 3.12 and Perl, run from the repository root.

```sh
python3 -m unittest discover -s tests -v
python3 -m scripts.collect
python3 -m scripts.render --dry-run
python3 -m scripts.render
git diff
```

The API uses GITHUB_TOKEN when available. Public requests also work within anonymous rate limits. Cache files stay under .cache. Review invalid label errors, unusually large drops, failed downloads or missing markers before retrying. The last published counts remain visible on failure. GitHub may disable schedules after 60 days of inactivity. Re-enable the workflow from Actions if needed.
