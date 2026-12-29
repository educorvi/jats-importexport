from unittest.mock import AsyncMock

import pytest
from api.models import UpdateArticlesResponse, UploadFileResponse
from api.routers import upload as upload_router
from api.services import modify
from fastapi import Request
from starlette.datastructures import UploadFile


@pytest.mark.parametrize(
    ("route", "field", "service_name"),
    [
        (upload_router.upload_zip, "zip_file", "upload_zip_service"),
        (upload_router.upload_xml, "xml_file", "upload_xml_service"),
        (upload_router.upload_docx, "docx_file", "upload_docx_service"),
    ],
)
async def test_upload_invalidates_full_and_partial_exports(mocker, route, field, service_name):
    request = mocker.Mock(spec=Request)
    request.headers = {"content-type": "application/json"}
    request.json = mocker.AsyncMock(return_value={field: "data:application/octet-stream;base64,YQ=="})
    uploaded_file = UploadFile(file=mocker.Mock(), filename="upload.bin")
    mocker.patch.object(upload_router, "_upload_file_from_data_uri", return_value=uploaded_file)
    mocker.patch(
        f"api.routers.upload.{service_name}",
        new=mocker.AsyncMock(return_value=UploadFileResponse(urls=["/articles/one", "/articles/two"])),
    )
    full_delete = mocker.patch.object(upload_router.EXPORT_CACHE, "delete", new=AsyncMock())
    partial_delete = mocker.patch.object(upload_router.PARTIAL_EXPORT_CACHE, "delete", new=AsyncMock())

    await route(request)

    expected_calls = [mocker.call(path, None) for path in ("/articles/one", "/articles/two")]
    assert full_delete.await_args_list == expected_calls
    assert partial_delete.await_args_list == expected_calls


async def test_link_related_articles_invalidates_full_and_partial_exports(mocker):
    adapter = mocker.Mock()
    adapter.link_related_articles.return_value = ["/articles/one", "/articles/two"]
    mocker.patch.object(modify, "get_adapter_instance", return_value=adapter)
    full_delete = mocker.patch.object(modify.EXPORT_CACHE, "delete", new=AsyncMock())
    partial_delete = mocker.patch.object(modify.PARTIAL_EXPORT_CACHE, "delete", new=AsyncMock())

    result = await modify.link_related_articles_service()

    assert result == UpdateArticlesResponse(updated_articles=["/articles/one", "/articles/two"])
    expected_calls = [mocker.call(path, None) for path in ("/articles/one", "/articles/two")]
    assert full_delete.await_args_list == expected_calls
    assert partial_delete.await_args_list == expected_calls


async def test_delete_article_invalidates_full_and_partial_exports(mocker):
    adapter = mocker.Mock()
    mocker.patch.object(modify, "get_adapter_instance", return_value=adapter)
    full_delete = mocker.patch.object(modify.EXPORT_CACHE, "delete", new=AsyncMock())
    partial_delete = mocker.patch.object(modify.PARTIAL_EXPORT_CACHE, "delete", new=AsyncMock())

    response = await modify.delete_article_service("/articles/one")

    assert response.status_code == 204
    full_delete.assert_awaited_once_with("/articles/one", None)
    partial_delete.assert_awaited_once_with("/articles/one", None)
