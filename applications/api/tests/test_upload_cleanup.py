import io
import tempfile

import pytest
from api.routers import upload as upload_router
from api.services import upload
from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser


async def make_multipart_request(mocker, field=None):
    body = io.BytesIO()
    boundary = "test-boundary"
    fields = {"extra": b"extra"} if field is None else {field: b"selected", "extra": b"extra"}
    for name, content in fields.items():
        body.write(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{name}.bin"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n".encode()
        )
        body.write(content + b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    content = body.getvalue()

    async def receive():
        return {"type": "http.request", "body": content, "more_body": False}

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/upload",
            "headers": [(b"content-type", f"multipart/form-data; boundary={boundary}".encode())],
        },
        receive=receive,
    )
    mocker.patch.object(MultiPartParser, "spool_max_size", 1)
    return request


@pytest.mark.parametrize(
    ("route", "field", "service_name"),
    [
        (upload_router.upload_zip, "zip_file", "upload_zip_service"),
        (upload_router.upload_xml, "xml_file", "upload_xml_service"),
        (upload_router.upload_docx, "docx_file", "upload_docx_service"),
    ],
)
async def test_multipart_form_closes_all_files_on_service_error(mocker, route, field, service_name):
    request = await make_multipart_request(mocker, field)
    form = await request.form()
    uploaded_files = [value for value in form.values() if isinstance(value, UploadFile)]
    mocker.patch(f"api.routers.upload.{service_name}", side_effect=HTTPException(status_code=500))

    with pytest.raises(HTTPException):
        await route(request)

    assert len(uploaded_files) == 2
    assert all(uploaded_file.file.closed for uploaded_file in uploaded_files)


@pytest.mark.parametrize("route", [upload_router.upload_zip, upload_router.upload_xml, upload_router.upload_docx])
async def test_multipart_form_closes_files_on_missing_field(mocker, route):
    request = await make_multipart_request(mocker)
    form = await request.form()
    uploaded_files = [value for value in form.values() if isinstance(value, UploadFile)]

    with pytest.raises(HTTPException) as exc_info:
        await route(request)

    assert exc_info.value.status_code == 422
    assert len(uploaded_files) == 1
    assert uploaded_files[0].file.closed


@pytest.mark.parametrize("service_name", ["upload_zip", "upload_docx"])
@pytest.mark.parametrize("disk_backed", [False, True])
async def test_adapter_creation_failure_closes_upload(mocker, service_name, disk_backed):
    raw_file = tempfile.SpooledTemporaryFile(max_size=1) if disk_backed else io.BytesIO()
    raw_file.write(b"content")
    raw_file.seek(0)
    uploaded_file = UploadFile(file=raw_file, filename="upload.bin")
    mocker.patch("api.services.upload.get_adapter_instance", side_effect=HTTPException(status_code=500))

    with pytest.raises(HTTPException):
        await getattr(upload, service_name)(uploaded_file)

    assert raw_file.closed
