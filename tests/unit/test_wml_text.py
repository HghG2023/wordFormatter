from lxml import etree

from document_engine.refinement.micro_typography.segmentation.run_span_mapper import map_runs
from document_engine.utils.wml_text import COORDINATE_SPACE, visible_text


def test_shared_visible_text_excludes_omml_tokens_from_wml_coordinates() -> None:
    paragraph = etree.fromstring(
        b"""
        <w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
             xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">
          <w:r><w:t>A</w:t><m:oMath><m:r><m:t>XX</m:t></m:r></m:oMath><w:tab/><w:t>B</w:t></w:r>
          <m:oMath><m:r><m:t>YY</m:t></m:r></m:oMath>
          <w:r><w:br/><w:t>C</w:t></w:r>
        </w:p>
        """
    )

    text, runs = map_runs(paragraph)

    assert COORDINATE_SPACE == "wordprocessingml-visible-v1"
    assert visible_text(paragraph) == "A\tB\nC"
    assert text == "A\tB\nC"
    assert [(item.start, item.end) for item in runs] == [(0, 3), (3, 5)]
