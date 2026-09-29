from pathlib import Path

from document_engine.application.contracts import FormattingJobSpec, ReviewDecision
from document_engine.application.service import FormattingService


ROOT = Path(__file__).resolve().parents[2]


def test_rules_manual_heading_job_requires_reviews_and_produces_workspace_docx(tmp_path: Path) -> None:
    service = FormattingService(tmp_path)
    created = service.create_job(
        FormattingJobSpec(
            str(ROOT / "examples" / "enterprise" / "input.docx"),
            recognition_policy="rules-manual",
            capabilities=["heading_style"],
        ),
        owner_session="owner",
    )
    planned = service.plan(created["job_id"], owner_session="owner")

    assert planned["pipeline_status"] in {"passed", "review_required"}
    for item in service.reviews(created["job_id"], owner_session="owner"):
        service.decide_review(
            created["job_id"],
            item["review_id"],
            ReviewDecision(item["review_id"], "accept_proposal", "Tester", item["plan_revision"]),
            owner_session="owner",
        )

    executed = service.run(created["job_id"], owner_session="owner")

    assert executed["artifacts"]["workspace_docx"] is not None
    assert executed["release_status"] == "not_ready"
    assert executed["deliverable"] is False

    for item in service.reviews(created["job_id"], owner_session="owner"):
        if item["status"] == "pending":
            service.decide_review(
                created["job_id"], item["review_id"],
                ReviewDecision(item["review_id"], "accept_proposal", "Tester", item["plan_revision"]),
                owner_session="owner",
            )
    verified = service.verify(created["job_id"], owner_session="owner")
    assert verified["release_status"] == "pending_approval"

    released = service.release(
        created["job_id"], reviewer="Final Reviewer",
        artifact_hash=verified["artifacts"]["workspace_docx"]["sha256"], owner_session="owner",
    )
    assert released["deliverable"] is True
    assert Path(released["artifacts"]["docx"]["path"]).name.endswith(".formatted.docx")
    assert Path(released["artifacts"]["audit"]["path"]).name.endswith(".audit.zip")


def test_enterprise_capability_scope_accepts_only_declared_operations(tmp_path: Path) -> None:
    service = FormattingService(tmp_path)
    job = service.create_job(
        FormattingJobSpec(
            str(ROOT / "examples" / "enterprise" / "input.docx"),
            recognition_policy="rules-manual",
            capabilities=["heading_style", "paragraph_style", "table_style", "image_layout", "caption_style"],
            capability_config={
                "table_style": {"repeat_header": True, "width_policy": "preserve"},
                "image_layout": {"alignment": "preserve", "resize_enabled": False},
                "caption_style": {"figure_position": "below", "table_position": "above"},
            },
        ), owner_session="owner",
    )
    service.plan(job["job_id"], owner_session="owner")
    for item in service.reviews(job["job_id"], owner_session="owner"):
        service.decide_review(
            job["job_id"], item["review_id"],
            ReviewDecision(item["review_id"], "accept_proposal", "Tester", item["plan_revision"]),
            owner_session="owner",
        )

    result = service.run(job["job_id"], owner_session="owner")

    assert result["pipeline_status"] != "blocked", result.get("error")
    assert result["artifacts"]["workspace_docx"] is not None
