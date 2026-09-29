from pathlib import Path

import pytest

from document_engine.application.capabilities import refinement_payload_for
from document_engine.application.contracts import FormattingJobSpec, ReviewDecision
from document_engine.application.service import FormattingService, JobConflict
from document_engine.application.store import JobStore


ROOT = Path(__file__).resolve().parents[2]


def test_job_spec_requires_cloud_consent_and_valid_capabilities() -> None:
    with pytest.raises(ValueError, match="cloud_consent"):
        FormattingJobSpec("sample.docx").validate()
    with pytest.raises(ValueError, match="Unknown capabilities"):
        FormattingJobSpec("sample.docx", recognition_policy="rules-manual", capabilities=["unknown"]).validate()


def test_refinement_payload_disables_unselected_plugins() -> None:
    payload = refinement_payload_for(["table_style"], {"table_style": {"repeat_header": False}})

    assert payload["scope_policy"] == "strict-selected"
    assert payload["table"]["enabled"] is True
    assert payload["table"]["repeat_header"] is False
    assert payload["image"]["enabled"] is False
    assert payload["caption"]["enabled"] is False


def test_caption_numbering_is_an_independent_explicit_capability() -> None:
    payload = refinement_payload_for(["caption_style"], {"caption_style": {"figure_position": "below"}})
    numbering = refinement_payload_for(["caption_numbering"], {})

    assert payload["caption"]["upgrade_manual"] is False
    assert numbering["caption"]["upgrade_manual"] is True


def test_capability_schema_validates_types_and_object_overrides() -> None:
    with pytest.raises(ValueError, match="invalid type"):
        FormattingJobSpec(
            "sample.docx", recognition_policy="rules-manual", capabilities=["table_style"],
            capability_config={"table_style": {"repeat_header": "yes"}},
        ).validate()
    with pytest.raises(ValueError, match="override settings"):
        FormattingJobSpec(
            "sample.docx", recognition_policy="rules-manual", capabilities=["image_layout"],
            capability_config={"image_layout": {"object_overrides": {"src_1": {"unknown": 1}}}},
        ).validate()


def test_store_keeps_append_only_review_decision_history(tmp_path: Path) -> None:
    store = JobStore(tmp_path / "state.sqlite3")
    store.insert_job({"job_id": "job_abc", "owner_session": "owner", "spec": {}, "workspace": str(tmp_path)})
    item = {
        "review_id": "review_1", "status": "pending", "stage": "pre_apply", "plan_revision": 1,
    }
    store.add_reviews("job_abc", [item])
    first = ReviewDecision("review_1", "accept_proposal", "Alice", 1).to_dict()
    second = ReviewDecision("review_1", "override_label", "Alice", 1, {"role": "paragraph.normal"}).to_dict()
    store.append_decision("job_abc", "review_1", first, status="decided")
    store.append_decision("job_abc", "review_1", second, status="decided")

    assert store.decision_history("job_abc") == [first, second]
    assert store.latest_decisions("job_abc")["review_1"] == second


def test_service_never_releases_without_verified_approval(tmp_path: Path) -> None:
    source = ROOT / "examples" / "enterprise" / "input.docx"
    service = FormattingService(tmp_path)
    job = service.create_job(
        FormattingJobSpec(str(source), recognition_policy="rules-manual", capabilities=["heading_style"]),
        owner_session="owner",
    )

    with pytest.raises(JobConflict) as caught:
        service.release(job["job_id"], reviewer="Alice", artifact_hash="sha256:nope", owner_session="owner")

    assert caught.value.code == "RELEASE_NOT_ELIGIBLE"
    assert job["deliverable"] is False
