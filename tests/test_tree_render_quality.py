from document_engine.quality.checker import QualityChecker
from document_engine.raw.schema import RawDocument, RawItem
from document_engine.recognition.recognizer import recognize_document
from document_engine.render_tree.builder import build_render_tree
from document_engine.template.loader import load_template_profile
from document_engine.tree.builder import build_document_tree


def test_mainline_tree_render_quality_repairs_heading_jump_and_binds_caption():
    raw = RawDocument(
        source_path="memory",
        source_format="docx",
        items=[
            RawItem("paragraph:0", "paragraph", text="1.1 Jumped heading"),
            RawItem("paragraph:1", "paragraph", text="正文内容"),
            RawItem("paragraph:2", "paragraph", text="表 1 数据表"),
            RawItem("table:0", "table", content=[["a", "b"]]),
        ],
    )

    recognition = recognize_document(raw, recognition_mode="rules")
    tree = build_document_tree(recognition)
    first_heading = next(node for node in tree.nodes.values() if node.node_type == "heading")
    assert first_heading.metadata["level"] == 1
    assert first_heading.metadata["original_level"] == 2

    profile = load_template_profile("examples/templates/default_template_profile.json")
    render_tree = build_render_tree(tree, profile)
    captions = render_tree.caption_library
    assert len(captions) == 1
    assert captions[0]["caption_type"] == "table"

    caption_node = next(node for node in render_tree.nodes.values() if node.node_type == "caption")
    assert "表" in caption_node.render["display_text"]
    assert caption_node.render["style"] == "Caption"

    report = QualityChecker().check(tree, render_tree, profile, recognition, {"operations": []})
    assert report["status"] in {"passed", "review_required"}
    assert report["blocking_issue_count"] == 0
