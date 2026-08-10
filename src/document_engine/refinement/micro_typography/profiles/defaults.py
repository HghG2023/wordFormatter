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
        "format_protected_token_types": [],
        "table_defaults": {
            # Safe, template-first defaults: normalize table geometry without
            # imposing a generic style, font family, language, or text cleanup.
            "enabled": True,
            "preset": "company",
            "apply_to": "all",
            "style_name": None,
            "header_rows": "auto",
            "header_position": "top",
            "max_header_rows": 2,
            "repeat_header": True,
            "fonts": {},
            "languages": {},
            "font_size_pt": None,
            "format_protected_text": False,
            "horizontal_alignment": "auto",
            "vertical_alignment": "center",
            "indentation_pt": {"left": 0, "right": 0, "first_line": 0},
            "paragraph_spacing_pt": {"before": 0, "after": 0},
            "line_spacing": 1.0,
            "clear_tab_stops": True,
            "cell_margins_twips": {"top": 60, "bottom": 60, "left": 80, "right": 80},
            "row_break_policy": "auto",
            "long_row_character_threshold": 320,
            "border_preset": "preserve",
            "header": {
                "bold": True,
                "bold_once": True,
                "max_cell_characters": 48,
            },
            "body": {},
            "cleanup": {
                "enabled": False,
                "trim_cell_edges": False,
                "collapse_redundant_spaces": False,
                "remove_manual_line_breaks": False,
                "remove_redundant_tabs": False,
                "delete_redundant_empty_paragraphs": False,
            },
        },
        "language_profiles": {},
        "location_profiles": {},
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
