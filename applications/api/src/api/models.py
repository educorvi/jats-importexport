from enum import StrEnum
from urllib.parse import urlparse

from jats_classes import Front
from pydantic import BaseModel, Field, RootModel, field_validator

# HTTP Error Responses


# 400 Bad Request
class HTTP400BadRequest(BaseModel):
    detail: str = Field(default="Bad request.", examples=["Bad request."])


# 404 Not Found
class HTTP404NotFound(BaseModel):
    detail: str = Field(
        default="The requested resource was not found.", examples=["The requested resource was not found."]
    )


class HTTP409Conflict(BaseModel):
    detail: str = Field(default="Conflict.", examples=["Conflict occurred."])


# 413 Payload Too Large
class HTTP413PayloadTooLarge(BaseModel):
    detail: str = Field(default="The uploaded file is too large.", examples=["The uploaded file is too large."])


# 415 Unsupported Media Type
class HTTP415UnsupportedMediaType(BaseModel):
    detail: str = Field(default="Unsupported media type.", examples=["Unsupported media type."])


# 422 Unprocessable Entity
class HTTP422UnprocessableEntity(BaseModel):
    detail: str = Field(default="Unprocessable entity.", examples=["Unprocessable content."])


# 500 Internal Server Error
class HTTP500InternalServerError(BaseModel):
    detail: str = Field(default="An unexpected error occurred.", examples=["An unexpected error occurred."])


# 200 Responses


class UploadFileResponse(BaseModel):
    urls: list[str] = Field(
        description="The URLs of the uploaded files",
        examples=[["http://example.com/files/uploaded_file1", "http://example.com/files/uploaded_file2"]],
    )


class UpdateArticlesResponse(BaseModel):
    updated_articles: list[str] = Field(
        description="The list of updated article paths (relative to the storage base URL)",
        examples=[["articles/article1.xml", "articles/article2.xml"]],
    )


class JatsDocumentResponse(BaseModel):
    jats: str = Field(description="The JATS XML document")


class HtmlDocumentResponse(BaseModel):
    toc: str = Field(description="The HTML of the table of contents")
    header: str = Field(description="The HTML of the article header")
    metadata: str = Field(description="The HTML of the metadata section")
    content: str = Field(description="The HTML of the main content section")


class HtmlDocumentPartialResponse(BaseModel):
    html: str = Field(description="The HTML document (main content)")


class MarkdownDocumentResponse(BaseModel):
    md: str = Field(description="The Markdown document")


class PdfVariantEnum(StrEnum):
    A_3A = "pdf/a-3a"
    UA_1 = "pdf/ua-1"
    UA_2 = "pdf/ua-2"


DEFAULT_PDF_VARIANT = PdfVariantEnum.UA_2


class MetadataResponse(BaseModel):
    metadata: Front = Field(description="The metadata")


class StructureTreeEntry(BaseModel):
    id: str = Field(description="The ID of the article part")
    path: str = Field(description="The path of the article part, relative to the article base path")
    level: int = Field(description="The level of the article part")
    type: str = Field(description="The type of the article part")
    children: list["StructureTreeEntry"] = Field(description="The child entries of the article part, if any")


class StructureTreeResponse(BaseModel):
    tree: list[StructureTreeEntry] = Field(description="The list of structure tree entries")


class CacheClearedResponse(BaseModel):
    message: str = Field(description="Confirmation message for cache clearance")


class CacheStatus(BaseModel):
    implementation: str = Field(description="The cache implementation")
    items_in_cache: int = Field(description="The number of items currently in the cache")


class CacheStatusResponse(RootModel[dict[str, CacheStatus]]):
    pass


class ListBatching(BaseModel):
    current: str = Field(description="URL of the current batch")
    next: str | None = Field(description="URL of the next batch, if one exists")
    previous: str | None = Field(description="URL of the previous batch, if one exists")
    first: str = Field(description="URL of the first batch")
    last: str = Field(description="URL of the last batch")


class ListArticlesResponse(BaseModel):
    articles: list[str] = Field(description="The list of article paths (relative to the storage base URL)")
    count: int = Field(description="The total number of matching articles across all batches")
    batching: ListBatching = Field(description="Links for navigating between batches")


class ListFachbereicheResponse(BaseModel):
    fachbereiche: list[str] = Field(description="The list of Fachbereiche")


class ListSachgebieteResponse(BaseModel):
    sachgebiete: list[str] = Field(description="The list of Sachgebiete")


class ListFachbereichWithSachgebiete(BaseModel):
    fachbereich: str = Field(description="The Fachbereich")
    sachgebiete: list[str] = Field(description="The list of Sachgebiete associated with the Fachbereich")


class ListFachbereicheTreeResponse(BaseModel):
    fachbereiche: list[ListFachbereichWithSachgebiete] = Field(
        description="A tree structure of Fachbereiche and their associated Sachgebiete",
        examples=[{"fachbereich": "law", "sachgebiete": ["civil-law", "criminal-law"]}],
    )


class AsyncExportAccepted(BaseModel):
    status: str = Field(description="The status of the export")


MAX_LINK_REPLACEMENTS = 1000
MAX_LINK_REPLACEMENT_TEXT_LENGTH = 256
MAX_LINK_REPLACEMENT_HREF_LENGTH = 2048
_LINK_REPLACEMENT_ALLOWED_SCHEMES = frozenset({"http", "https"})
_LINK_REPLACEMENT_FORBIDDEN_HREF_CHARS = frozenset("<>\"'`\\()[]")


class LinkReplacementsRequest(BaseModel):
    """Request body for exports that replace matched link candidates with custom hrefs."""

    link_replacements: dict[str, str] = Field(
        default_factory=dict,
        max_length=MAX_LINK_REPLACEMENTS,
        description=(
            "Maps the exact text of a link candidate (e.g. 'DGUV Vorschrift 40') to the href it should link to."
            " Only http and https URLs are accepted."
        ),
        examples=[{"DGUV Vorschrift 40": "https://example.org/v40"}],
    )

    @field_validator("link_replacements")
    @classmethod
    def validate_link_replacements(cls, value: dict[str, str]) -> dict[str, str]:
        for text, href in value.items():
            if not text.strip() or len(text) > MAX_LINK_REPLACEMENT_TEXT_LENGTH:
                raise ValueError(f"Link text must be 1-{MAX_LINK_REPLACEMENT_TEXT_LENGTH} characters long.")
            if not href or len(href) > MAX_LINK_REPLACEMENT_HREF_LENGTH:
                raise ValueError(f"Link URL must be 1-{MAX_LINK_REPLACEMENT_HREF_LENGTH} characters long.")
            parsed = urlparse(href)
            if parsed.scheme.lower() not in _LINK_REPLACEMENT_ALLOWED_SCHEMES or not parsed.netloc:
                raise ValueError("Link URLs must be absolute http or https URLs.")
            if any(
                char.isspace()
                or ord(char) < 0x20
                or ord(char) == 0x7F
                or char in _LINK_REPLACEMENT_FORBIDDEN_HREF_CHARS
                for char in href
            ):
                raise ValueError("Link URLs must not contain whitespace, control characters or any of <>\"'`\\()[]).")
        return value
