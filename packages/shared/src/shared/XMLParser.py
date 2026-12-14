from pathlib import Path
from urllib.parse import unquote, urlparse

from lxml import etree

_JATS_DTD_DIRECTORY = Path(__file__).parent / "dtd-files"


class _LocalDTDResolver(etree.Resolver):
    """Resolve only bundled DTD resources; never fall back to external loading."""

    def __init__(self, dtd_directory: Path):
        super().__init__()
        self.dtd_directory = dtd_directory.resolve()

    def resolve(self, system_url: str | None, public_id: str | None, context: object):
        if not system_url:
            raise etree.XMLSyntaxError("External XML resource is not allowed", 0, 0, 0)
        requested_path = Path(unquote(urlparse(system_url).path))
        if ".." in requested_path.parts:
            raise etree.XMLSyntaxError("External XML resource is not allowed", 0, 0, 0)

        dtd_path = (self.dtd_directory / requested_path).resolve() if not requested_path.is_absolute() else None
        if dtd_path is None or not is_path_within(self.dtd_directory, dtd_path) or not dtd_path.is_file():
            matches = list(self.dtd_directory.rglob(requested_path.name))
            if len(matches) != 1:
                raise etree.XMLSyntaxError("External XML resource is not allowed", 0, 0, 0)
            dtd_path = matches[0].resolve()

        if not is_path_within(self.dtd_directory, dtd_path) or dtd_path.suffix not in {".dtd", ".ent", ".mod"}:
            raise etree.XMLSyntaxError("External XML resource is not allowed", 0, 0, 0)

        return self.resolve_filename(str(dtd_path), context)


def create_xml_parser() -> etree.XMLParser:
    """Create a parser that resolves only local DTDs and their local entities."""
    dtd_directory = _JATS_DTD_DIRECTORY
    parser = etree.XMLParser(
        load_dtd=dtd_directory is not None,
        resolve_entities=dtd_directory is not None,
        no_network=True,
    )
    if dtd_directory is not None:
        parser.resolvers.add(_LocalDTDResolver(dtd_directory))
    return parser


def is_path_within(parent: Path, child: Path) -> bool:
    """Check if the child path is within the parent directory."""
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False
