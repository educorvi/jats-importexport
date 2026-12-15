# jats-importexport

A monorepo for uploading, parsing, converting, and storing [JATS XML](https://jats.nlm.nih.gov/) documents.

## Packages

| Package | Description |
|---|---|
| [`jats-classes`](packages/jats-classes) | Domain models and XML parser for JATS documents |
| [`jats-exporters`](packages/jats-exporters) | Export JATS documents to JATS XML or HTML |
| [`jats-storage-adapters`](packages/jats-storage-adapters) | Fetch and save JATS documents from/to external backends (e.g. Plone) |
| [`api-client`](packages/api-client) | Auto-generated Python client for the REST API |

## Applications

| Application | Description |
|---|---|
| [`api`](applications/api) | FastAPI REST service for uploading and exporting JATS documents |

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python ≥ 3.13.

```sh
make install    # install all workspace dependencies
make test       # run tests
make lint       # lint with ruff
make typecheck  # type-check with ty
```

## Utility scripts

Run these from the repository root with `uv run --package cli python <script> <args>`. Use `--help` for options.

| Script and arguments | Purpose |
|---|---|
| `scripts/ocf_to_zip.py 'input/*.ocf'` | Copy OCF archives to `.zip` files. |
| `scripts/unzip_ocf.py input/` | Extract each OCF into a same-named folder and **delete the archive** after successful extraction. |
| `scripts/compare_ocf_html.py input/` | Find OCFs recursively and compare both HTML exporters with and without sanitization. Write diffs and totals to a report. |
| `scripts/analyze/elements.py INPUT ELEMENT` | Report occurrences of a named JATS element. |
| `scripts/analyze/elements_children.py INPUT ELEMENT` | Report the direct children of a named JATS element. |
| `scripts/analyze/elements_split.py INPUT` | Report section-splitting and table-of-contents detections. |
| `scripts/analyze/find_dguv_links.py INPUT` | Find DGUV Webcode links. |
| `scripts/analyze/find_keywords.py INPUT` | Report elements marked with `specific-use="keyword"`. |
| `scripts/analyze/find_link_candidates.py INPUT` | Find DGUV title and number references in JATS body text. |
| `scripts/analyze/find_link_candidates2.py INPUT` | Scan JATS body text for DGUV references using a variant of the matching rules. |
| `scripts/analyze/find_link_candidates3.py STRINGS.json` | Find DGUV references in a JSON list of strings. |
| `scripts/analyze/find_link_candidates4.py INPUT` | Compare per-tag counts of DGUV references with and without block-level attribution. |

`INPUT` can be a JATS XML file, ZIP or OCF archive, or directory. The analysis scripts share the scanner in `scripts/analyze/files.py`.

For HTML comparisons, use `--exact` for verbatim comparisons, `--report FILE` to choose the report path, and `-j N` to set the worker count. The default is two fewer than the available logical CPUs, with a minimum of one.

## Docker

```sh
make build-image  # build ghcr.io/educorvi/jats-importexport:latest
make push-image   # build and push
```
