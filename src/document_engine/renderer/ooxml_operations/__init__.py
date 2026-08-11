from __future__ import annotations

from document_engine.renderer.operation_registry import OperationRegistry

from .bookmark_ops import BookmarkOperationHandler
from .field_ops import FieldOperationHandler, TextSpanOperationHandler, TocOperationHandler
from .header_footer_ops import HeaderFooterOperationHandler
from .image_ops import ImageOperationHandler
from .metadata_ops import MetadataOperationHandler
from .note_ops import NoteOperationHandler
from .numbering_ops import NumberingOperationHandler
from .paragraph_ops import ParagraphOperationHandler
from .section_ops import SectionOperationHandler
from .table_ops import TableOperationHandler, TableProfileOperationHandler
from .cleanup_ops import ReviewMarkerOperationHandler, SafeEmptyParagraphOperationHandler
from .component_ops import ComponentImportOperationHandler
from .run_span_ops import CharacterProfileOperationHandler, ExactTextSpanOperationHandler


def register_refinement_handlers(registry: OperationRegistry) -> None:
    field = FieldOperationHandler()
    registry.register("field.create_seq", field)
    registry.register("field.create_caption_number", field)
    registry.register("field.create_ref", field)
    registry.register("field.create_pageref", field)
    registry.register("field.hide_legacy_control", field)
    registry.register("text.replace_span", TextSpanOperationHandler())
    registry.register("bookmark.add", BookmarkOperationHandler())
    registry.register("toc.insert", TocOperationHandler())
    numbering = NumberingOperationHandler()
    registry.register("numbering.apply_heading", numbering)
    registry.register("numbering.apply_list", numbering)
    registry.register("section.wrap_landscape", SectionOperationHandler())
    registry.register("section.configure_page_numbering", SectionOperationHandler())
    registry.register("section.configure_regions", SectionOperationHandler())
    registry.register("section.apply_page_setup", SectionOperationHandler())
    registry.register("section.insert_break", SectionOperationHandler())
    registry.register("table.format", TableOperationHandler())
    registry.register("micro.apply_table_profile", TableProfileOperationHandler())
    registry.register("image.fit", ImageOperationHandler())
    paragraph = ParagraphOperationHandler()
    for name in {
        "formula.format", "paragraph.format_semantic", "appendix.format_heading", "bibliography.format_entry",
    }:
        registry.register(name, paragraph)
    registry.register("metadata.set_core", MetadataOperationHandler())
    registry.register("component.import", ComponentImportOperationHandler())
    registry.register("notes.apply_style", NoteOperationHandler())
    registry.register("header_footer.set_page_fields", HeaderFooterOperationHandler())
    character_profile = CharacterProfileOperationHandler()
    for name in {
        "micro.apply_character_profile", "apply_character_profile_to_span", "set_script_font_slots",
        "set_run_language", "split_run_at_grapheme_boundary", "set_no_break_character",
        "set_east_asian_layout_properties",
    }:
        registry.register(name, character_profile)
    exact_replace = ExactTextSpanOperationHandler()
    for name in {
        "cleanup.replace_text_span_exact", "replace_text_span_exact", "remove_redundant_whitespace_span",
        "normalize_whitespace_span", "remove_redundant_tab",
    }:
        registry.register(name, exact_replace)
    safe_delete = SafeEmptyParagraphOperationHandler()
    for name in {"cleanup.delete_safe_empty_paragraph", "delete_safe_empty_paragraph", "consolidate_safe_empty_paragraphs"}:
        registry.register(name, safe_delete)
    registry.register("mark_for_review", ReviewMarkerOperationHandler())


__all__ = ["register_refinement_handlers"]
