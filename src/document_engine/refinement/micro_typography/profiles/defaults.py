from __future__ import annotations

from typing import Any, Dict


def default_micro_typography_config() -> Dict[str, Any]:
    return {
        "schema_version": "wordformatter-refinement-v2",
        "enabled": False,
        "mode": "apply",
        "safety_level": "conservative",
        "preserve_business_content": True,
        "require_exact_change_manifest": True,
        "max_layout_iterations": 2,
        "render_validation": "auto",
        "emit_language_report": True,
        "emit_cleanup_report": True,
        "table_defaults": {
            # Opt-in because a document-wide table profile is intentionally
            # stronger than the conservative language-only defaults.
            "enabled": False,
            "apply_to": "all",
            "style_name": None,
            "header_rows": "auto",
            "repeat_header": True,
            "fonts": {
                "ascii": "Times New Roman",
                "hAnsi": "Times New Roman",
                "eastAsia": "宋体",
                "cs": "Times New Roman",
            },
            "languages": {"val": "en-US", "eastAsia": "zh-CN"},
            "font_size_pt": 10.5,
            "format_protected_text": True,
            "horizontal_alignment": "center",
            "vertical_alignment": "center",
            "indentation_pt": {"left": 0, "right": 0, "first_line": 0},
            "paragraph_spacing_pt": {"before": 0, "after": 0},
            "line_spacing": 1.0,
            "clear_tab_stops": True,
            "cell_margins_twips": {"top": 60, "bottom": 60, "left": 80, "right": 80},
            "row_break_policy": "avoid",
            "long_row_character_threshold": 320,
            "header": {"bold": True},
            "body": {},
            "cleanup": {
                "enabled": True,
                "trim_cell_edges": True,
                "collapse_redundant_spaces": True,
                "remove_manual_line_breaks": True,
                "remove_redundant_tabs": True,
                "delete_redundant_empty_paragraphs": True,
            },
        },
        "language_profiles": {
            "zh_hans": {
                "scripts": ["Han"],
                "fonts": {"eastAsia": "宋体"},
                "lang": {"eastAsia": "zh-CN"},
            },
            "latin_default": {
                "scripts": ["Latin", "Greek", "Cyrillic"],
                "fonts": {"ascii": "Times New Roman", "hAnsi": "Times New Roman"},
                "lang": {"val": "en-US"},
            },
            "rtl_safe": {
                "scripts": ["Arabic", "Hebrew"],
                "preserve_text": True,
                "allow_text_normalization": False,
            },
            "code": {
                "token_types": ["code", "command", "path", "windows_path", "unix_path", "url", "log"],
                "preserve_whitespace": True,
                "allow_text_normalization": False,
            },
        },
        "location_profiles": {
            "body": {"roles": ["body", "paragraph"]},
            "heading": {"role_prefixes": ["heading", "document_title"], "preserve_manual_emphasis": True},
            "table_body": {"container": "table_cell", "roles": ["table.body"], "preserve_manual_emphasis": True},
            "table_header": {"container": "table_cell", "roles": ["table.header"], "preserve_line_breaks": True},
            "caption": {"role_prefixes": ["caption"], "number_span_protected": True, "keep_with_object": True},
            "header_footer": {"parts": ["header", "footer"], "text_normalization": "audit_only"},
            "notes": {"parts": ["footnote", "endnote"], "text_normalization": "audit_only"},
        },
        "cleanup": {
            "blank_paragraphs": {
                "enabled": False,
                "action": "delete_only_when_proven_safe",
                "consolidate_consecutive": True,
                "preserve_single_between_structural_blocks": True,
                "convert_visual_spacing_to_paragraph_spacing": False,
            },
            "spaces": {
                "enabled": False,
                "trim_cjk_leading_trailing": True,
                "collapse_redundant_normal_spaces": True,
                "remove_space_before_cjk_closing_punctuation": True,
                "remove_space_after_cjk_opening_punctuation": True,
                "protect_nbsp": True,
                "protect_code_and_paths": True,
                "protect_english_word_boundaries": True,
                "protect_number_unit_policy": True,
            },
            "tabs": {
                "enabled": False,
                "remove_only_when_used_as_redundant_spacing": True,
                "preserve_list_and_alignment_tabs": True,
            },
        },
        "rules": [],
        "overrides": [],
    }
