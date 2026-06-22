import json
import tempfile
import unittest
from pathlib import Path

from QualityProcess import build_quality_report_from_files
from RenderProcess.render_tree_builder import build_render_tree_from_file
from StructuralAnalysis.build_tree import build_document_tree_from_file


PROFILE = "templates/enterprise_default.render.json"


class TreeRenderQualityTest(unittest.TestCase):
    def test_tree_repairs_heading_jump_and_binds_caption_before_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            recognize = base / "recognize.json"
            tree = base / "tree.json"
            render = base / "render.json"
            styled = base / "styled.docx"
            styled.write_bytes(b"placeholder")

            recognize.write_text(
                json.dumps(
                    {
                        "metadata": {"mode": "plain"},
                        "paragraphs": [
                            _para(0, "1.1 Jumped heading", "heading_2", "标题 2,GS2"),
                            _para(1, "正文内容", "paragraph", "GS-正文"),
                            _para(2, "表 1 数据表", "table", "GS-表格标题"),
                            _para(3, "列表项", "paragraph", "GS-正文", list_string="1."),
                        ],
                        "tables": [{"index": 0, "table_id": "TABLE_0", "num_rows": 2, "num_cols": 2}],
                        "images": [],
                        "formulas": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            tree_data = build_document_tree_from_file(str(recognize), str(tree))
            first_heading = tree_data["sections"][0]["body"]["children"][0]
            self.assertEqual(first_heading["level"], 1)
            self.assertEqual(first_heading["attrs"]["original_level"], 2)

            render_data = build_render_tree_from_file(str(tree), PROFILE, str(render))
            captions = render_data["caption_library"]["captions"]
            self.assertEqual(len(captions), 1)
            self.assertEqual(captions[0]["caption_type"], "table")

            table_caption = _find_render_node(render_data, "render-caption-2")
            self.assertIn("表 ", table_caption["attrs"]["display_text"])
            self.assertIn("表题", table_caption["style_name"])

            report = build_quality_report_from_files(
                {
                    "raw_document": recognize,
                    "recognize": recognize,
                    "document_tree": tree,
                    "render_tree": render,
                    "styled_docx": styled,
                }
            )
            self.assertIn(report["status"], {"passed", "review_required"})
            self.assertEqual(report["blocking_issue_count"], 0)


def _para(index, text, rule, style, list_string=""):
    return {
        "index": index,
        "global_para_id": index + 1,
        "text": text,
        "clean_text": text,
        "rule_matched_style": rule,
        "set_style": style,
        "list_string": list_string,
        "confidence": 0.95,
    }


def _find_render_node(render_tree, node_id):
    for section in render_tree["sections"]:
        for node in section["body"]:
            found = _walk(node, node_id)
            if found:
                return found
    raise AssertionError(f"Render node not found: {node_id}")


def _walk(node, node_id):
    if node["id"] == node_id:
        return node
    for child in node.get("children", []):
        found = _walk(child, node_id)
        if found:
            return found
    return None


if __name__ == "__main__":
    unittest.main()
