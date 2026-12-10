# jats-storage-adapters

Storage adapters for fetching and saving [`jats-classes`](../jats-classes) documents to external backends.

## Adapters

### `PloneStorageAdapter`

Reads and writes JATS documents to a [Plone CMS](https://plone.org/) instance via its REST API.

**Required environment variables:**

| Variable | Description |
|---|---|
| `PLONE_BASE_URL` | Root URL of the Plone instance (e.g. `http://localhost:8080/Plone`) |
| `PLONE_USERNAME` | Plone username |
| `PLONE_PASSWORD` | Plone password |
| `IEH_BASE_URL` | Public base URL of the Import Export Hub API, used to create media links (e.g. `http://localhost:8000`) |
| `LINK_SIGNING_KEY` | Secret key used to sign media links; keep it stable across API instances |

**Optional environment variables:**

| Variable | Description |
|---|---|
| `PLONE_EXTERNAL_URL` | External URL of the Plone instance (e.g. `http://localhost:8080/Plone`). Defaults to `PLONE_BASE_URL` if unset. |

```python
from jats_storage_adapters import PloneStorageAdapter

adapter = PloneStorageAdapter()

# Fetch a document
doc = adapter.get_jats_document("vol1/issue2/article")

# Save a document
url = adapter.save_jats_document(doc, "vol1/issue2")

# Upload a binary file
with open("figure.png", "rb") as f:
    url = adapter.upload_file(f, "vol1/issue2")
```

### `DiskStorageAdapter`

Set `STORAGE_ADAPTER=disk` and `DISK_STORAGE_ROOT=/path/to/articles` to select disk storage in the API. Plone is the default. For direct use, construct `DiskStorageAdapter(root="/path/to/articles")`.

Each article directory contains `article.xml` and an optional `media/` directory. Imports return a storage path such as `/journal/article-name` for subsequent exports and deletion. Set `IEH_BASE_URL` and `LINK_SIGNING_KEY` to serve attachments through the signed API media endpoint.

Article listing and webcode lookup scan the XML files. Related articles are resolved from stored webcodes, so the bulk link operation reports zero changes. Publication status stays in the XML.

## Extending

Implement `StorageAdapter` to support other backends:

```python
from jats_storage_adapters.interface import StorageAdapter


class MyAdapter(StorageAdapter):
    def upload_file(self, file, container, status): ...
    def get_jats_document(self, path): ...
    def save_jats_document(self, document, container): ...
```

## Requirements

- Python ≥ 3.13
- `httpx`, `jats-classes`
