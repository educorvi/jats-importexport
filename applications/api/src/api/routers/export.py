import logging

from fastapi import APIRouter, Depends, Response

from api.auth import APIKeyLevel, Permission
from api.models import (
    DEFAULT_PDF_VARIANT,
    HtmlDocumentResponse,
    HTTP404NotFound,
    HTTP409Conflict,
    HTTP422UnprocessableEntity,
    JatsDocumentResponse,
    LinkReplacementsRequest,
    MarkdownDocumentResponse,
    MetadataResponse,
    PdfVariantEnum,
    StructureTreeResponse,
)
from api.services.common import resolve_export_path
from api.services.export import (
    html_export,
    jats_export,
    md_export,
    metadata_export,
    pdf_export,
    structure_tree_export,
    zip_export,
)

router = APIRouter(prefix="/export", tags=["Export"])

logger = logging.getLogger(__name__)

LINK_REPLACEMENTS_DESCRIPTION = (
    "Same output as the corresponding `GET /export` endpoint, but each link candidate whose matched text is a key"
    " in `link_replacements` links to the provided URL instead of the matching article."
    " Results with a non-empty `link_replacements` are not cached."
)


@router.get(
    "/jats",
    operation_id="export_jats",
    response_model=JatsDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def export_jats(
    path: str = Depends(resolve_export_path), api_key_level: APIKeyLevel = Depends(Permission.READ.check)
):
    return await jats_export(path, api_key_level)


@router.get(
    "/html",
    operation_id="export_html",
    response_model=HtmlDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def export_html(
    path: str = Depends(resolve_export_path),
    include_edit_links: bool = False,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    return await html_export(path, api_key_level, include_edit_links)


@router.get(
    "/md",
    operation_id="export_md",
    response_model=MarkdownDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def export_md(
    path: str = Depends(resolve_export_path),
    include_edit_links: bool = False,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    return await md_export(path, api_key_level, include_edit_links)


@router.get(
    "/pdf",
    operation_id="export_pdf",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
            "description": "PDF file",
        },
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def export_pdf(
    path: str = Depends(resolve_export_path),
    pdf_variant: PdfVariantEnum = DEFAULT_PDF_VARIANT,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    pdf_content, filename = await pdf_export(path, api_key_level, pdf_variant)
    return Response(
        content=pdf_content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        media_type="application/pdf",
    )


@router.get(
    "/zip",
    operation_id="export_zip",
    response_class=Response,
    responses={
        200: {
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
            "description": "ZIP file",
        },
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export a ZIP file containing the assets (if present) and all export formats",
    description=(
        "The assets (media files) are exported to a media directory (if present)."
        " In the exported JATS, HTML and Markdown files, the links to media files are replaced"
        " with the corresponding paths in the media directory."
        " In the PDF file, the media files are embedded directly."
    ),
)
async def export_zip(
    path: str = Depends(resolve_export_path),
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    zip_content, filename = await zip_export(path, api_key_level)
    return Response(
        content=zip_content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        media_type="application/zip",
    )


@router.get(
    "/metadata",
    operation_id="export_metadata",
    response_model=MetadataResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def export_metadata(
    path: str = Depends(resolve_export_path), api_key_level: APIKeyLevel = Depends(Permission.READ.check)
):
    front = await metadata_export(path, api_key_level)
    return MetadataResponse(metadata=front)


@router.get(
    "/structure-tree",
    operation_id="structure_tree",
    response_model=StructureTreeResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
)
async def structure_tree(
    path: str = Depends(resolve_export_path),
    max_level: int | None = None,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    toc_entries = await structure_tree_export(path, api_key_level, max_level)
    return StructureTreeResponse.model_validate({"tree": toc_entries})


@router.post(
    "/jats",
    operation_id="export_jats_with_link_replacements",
    response_model=JatsDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export JATS with custom link targets",
    description=LINK_REPLACEMENTS_DESCRIPTION,
)
async def export_jats_with_link_replacements(
    body: LinkReplacementsRequest,
    path: str = Depends(resolve_export_path),
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    return await jats_export(path, api_key_level, body.link_replacements)


@router.post(
    "/html",
    operation_id="export_html_with_link_replacements",
    response_model=HtmlDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export HTML with custom link targets",
    description=LINK_REPLACEMENTS_DESCRIPTION,
)
async def export_html_with_link_replacements(
    body: LinkReplacementsRequest,
    path: str = Depends(resolve_export_path),
    include_edit_links: bool = False,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    return await html_export(path, api_key_level, include_edit_links, body.link_replacements)


@router.post(
    "/md",
    operation_id="export_md_with_link_replacements",
    response_model=MarkdownDocumentResponse,
    responses={
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export Markdown with custom link targets",
    description=LINK_REPLACEMENTS_DESCRIPTION,
)
async def export_md_with_link_replacements(
    body: LinkReplacementsRequest,
    path: str = Depends(resolve_export_path),
    include_edit_links: bool = False,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    return await md_export(path, api_key_level, include_edit_links, body.link_replacements)


@router.post(
    "/pdf",
    operation_id="export_pdf_with_link_replacements",
    response_class=Response,
    responses={
        200: {
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
            "description": "PDF file",
        },
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export PDF with custom link targets",
    description=LINK_REPLACEMENTS_DESCRIPTION,
)
async def export_pdf_with_link_replacements(
    body: LinkReplacementsRequest,
    path: str = Depends(resolve_export_path),
    pdf_variant: PdfVariantEnum = DEFAULT_PDF_VARIANT,
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    pdf_content, filename = await pdf_export(path, api_key_level, pdf_variant, body.link_replacements)
    return Response(
        content=pdf_content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        media_type="application/pdf",
    )


@router.post(
    "/zip",
    operation_id="export_zip_with_link_replacements",
    response_class=Response,
    responses={
        200: {
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
            "description": "ZIP file",
        },
        404: {"model": HTTP404NotFound},
        409: {"model": HTTP409Conflict},
        422: {"model": HTTP422UnprocessableEntity},
    },
    summary="Export a ZIP file with custom link targets",
    description=LINK_REPLACEMENTS_DESCRIPTION,
)
async def export_zip_with_link_replacements(
    body: LinkReplacementsRequest,
    path: str = Depends(resolve_export_path),
    api_key_level: APIKeyLevel = Depends(Permission.READ.check),
):
    zip_content, filename = await zip_export(path, api_key_level, body.link_replacements)
    return Response(
        content=zip_content,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        media_type="application/zip",
    )
