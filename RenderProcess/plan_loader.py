from typing import Any, Dict

from core.json_utils import read_json
from .render_validator import assert_valid_render_tree


def load_render_plan(render_json_path: str) -> Dict[str, Any]:
    render_doc = read_json(render_json_path)
    assert_valid_render_tree(render_doc)
    return render_doc
