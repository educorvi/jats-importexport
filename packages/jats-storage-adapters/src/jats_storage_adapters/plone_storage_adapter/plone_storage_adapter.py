"""Plone Storage Adapter implementation.

Connects to a live Plone CMS REST API to manage JATS documents and files.
"""

import logging
import os
from datetime import datetime
from typing import Any, cast, overload

import httpx
from httpx import HTTPStatusError
from jats_classes import Front, JATSClassInterface, JATSDocument

from ..errors import InternalError, PathNotFoundExpection
from ..interface import GetJATSDocumentOptions as BaseGetJATSDocumentOptions
from ..interface import StorageAdapter
from .download import REVIEW_STATE_MAPPING, PloneDownloadService, PloneGetJATSDocumentOptions
from .listing import PloneListingService
from .modify import PloneModifyService
from .upload import PloneUploadService
from .utils import get_external_url, get_path_from_plone_object, get_path_from_url, get_url_from_path

logger = logging.getLogger(__name__)


class PloneStorageAdapter(StorageAdapter):
    """Storage adapter interacting with a Plone instance over the REST API.

    Requires the following environment variables:
    - PLONE_BASE_URL: Root URL of Plone CMS (e.g. http://localhost:8080/Plone).
    - PLONE_USERNAME: Authenticated username for API operations.
    - PLONE_PASSWORD: Password corresponding to user credentials.
    """

    base_url: str
    external_url: str
    auth: tuple[str, str]
    httpx_client: httpx.Client

    def __init__(self):
        """Initialize storage adapter loading credentials from environment."""
        base_url = os.environ.get("PLONE_BASE_URL")
        if base_url is None:
            raise ValueError("PLONE_BASE_URL environment variable is not set")
        self.base_url = base_url.rstrip("/")
        self.external_url = get_external_url(self.base_url)

        username = os.environ.get("PLONE_USERNAME")
        password = os.environ.get("PLONE_PASSWORD")
        if username is None or password is None:
            raise ValueError("PLONE_USERNAME and PLONE_PASSWORD environment variables must be set")
        self.auth = (username, password)

        self.httpx_client = httpx.Client(
            timeout=60,
            auth=self.auth,
            headers={"Accept": "application/json", "X-UVNXS-Suppress-Cache-Invalidation": "1"},
            base_url=self.base_url,
        )

        super().__init__()

    def __del__(self) -> None:
        try:
            self.httpx_client.close()
        except Exception:
            pass

    # General methods

    def get_url_from_path(self, path: str) -> str:
        return get_url_from_path(self.base_url, path)

    def get_public_url_from_path(self, path: str) -> str:
        return get_url_from_path(self.external_url, path)

    def get_path_from_url(self, url: str) -> str:
        return get_path_from_url(self.base_url, url)

    def get_own_webcode_url(self, webcode: str | None) -> str | None:
        if webcode is None:
            return None
        return f"{self.external_url}/resolvewebcode/{webcode}"

    # Upload related methods

    def upload_file(self, file: bytes, filename: str, container: str, status: str | None = None) -> str:
        """Upload a binary file to Plone.

        Converts the content into base64 and posts a new 'File' or 'Image' content type.
        If ``status`` is provided, the uploaded object is given the same initial
        workflow status derived from the article's publication status.
        """
        try:
            return PloneUploadService(self.base_url, self.httpx_client).upload_file(file, filename, container, status)
        except Exception as e:
            logger.error(f"Error uploading file to {container}: {e}")
            raise InternalError(f"Error uploading file to {container}") from e

    def create_empty_article(
        self, front: Front, container: str, create_media_container: bool = False
    ) -> tuple[str, str | None]:
        """Create an empty Article with metadata from the provided Front object in the specified container."""
        try:
            upload_service = PloneUploadService(self.base_url, self.httpx_client)
            return upload_service.create_empty_article(front, container, create_media_container)
        except Exception as e:
            logger.error(f"Error creating empty article in {container}: {e}")
            raise InternalError(f"Error creating empty article in {container}") from e

    def create_article_content(self, document: JATSDocument, container: str) -> str:
        try:
            upload_service = PloneUploadService(self.base_url, self.httpx_client)
            return upload_service.create_article_content(document.article, container)
        except Exception as e:
            logger.error(f"Error creating article content in {container}: {e}")
            raise InternalError(f"Error creating article content in {container}") from e

    # Download / export related methods

    def get_media(self, path: str, filename: str, signature: str) -> tuple[bytes, str]:
        """Retrieve the binary content of a media file from Plone."""
        try:
            download_service = PloneDownloadService(self.base_url, self.httpx_client)
            return download_service.get_media(path, filename, signature)
        except InternalError:
            raise
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Error retrieving media file {filename} from {path}: {e}")
            raise InternalError(f"Error retrieving media file {filename} from {path}") from e

    @overload
    def get_jats_document(
        self, path: str, options: PloneGetJATSDocumentOptions
    ) -> tuple[JATSDocument, dict[str, Any]]: ...

    @overload
    def get_jats_document(
        self, path: str, options: BaseGetJATSDocumentOptions | None = None
    ) -> tuple[JATSDocument, dict[str, Any]]: ...

    def get_jats_document(
        self, path: str, options: BaseGetJATSDocumentOptions | None = None
    ) -> tuple[JATSDocument, dict[str, Any]]:
        """Retrieve and reconstruct a JATSDocument from Plone content nodes."""
        plone_options = cast(PloneGetJATSDocumentOptions | None, options)
        download_service = PloneDownloadService(self.base_url, self.httpx_client)

        url = self.get_url_from_path(path)

        try:
            article, fetch_meta = download_service.fetch_article(url, plone_options)
        except HTTPStatusError as e:
            if e.response.status_code == 404 and str(e.request.url) == url:
                raise PathNotFoundExpection(path) from e
            logger.error(f"Error fetching article at {url}: {e}")
            raise InternalError(f"Error fetching article at {url}") from e
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Error fetching article at {url}: {e}")
            raise InternalError(f"Error fetching article at {url}") from e

        return JATSDocument(article=article), fetch_meta

    def get_jats_document_part(
        self, path: str, sub_path: str, options: BaseGetJATSDocumentOptions | None = None
    ) -> tuple[JATSClassInterface, Front, int, dict[str, Any]]:
        """Retrieve a part of a JATSDocument from Plone.

        Returns a tuple containing the requested part of the JATS document, its front matter,
        and the additional level of the sub-path (meaning the offset needed to add to the heading levels)
        """
        article_url = self.get_url_from_path(path)
        part_path = f"{path.strip('/')}/{sub_path.strip('/')}"
        part_url = self.get_url_from_path(part_path)

        plone_options = cast(PloneGetJATSDocumentOptions | None, options)
        download_service = PloneDownloadService(self.base_url, self.httpx_client)

        try:
            part, front, fetch_meta = download_service.fetch_article_part(article_url, part_url, plone_options)
        except HTTPStatusError as e:
            if e.response.status_code == 404:
                if str(e.request.url) == part_url:
                    raise PathNotFoundExpection(part_path) from e
                if str(e.request.url) == article_url:
                    raise PathNotFoundExpection(path) from e
            logger.error(f"Error fetching article part at {e.request.url}: {e}")
            raise InternalError(f"Error fetching article part at {part_url}") from e
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Error fetching article part at {part_url}: {e}")
            raise InternalError(f"Error fetching article part at {part_url}") from e

        # Minus 2 because of body / back part and the part itself
        level = max(0, len(sub_path.strip("/").split("/")) - 2)

        return part, front, level, fetch_meta

    def get_metadata(self, path: str) -> Front:
        """Fetch the metadata of a JATS document from Plone."""
        download_service = PloneDownloadService(self.base_url, self.httpx_client)
        url = self.get_url_from_path(path)
        return download_service.get_metadata(url)

    def get_state(self, path: str) -> str | None:
        """Fetch the JATS publication state of an article."""
        download_service = PloneDownloadService(self.base_url, self.httpx_client)
        url = self.get_url_from_path(path)
        try:
            return download_service.get_state(url)
        except HTTPStatusError as e:
            if e.response.status_code == 404:
                raise PathNotFoundExpection(path) from e
            raise

    def get_structure_tree(self, path: str, max_level: int | None = None) -> list[dict]:
        """Retrieve the structure tree for a JATS document from Plone."""
        download_service = PloneDownloadService(self.base_url, self.httpx_client)
        url = self.get_url_from_path(path)
        return download_service.get_structure_tree(url, max_level)

    def get_related_articles(self, path: str) -> tuple[list[str], list[str]]:
        return PloneDownloadService(self.base_url, self.httpx_client).get_related_articles(path)

    def get_path_from_webcode(self, webcode: str) -> str:
        return PloneDownloadService(self.base_url, self.httpx_client).get_path_from_webcode(webcode)

    # Modify / automation related methods

    def link_related_articles(self) -> list[str]:
        """Link related articles in Plone (by using plone.relatedItems) based on metadata field 'related_articles'.

        This method links the listed articles from 'related_articles' (listed with the article-id) to the actual
        articles in Plone (using the @id = url) and saves them into relatedItems (attribute obtained from the
        plone.relateditems behavior). This is done for every article in the plone instance. All related articles that
        are found and linked will be deleted from the related_articles field afterwards. The method returns a list of
        all articles that have been updated.
        """
        articles = self.list_articles()[0]
        modify_service = PloneModifyService(self.base_url, self.httpx_client)
        updated_articles = []
        for article in articles:
            url = self.get_url_from_path(article)
            if modify_service.link_related_articles(url):
                updated_articles.append(article)
        return updated_articles

    def delete_article(self, path: str):
        """Deletes an Article from Plone including all child items (which also include assets)."""
        url = self.get_url_from_path(path)
        try:
            response = self.httpx_client.delete(url)
            response.raise_for_status()
        except HTTPStatusError as e:
            if e.response.status_code == 404 and str(e.request.url) == url:
                raise PathNotFoundExpection(path) from e
            logger.error(f"Error deleting article at {url}: {e}")
            raise InternalError(f"Error deleting article at {url}") from e
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Error deleting article at {url}: {e}")
            raise InternalError(f"Error deleting article at {url}") from e

    # Listing / querying related methods

    def list_articles(
        self,
        fachbereiche: list[str] | None = None,
        sachgebiete: list[str] | None = None,
        organisationseinheiten: list[str] | None = None,
        rubriken: list[str] | None = None,
        modified_since: datetime | None = None,
        get_webcodes: bool = False,
        batch_start: int = 0,
        batch_size: int | None = None,
        restrict_statuses: list[str] | None = None,
    ) -> tuple[list[str], int]:
        plone_restrict_statuses: list[str] | None = None
        if restrict_statuses is not None:
            plone_restrict_statuses = [
                plone_state
                for plone_state, jats_state in REVIEW_STATE_MAPPING.items()
                if jats_state in restrict_statuses
            ]
            if not plone_restrict_statuses:
                return [], 0
        items, total = PloneListingService(self.base_url, self.httpx_client).list_article_items(
            fachbereiche=fachbereiche,
            sachgebiete=sachgebiete,
            organisationseinheiten=organisationseinheiten,
            rubriken=rubriken,
            modified_since=modified_since,
            get_webcodes=get_webcodes,
            batch_start=batch_start,
            batch_size=batch_size,
            restrict_statuses=plone_restrict_statuses,
        )
        if get_webcodes:
            articles = [item.get("webcode") or "" for item in items]
        else:
            articles = [get_path_from_plone_object(self.base_url, item) for item in items]
        return articles, total

    def list_fachbereiche(self) -> list[str]:
        return PloneListingService(self.base_url, self.httpx_client).list_metadata_contents("fachbereich")

    def list_fachbereiche_tree(self) -> dict[str, list[str]]:
        fachbereiche = PloneListingService(self.base_url, self.httpx_client).list_metadata_contents("fachbereich")
        sachgebiete = {fachbereich: self.list_sachgebiete(fachbereich) for fachbereich in fachbereiche}
        return sachgebiete

    def list_sachgebiete(self, fachbereich: str | None = None) -> list[str]:
        return PloneListingService(self.base_url, self.httpx_client).list_metadata_contents(
            "sachgebiet", params={"fachbereich": fachbereich} if fachbereich else None
        )
