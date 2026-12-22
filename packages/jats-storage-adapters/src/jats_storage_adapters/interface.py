"""Interface definitions for JATS document storage adapters.

Defines the abstract base StorageAdapter class used to fetch, upload,
and store JATS documents and arbitrary files in a repository backend.
"""

import abc
import enum
from datetime import datetime
from typing import Any, NotRequired, TypedDict

from jats_classes import Front, JATSClassInterface, JATSDocument

EDIT_PI = "<?section-edit-link {url}?>"


class GetJATSDocumentOptions(TypedDict):
    """Options for retrieving a JATSDocument from a storage adapter."""

    include_edit_links: NotRequired[bool | None]
    replace_copyright_restricted_images: NotRequired[bool | None]
    # Maps the exact matched text of a link candidate to the href that should be used for it.
    link_replacements: NotRequired[dict[str, str] | None]


class StorageAdapter(metaclass=abc.ABCMeta):
    """Abstract base class for all storage adapter implementations.

    Provides a contract for file upload and JATSDocument retrieving/saving.
    """

    # General methods

    @abc.abstractmethod
    def get_url_from_path(self, path: str) -> str:
        """Retrieve the URL for a JatsDocument from the storage system.

        Args:
            path: The path to the file in the storage system.

        Returns:
            The URL for the file.
        """
        raise NotImplementedError

    def get_public_url_from_path(self, path: str) -> str:
        """Retrieve the URL for a path that is reachable by readers of exported documents."""
        return self.get_url_from_path(path)

    def get_path_from_url(self, url: str) -> str:
        """Retrieve the storage path from an absolute storage URL."""
        raise NotImplementedError

    def get_own_webcode_url(self, webcode: str | None) -> str | None:
        """Retrieve the full URL for the given webcode."""
        raise NotImplementedError

    # Upload related methods

    @abc.abstractmethod
    def upload_file(self, file: bytes, filename: str, container: str, status: str | None = None) -> str:
        """Upload a binary file into a target container.

        Args:
            file: The binary file stream/object to upload.
            filename: The name of the file being uploaded.
            container: The path to the container in the storage system.
            status: Optional publication status of the article that the file
                belongs to. Storage backends that support per-object workflow status
                may use this status to set the initial state of the uploaded object.

        Returns:
            The path of the uploaded file, relative to the container, starting with "/".
        """
        raise NotImplementedError

    @abc.abstractmethod
    def create_empty_article(
        self, front: Front, container: str, create_media_container: bool = False
    ) -> tuple[str, str | None]:
        """Create an empty Article with metadata from the provided Front object in the specified container.

        Args:
            front: The Front object containing metadata for the article.
            container: The path to the container in the storage system.
            create_media_container: Whether to create a media container inside the article.

        Returns:
            A tuple containing the path of the created article and the path of the media container (if created).
        """
        raise NotImplementedError

    @abc.abstractmethod
    def create_article_content(self, document: JATSDocument, container: str) -> str:
        """Create the content of an article in the specified container.

        Args:
            document: The JATSDocument containing the article content.
            container: The path to the container in the storage system.

        Returns:
            The path of the article.
        """
        raise NotImplementedError

    # Download / export related methods

    @abc.abstractmethod
    def get_media(self, path: str, filename: str, signature: str) -> tuple[bytes, str]:
        """Retrieve the binary content of a media file from the storage system.

        Args:
            path: The path to the JATS document containing the media file in the storage system.
            filename: The name of the media file.
            signature: A signature for accessing the media file.

        Returns:
            A tuple of (file content bytes, content-type string).
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_jats_document(
        self, path: str, options: GetJATSDocumentOptions | None = None
    ) -> tuple[JATSDocument, dict[str, Any]]:
        """Retrieve a JATSDocument from the storage system.

        Args:
            path: The path to the document in the storage system.
            options: Additional options for retrieving the JATSDocument.

        Returns:
            A tuple containing:
                - A JATSDocument instance.
                - A dictionary with additional fetch metadata.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_jats_document_part(
        self, path: str, sub_path: str, options: GetJATSDocumentOptions | None = None
    ) -> tuple[JATSClassInterface, Front, int, dict[str, Any]]:
        """Retrieve a part of a JATSDocument from the storage system.

        Args:
            path: The path to the document in the storage system.
            sub_path: The sub-path within the JATS document.
            options: Additional options for retrieving the JATS document part.

        Returns:
            A tuple containing:
                - A JATSClassInterface instance representing the requested part of the document.
                - The Front of the article associated with the requested part of the document.
                - An integer representing the additional level of the sub-path (offset for heading levels).
                - A dictionary with additional fetch metadata.
        """
        raise NotImplementedError

    def get_metadata(self, path: str) -> Front:
        """Retrieve metadata for a JatsDocument from the storage system.

        Args:
            path: The path to the file in the storage system.

        Returns:
            A Front instance containing metadata for the file.
        """
        return self.get_jats_document(path)[0].article.front

    @abc.abstractmethod
    def get_state(self, path: str) -> str | None:
        """Return the JATS publication state of the article at ``path`` (e.g. ``veröffentlicht``).

        Raises ``PathNotFoundExpection`` if no article exists at ``path``.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_structure_tree(self, path: str, max_level: int | None = None) -> list[dict]:
        """Retrieve the structure tree for a JatsDocument from the storage system.

        Args:
            path: The path to the file in the storage system.
            max_level: The maximum depth of the structure tree to retrieve.

        Returns:
            A list of dictionaries representing the structure tree entries.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_related_articles(self, path: str) -> tuple[list[str], list[str]]:
        """Retrieve a list of related articles and translated articles for a JatsDocument from the storage system.

        Args:
            path: The path to the file in the storage system.

        Returns:
            A tuple containing two lists: the first list contains paths to related articles,
            and the second list contains paths to translated articles.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_path_from_webcode(self, webcode: str) -> str:
        """Retrieve a path to an article by its webcode from the storage system.
        Args:
            webcode: The webcode of the article.

        Returns:
            The path to the article corresponding to the given webcode.
        """
        raise NotImplementedError

    # Modify / automation related methods

    @abc.abstractmethod
    def link_related_articles(self) -> list[str]:
        """Link related articles and return the list of updated article paths."""
        raise NotImplementedError

    @abc.abstractmethod
    def delete_article(self, path: str):
        """Delete an article from the storage system."""
        raise NotImplementedError

    # Listing / querying related methods

    @abc.abstractmethod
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
        """List a range of articles and return it together with the total match count.

        ``modified_since`` limits results to articles modified after the given timestamp.
        ``get_webcodes`` determines whether to list the webcodes for the articles instead of their paths.
        ``batch_start`` is the zero-based index of the first article. A
        ``None`` ``batch_size`` requests all remaining articles.
        ``restrict_statuses`` limits results to articles with the specified JATS states. None means no restriction.
        """
        raise NotImplementedError

    @abc.abstractmethod
    def list_fachbereiche(self) -> list[str]:
        """List all available Fachbereiche."""
        raise NotImplementedError

    @abc.abstractmethod
    def list_fachbereiche_tree(self) -> dict[str, list[str]]:
        """List all available Fachbereiche along with their associated Sachgebiete in a tree structure."""
        raise NotImplementedError

    @abc.abstractmethod
    def list_sachgebiete(self, fachbereich: str | None = None) -> list[str]:
        """List all available Sachgebiete, optionally filtered by Fachbereich."""
        raise NotImplementedError


class AvailableStorageAdapters(enum.StrEnum):
    """Enumeration of available storage adapter implementations."""

    PLONE = "plone"

    def create_instance(self) -> StorageAdapter:
        """Factory method to create an instance of the storage adapter."""
        match self:
            case AvailableStorageAdapters.PLONE:
                from . import PloneStorageAdapter

                return PloneStorageAdapter()
            case _:
                raise ValueError(f"Storage adapter '{self.value}' is not supported.")

    @classmethod
    def create_instance_by_name(cls, name: str) -> StorageAdapter:
        """Create a storage adapter instance based on the adapter name.
        Throws ValueError if the adapter name is not supported.
        """
        try:
            adapter_enum = cls(name)
        except ValueError:
            raise ValueError(f"Storage adapter '{name}' is not supported.")
        return adapter_enum.create_instance()
