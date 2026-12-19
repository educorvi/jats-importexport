import abc
from collections.abc import Callable

from lxml import etree


class JATSClassInterface(metaclass=abc.ABCMeta):
    @abc.abstractmethod
    def to_xml(self) -> str:
        """Serialize the JATS class instance back to its XML representation."""
        raise NotImplementedError

    @abc.abstractmethod
    def replace_media_links(
        self,
        media_link_conversion: Callable[[etree.Element, str, tuple[bytes, str] | None], str],
        media_downloader: Callable[[str], tuple[bytes, str]] | None = None,
        cache: bool = True,
    ) -> dict[str, tuple[str, tuple[bytes, str] | None]] | None:
        """Replace media links in the document using the provided conversion function.

        Args:
            media_link_conversion: A callable that takes the original media URL and an optional
                tuple of (bytes, str) representing the downloaded media content and mimetype,
                and returns the new media URL.
            media_downloader: An optional callable to download media content given a URL.
            cache: A boolean indicating whether to cache the replaced links. If False, the method may return None.

        Returns:
            A dictionary mapping old media links to a tuple of (new media link, downloaded content as bytes and
            mimetype) or None if no media_downloader is provided or the download failed.
        """
        raise NotImplementedError
