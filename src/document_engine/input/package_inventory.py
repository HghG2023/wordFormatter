from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict

from lxml import etree

from document_engine.utils.errors import InputDocxError


MAX_PACKAGE_ENTRIES = 10_000
MAX_TOTAL_UNCOMPRESSED = 1_000_000_000
MAX_SINGLE_PART = 256_000_000
MAX_COMPRESSION_RATIO = 1_000

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def sha256_file(path: str | Path) -> str:
    """Return a prefixed SHA-256 digest for a file."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def inspect_docx_package(path: str | Path) -> Dict[str, Any]:
    """Validate safe ZIP limits and inventory protected DOCX package facts."""

    source = Path(path)
    if not source.exists() or not source.is_file() or source.suffix.lower() != ".docx":
        raise InputDocxError(f"Input is not an existing DOCX file: {source}")
    try:
        with zipfile.ZipFile(source) as archive:
            all_infos = archive.infolist()
            _validate_zip_limits(all_infos)
            names = {info.filename for info in all_infos}
            required = {"[Content_Types].xml", "word/document.xml", "word/_rels/document.xml.rels"}
            missing = sorted(required - names)
            if missing:
                raise InputDocxError("DOCX package is missing required parts.", details={"missing": missing})
            parts = []
            media = []
            # ZIP directory markers are archive metadata, not OPC package
            # parts.  Word/python-docx may omit them on a lossless resave, so
            # including them creates false package/media integrity failures.
            for info in all_infos:
                if info.is_dir() or info.filename.endswith("/"):
                    continue
                payload = archive.read(info.filename)
                entry = {
                    "part_name": info.filename,
                    "size": info.file_size,
                    "compressed_size": info.compress_size,
                    "sha256": f"sha256:{hashlib.sha256(payload).hexdigest()}",
                }
                parts.append(entry)
                if info.filename.startswith("word/media/"):
                    media.append(entry)
            document_xml = archive.read("word/document.xml")
            rels_xml = archive.read("word/_rels/document.xml.rels")
    except zipfile.BadZipFile as exc:
        raise InputDocxError("Input DOCX is not a valid ZIP package.") from exc
    except RuntimeError as exc:
        raise InputDocxError("Encrypted DOCX packages are not supported.") from exc

    facts = _xml_facts(document_xml, rels_xml, [entry["part_name"] for entry in parts])
    return {
        "schema_version": "source-inventory-v1",
        "source_path": str(source),
        "source_sha256": sha256_file(source),
        "package_part_count": len(parts),
        "parts": parts,
        "media": media,
        **facts,
    }


def visible_text_hash(path: str | Path) -> str:
    """Hash visible body text tokens without depending on style markup."""

    with zipfile.ZipFile(path) as archive:
        document_xml = archive.read("word/document.xml")
    root = _parse_xml(document_xml, "word/document.xml")
    tokens: list[str] = []
    for element in root.iter():
        local = etree.QName(element).localname
        if local == "t":
            tokens.append(element.text or "")
        elif local == "tab":
            tokens.append("\t")
        elif local in {"br", "cr"}:
            tokens.append("\n")
        elif local == "noBreakHyphen":
            tokens.append("‑")
        elif local == "softHyphen":
            tokens.append("\u00ad")
        elif local in {"p", "tr", "tc"}:
            tokens.append(f"\u241e{local}\u241f")
    return f"sha256:{hashlib.sha256(''.join(tokens).encode('utf-8')).hexdigest()}"


def _validate_zip_limits(infos: list[zipfile.ZipInfo]) -> None:
    if len(infos) > MAX_PACKAGE_ENTRIES:
        raise InputDocxError("DOCX package has too many entries.", details={"count": len(infos)})
    total = 0
    for info in infos:
        normalized = PurePosixPath(info.filename)
        if normalized.is_absolute() or ".." in normalized.parts:
            raise InputDocxError("DOCX package contains an unsafe path.", details={"part": info.filename})
        if info.file_size > MAX_SINGLE_PART:
            raise InputDocxError("DOCX package part exceeds the size limit.", details={"part": info.filename})
        ratio = info.file_size / max(info.compress_size, 1)
        if ratio > MAX_COMPRESSION_RATIO and info.file_size > 1_000_000:
            raise InputDocxError("DOCX package contains a suspicious compression ratio.", details={"part": info.filename})
        total += info.file_size
    if total > MAX_TOTAL_UNCOMPRESSED:
        raise InputDocxError("DOCX package exceeds the uncompressed size limit.", details={"size": total})


def _parse_xml(payload: bytes, part_name: str) -> etree._Element:
    try:
        return etree.fromstring(payload, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))
    except etree.XMLSyntaxError as exc:
        raise InputDocxError("DOCX contains invalid XML.", details={"part": part_name}) from exc


def _xml_facts(document_xml: bytes, rels_xml: bytes, part_names: list[str]) -> Dict[str, Any]:
    document = _parse_xml(document_xml, "word/document.xml")
    rels = _parse_xml(rels_xml, "word/_rels/document.xml.rels")
    body = document.find(f"{{{W_NS}}}body")
    body_children = list(body) if body is not None else []
    relationships = list(rels.findall(f"{{{REL_NS}}}Relationship"))
    image_relationships = [rel for rel in relationships if str(rel.get("Type", "")).endswith("/image")]
    hyperlink_relationships = [rel for rel in relationships if str(rel.get("Type", "")).endswith("/hyperlink")]
    return {
        "body_block_count": len(body_children),
        "paragraph_count": sum(1 for child in body_children if etree.QName(child).localname == "p"),
        "table_count": sum(1 for child in body_children if etree.QName(child).localname == "tbl"),
        "image_relationship_count": len(image_relationships),
        "hyperlink_relationship_count": len(hyperlink_relationships),
        "header_part_count": sum(1 for name in part_names if name.startswith("word/header") and name.endswith(".xml")),
        "footer_part_count": sum(1 for name in part_names if name.startswith("word/footer") and name.endswith(".xml")),
        "section_count": len(document.findall(f".//{{{W_NS}}}sectPr")),
        "field_count": len(document.findall(f".//{{{W_NS}}}fldChar")),
        "bookmark_count": len(document.findall(f".//{{{W_NS}}}bookmarkStart")),
    }
