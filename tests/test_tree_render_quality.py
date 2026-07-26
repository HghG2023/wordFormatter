from document_engine.quality.checker import QualityChecker
from document_engine.layout.engine import LayoutEngine
from document_engine.raw.schema import RawDocument, RawItem
from document_engine.recognition.recognizer import recognize_document
from document_engine.render_tree.builder import build_render_tree
from document_engine.template.loader import load_template_profile
from document_engine.tree.builder import build_document_tree
from document_engine.tree.schema import DocumentNode, DocumentTree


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


def test_figure_before_caption_keeps_the_figure_with_its_following_caption():
    tree = DocumentTree()
    tree.nodes["document"] = DocumentNode(node_id="document", node_type="document", semantic_role="document")
    tree.add_node(
        DocumentNode(
            node_id="figure",
            node_type="figure",
            semantic_role="figure.container",
            source_refs=["figure:0"],
            metadata={"caption_node_id": "caption"},
        ),
        "document",
    )
    tree.add_node(
        DocumentNode(
            node_id="caption",
            node_type="caption",
            semantic_role="caption.figure",
            source_refs=["paragraph:1"],
            text="图 1 轨道坐标系",
            metadata={"caption_type": "figure", "target_node_id": "figure"},
        ),
        "document",
    )
    profile = load_template_profile("examples/templates/default_template_profile.json")

    render_tree = build_render_tree(tree, profile)
    figure = next(node for node in render_tree.nodes.values() if node.node_type == "figure")
    caption = next(node for node in render_tree.nodes.values() if node.node_type == "caption")

    assert "set_keep_with_next" in {operation.operation for operation in figure.operations}
    assert "clear_direct_formatting" in {operation.operation for operation in figure.operations}
    assert "set_keep_with_next" not in {operation.operation for operation in caption.operations}


def test_empty_template_layout_does_not_invent_figure_or_heading_rules():
    engine = LayoutEngine({})

    assert engine.operations_for("heading", "heading", 1, ["paragraph:0"]) == []
    assert engine.operations_for(
        "figure",
        "figure",
        None,
        ["figure:0"],
        keep_with_next_for_caption_pair=True,
    ) == []
