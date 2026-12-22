# api

FastAPI REST service for uploading, storing, and exporting [JATS XML](https://jats.nlm.nih.gov/) documents.

## Endpoints

| Method   | Path           | Description                                                                                          |
|----------|----------------|------------------------------------------------------------------------------------------------------|
| `GET`    | `/status`      | Health check                                                                                         |
| `POST`   | `/upload/xml`  | Upload a JATS document as an XML file                                                                |
| `POST`   | `/upload/zip`  | Upload a JATS document as a ZIP archive                                                              |
| `GET`    | `/export/jats` | Retrieve and export a stored document as JATS XML                                                    |
| `GET`    | `/export/html` | Retrieve and export a stored document as HTML                                                        |
| `GET`    | `/cache/`      | Get `implementation` and `items_in_cache` for each cache                                             |
| `DELETE` | `/cache/`      | Clear the full and partial export caches (optionally for a specific `path` or `webcode`; requires `manage` permission) |

Upload endpoints accept either a `multipart/form-data` upload or a JSON body with a base64-encoded data URI (e.g.
`data:application/xml;base64,<data>`).

Export endpoints always return JSON.

An interactive API reference is available at `/docs` when the server is running.

## Running

```sh
uv run start-api
```

Or with Docker (from the repo root):

```sh
docker run -p 8000:8000 \
  -e API_KEY=your-secret-key \
  -e STORAGE_ADAPTER=plone \
  -e PLONE_BASE_URL=http://localhost:8080/Plone \
  -e PLONE_EXTERNAL_URL=http://localhost:8080/Plone \
  -e PLONE_USERNAME=admin \
  -e PLONE_PASSWORD=admin \
  -e IEH_BASE_URL=http://localhost:8000 \
  -e LINK_SIGNING_KEY=replace-with-a-stable-secret \
  ghcr.io/educorvi/jats-importexport:latest
```

Set `IEH_BASE_URL` to the public URL used by clients to reach this API. Generate a strong `LINK_SIGNING_KEY` and keep it stable across restarts and API instances.

## Authentication

Protected endpoints always require an API key. Configure `API_KEY` or an external key manager to authorize requests.
`/status` is always public.

Pass the key in the `X-API-Key` request header:

```sh
curl -H "X-API-Key: <your-key>" http://localhost:8000/export/jats?path=vol1/article
```

When neither a static key nor an external key manager is configured, protected endpoints reject all requests.


## Configuration

All settings are read from environment variables.

### Server

| Variable                 | Default   | Description                                                                                       |
|--------------------------|-----------|---------------------------------------------------------------------------------------------------|
| `API_KEY`                | *(unset)* | Static API key accepted in the `X-API-Key` header                                  |
| `API_KEY_MANAGER_URL`    | *(unset)* | Base URL of an external API key manager used to validate keys (requires `API_KEY_MANAGER_API_ID`) |
| `API_KEY_MANAGER_API_ID` | *(unset)* | API ID sent to the API key manager when validating keys                                           |
| `API_KEY_MANAGER_API_ID_EXTERNAL` | *(unset)* | External API ID sent to the API key manager when validating keys |
| `API_HOST`               | `0.0.0.0` | Bind host                                                                                         |
| `API_PORT`               | `8000`    | Bind port                                                                                         |
| `API_METRICS_PORT`       | `8222`    | Port serving Prometheus metrics at `/metrics`                                                     |
| `API_RELOAD`             | `false`   | Enable auto-reload (development only)                                                             |
| `API_WORKERS`            | `1`       | Number of worker processes                                                                        |
| `API_CORS_ORIGINS`       | `*`       | Comma-separated list of allowed CORS origins                                                      |
| `API_LIST_BATCH_SIZE`    | `200`     | Default and maximum number of articles returned by one `/list/` request                           |
| `API_EXTERNAL_EXPORT_ALLOWED_STATUSES` | `veröffentlicht` | Comma-separated JATS publication states (`veröffentlicht`, `intern veröffentlicht`, `privat`, `Entwurf`) that external API keys may list and export (normal, partial, async). Other articles return 404 |
| `API_VALIDATE_UPLOAD_XML` | `true` | Validate uploaded JATS XML against the XSD schema. Set to `false` to skip validation |

### Storage

| Variable                    | Default       | Description                                                                      |
|-----------------------------|---------------|----------------------------------------------------------------------------------|
| `STORAGE_ADAPTER`           | `plone`       | Storage backend to use (`plone`)                                                 |
| `STORAGE_CONTAINER`         | `jats-file`   | Default container path for JATS XML files                                        |
| `ASSETS_STORAGE_CONTAINER`  | `jats-assets` | Default container path for referenced asset files                                |
| `MAX_ZIP_FILE_COUNT`        | `10000`       | Maximum number of files allowed in an uploaded ZIP                               |
| `MAX_ZIP_UNCOMPRESSED_SIZE` | `536870912`   | Maximum uncompressed ZIP size in bytes (512 MB)                                  |
| `CACHE_IMPLEMENTATION`      | `inmemory`    | Cache backend (`inmemory`, `valkey`, `disk`, `plone`, or `hybrid`)                                            |
| `VALKEY_HOST`               | `localhost`   | Valkey hostname; falls back to deprecated `REDIS_HOST` when unset or empty       |
| `VALKEY_DB_EXPORT`          | `0`           | Integer database index used by the shared export cache and as its cache ID       |
| `VALKEY_DB_EXPORT_STATE`    | `1`           | Integer database index used by the shared export state cache and as its cache ID |
| `VALKEY_DB_EXPORT_PARTIAL` | `2` | Integer database index and cache ID for partial exports |
| `DISK_CACHE_DIR` | `Unset` | Writable parent directory for disk cache entries. Required when using `disk`. |
| `HYBRID_CACHE_STRING_BACKEND` | `Unset` | Backend for string values. Required when using `hybrid`. |
| `HYBRID_CACHE_FILE_BACKEND` | `Unset` | Backend for file values. Required when using `hybrid`. |

Plone-specific environment variables are documented in [`jats-storage-adapters`](../../packages/jats-storage-adapters).

## Caching

The API uses the backend selected by `CACHE_IMPLEMENTATION` for three caches.
`EXPORT_CACHE` stores results shared by synchronous and asynchronous exports,
`EXPORT_STATE_CACHE` tracks asynchronous jobs, and `PARTIAL_EXPORT_CACHE` stores partial exports.
Entries are keyed by the article path, export type, and the API key level value (the audience), so internal and external callers get separate cached exports.
PDF file lookups in the synchronous exporter apply to the default PDF variant.

- `inmemory` stores entries in each API worker and loses them on restart.
- `valkey` shares entries through the configured Valkey database for each cache.
- `disk` creates a directory per cache under `DISK_CACHE_DIR`. Entries persist across API restarts when the directory persists.
- `hybrid` sends string values to one backend and file values, including PDF and ZIP exports,
  to another. Choose `inmemory`, `valkey` or `disk` for each role.
  Hybrid cache invalidation runs on both backends, and its status sums their reported item counts.
- `plone` stores entries as Plone File objects. The API creates a folder for each
  cache under `PLONE_CACHE_PATH`. The configured account needs permission to
  read, create, update, and delete cache entries there. This backend is deprecated
  and untested. Its string storage is limited to ASCII.

For example, to keep strings in Valkey and files on disk, configure the API with:

```sh
CACHE_IMPLEMENTATION=hybrid
HYBRID_CACHE_STRING_BACKEND=valkey
HYBRID_CACHE_FILE_BACKEND=disk
DISK_CACHE_DIR=/var/cache/jats-importexport
```

Entries are identified by document path, export type, and optional subpath. The
cache strips leading and trailing slashes from paths and subpaths. HTML with edit
links uses a separate export type. Disk and Plone use hashed keys, and Valkey
uses keys in the form `vol1/article:ExportType.JATS:`.

The XML, ZIP, and DOCX upload endpoints invalidate full export entries for
each successfully saved article path. `GET /cache/` reports the status of
all three caches. `DELETE /cache/` clears full and partial export entries
across all paths or for the requested path or webcode. With `inmemory`,
management requests affect only the worker handling the request.

You can also manage the cache manually:

```sh
# Check cache status
curl -H "X-API-Key: <your-key>" http://localhost:8000/cache/

# Clear the full and partial export caches
curl -X DELETE -H "X-API-Key: <your-key>" http://localhost:8000/cache/

# Clear cache for a specific document
curl -X DELETE -H "X-API-Key: <your-key>" "http://localhost:8000/cache/?path=vol1/article"
```

For Valkey, an unfiltered clear calls asynchronous `FLUSHDB` on the full and partial export databases and deletes all keys in those databases.

## Prometheus cache metrics

`start-api` exposes metrics at `/metrics` on `API_METRICS_PORT` (default `8222`),
aggregated across API workers. Configure Prometheus to scrape this port.

`vur_hub_export_cache_requests_total{type="jats",result="hit",cache="EXPORT_CACHE"}` counts
completed cache lookups through `CacheInterface.get` and `CacheInterface.get_file`
with `hit` and `miss` results. The `cache` label uses the logical cache name,
so dashboards that used `cache_id` should group by `cache` instead.
Document paths are not metric labels. Misses are counted even if the subsequent export fails.
`Cache-Control` headers do not currently bypass or refresh the cache.

Cache hit percentage per export type and cache over five minutes:

```promql
100 * sum by (type, cache) (rate(vur_hub_export_cache_requests_total{result="hit"}[5m]))
  / sum by (type, cache) (rate(vur_hub_export_cache_requests_total[5m]))
```

Series with zero cache traffic in the window have an undefined (`NaN`) ratio.

## Generating the OpenAPI client

```sh
make update-client
```

This regenerates [`packages/api-client`](../../packages/api-client) from the current OpenAPI schema.
