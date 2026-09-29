from __future__ import annotations

import hashlib
import json
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any, Mapping

from document_engine.contracts.decision import StructureDecisionRequest, StructureDecisionResponse
from document_engine.contracts.job_manifest import EngineConfig
from document_engine.recognition.providers.deepseek_provider import DeepSeekHybridDecisionProvider
from document_engine.recognition.providers.rule_only import RuleOnlyDecisionProvider
from document_engine.utils.json_io import from_json_file, to_json_file
from document_engine.workflow.compile import compile_workspace
from document_engine.workflow.prepare import prepare_document

from .capabilities import list_capabilities, refinement_payload_for
from .contracts import (
    FeedbackRecord,
    FormattingJobSpec,
    ReleaseApproval,
    ReviewDecision,
    ReviewItem,
    canonical_hash,
    utc_now,
)
from .store import JobStore


class JobConflict(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class FormattingService:
    """Single application boundary used by Web, CLI, and Python callers."""

    def __init__(self, root: str | Path, *, provider_config: Mapping[str, Any] | None = None) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.store = JobStore(self.root / "wordformatter.sqlite3")
        self.provider_config = dict(provider_config or {})

    def capability_list(self) -> list[dict[str, Any]]:
        return list_capabilities()

    def create_job(self, spec: FormattingJobSpec | Mapping[str, Any], *, owner_session: str = "local") -> dict[str, Any]:
        effective = spec if isinstance(spec, FormattingJobSpec) else FormattingJobSpec.from_dict(spec)
        effective.validate()
        source = Path(effective.input_path).resolve()
        _validate_docx_upload(source)
        job_id = f"job_{uuid.uuid4().hex}"
        job_root = self._job_root(job_id)
        source_dir = job_root / "source"
        source_dir.mkdir(parents=True)
        safe_name = _safe_filename(source.name)
        copied = source_dir / safe_name
        shutil.copy2(source, copied)
        template_copy: Path | None = None
        if effective.template_path:
            template_source = Path(effective.template_path).resolve()
            if not template_source.is_file():
                raise ValueError("template_path does not exist")
            _validate_docx_upload(template_source)
            template_dir = job_root / "template_source"
            template_dir.mkdir()
            template_copy = template_dir / _safe_filename(template_source.name)
            shutil.copy2(template_source, template_copy)
        stored_spec = effective.to_dict()
        stored_spec["input_path"] = str(copied)
        stored_spec["template_path"] = str(template_copy) if template_copy else None
        to_json_file(stored_spec, job_root / "job_spec.json")
        self.store.insert_job({
            "job_id": job_id,
            "owner_session": owner_session,
            "spec": stored_spec,
            "workspace": str(job_root),
            "pipeline_status": "review_required",
            "release_status": "not_ready",
            "stage": "created",
        })
        self._event(job_id, "job", "created", "passed")
        return self.get_job(job_id, owner_session=owner_session)

    def get_job(self, job_id: str, *, owner_session: str | None = None) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        reviews = self.store.list_reviews(job_id)
        job["review_counts"] = {
            "total": len(reviews),
            "pending": sum(item.get("status") == "pending" for item in reviews),
            "blocking": sum(bool(item.get("blocking")) and item.get("status") == "pending" for item in reviews),
        }
        job["deliverable"] = job["release_status"] == "released" and self.store.active_approval(job_id) is not None
        job["artifacts"] = self._artifact_status(job)
        return job

    def plan(self, job_id: str, *, owner_session: str | None = None) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        spec = FormattingJobSpec.from_dict(job["spec"])
        revision = int(job["plan_revision"])
        workspace = self._job_root(job_id) / "workspaces" / f"revision-{revision}"
        if workspace.exists():
            raise JobConflict("PLAN_ALREADY_EXISTS", "The current plan revision already exists")
        self.store.update_job(job_id, stage="planning", pipeline_status="review_required", release_status="not_ready", error_json=None)
        self.store.invalidate_approvals(job_id)
        self._event(job_id, "facts", "started", "started")
        engine = self._engine_config(spec)
        prepared = prepare_document(
            spec.input_path,
            spec.template_path,
            workspace,
            config=engine,
            template_type=spec.template_type,
            require_empty_workspace=True,
            template_decision_provider=RuleOnlyDecisionProvider(),
        )
        cancelled = self._finish_cancel_if_requested(job_id, owner_session)
        if cancelled is not None:
            return cancelled
        self._event(job_id, "facts", "completed", "passed")
        request = StructureDecisionRequest.from_dict(from_json_file(prepared["decision_request"]), validate=True)
        response, reviews = self._semantic_plan(job_id, spec, request, revision)
        cancelled = self._finish_cancel_if_requested(job_id, owner_session)
        if cancelled is not None:
            return cancelled
        response_path = workspace / "decision_response.json"
        to_json_file(response.to_dict(), response_path)
        plan_payload = {
            "schema_version": "formatting-plan-v1",
            "job_spec_hash": canonical_hash(spec.to_dict()),
            "request_hash": request.request_hash,
            "decision_response_hash": canonical_hash(response.to_dict()),
            "capabilities": spec.capabilities,
            "revision": revision,
        }
        plan_hash = canonical_hash(plan_payload)
        to_json_file({**plan_payload, "plan_hash": plan_hash}, workspace / "application_plan.json")
        self.store.replace_reviews(job_id, [item.to_dict() for item in reviews])
        status = "review_required" if reviews else "passed"
        self.store.update_job(
            job_id, stage="planned", pipeline_status=status, release_status="not_ready",
            plan_hash=plan_hash, output_docx=None, gate_json={}, error_json=None,
        )
        self._event(job_id, "plan", "completed", status, plan_hash=plan_hash, review_count=len(reviews))
        return self.get_job(job_id, owner_session=owner_session)

    def reviews(self, job_id: str, *, owner_session: str | None = None) -> list[dict[str, Any]]:
        self.store.get_job(job_id, owner_session=owner_session)
        return self.store.list_reviews(job_id)

    def decide_review(
        self,
        job_id: str,
        review_id: str,
        decision: ReviewDecision | Mapping[str, Any],
        *,
        owner_session: str | None = None,
    ) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        effective = decision if isinstance(decision, ReviewDecision) else ReviewDecision(**dict(decision))
        item = self.store.get_review(job_id, review_id)
        if effective.expected_revision != int(job["plan_revision"]):
            raise JobConflict("STALE_PLAN_REVISION", "The review page is stale; reload the current plan")
        if item.get("status") != "pending":
            raise JobConflict("REVIEW_ALREADY_DECIDED", "The review item has already been decided or superseded")
        if effective.action not in item.get("allowed_actions", []):
            raise JobConflict("REVIEW_ACTION_NOT_ALLOWED", "This action is not allowed for the review item")
        if item.get("severity") in {"S0", "S1"} and effective.action != "block_job":
            raise JobConflict("BLOCKING_REVIEW_NOT_ACCEPTABLE", "S0/S1 findings cannot be accepted")
        updated_spec: dict[str, Any] | None = None
        if effective.action == "adjust_parameters":
            capability_id = str(effective.value.get("capability_id", ""))
            capability_values = effective.value.get("config", {})
            if capability_id not in job["spec"].get("capabilities", []) or not isinstance(capability_values, Mapping):
                raise JobConflict("CAPABILITY_CONFIG_INVALID", "adjust_parameters requires a selected capability_id and config object")
            updated_spec = dict(job["spec"])
            updated_config = {key: dict(value) for key, value in updated_spec.get("capability_config", {}).items()}
            updated_config.setdefault(capability_id, {}).update(dict(capability_values))
            updated_spec["capability_config"] = updated_config
            FormattingJobSpec.from_dict(updated_spec)
        if effective.action == "block_job":
            review_status = "blocked"
            pipeline = "blocked"
        else:
            review_status = "decided"
            pipeline = "review_required"
        self.store.append_decision(job_id, review_id, effective.to_dict(), status=review_status)
        self.store.invalidate_approvals(job_id)
        update: dict[str, Any] = {
            "pipeline_status": pipeline, "release_status": "not_ready", "stage": "reviewing",
            "output_docx": None, "gate_json": {}, "plan_hash": None,
        }
        if updated_spec is not None:
            next_revision = int(job["plan_revision"]) + 1
            update.update({"spec_json": updated_spec, "plan_revision": next_revision, "stage": "created"})
            to_json_file(updated_spec, self._job_root(job_id) / "job_spec.json")
        self.store.update_job(job_id, **update)
        self._record_feedback(job, item, effective)
        self._event(job_id, "review", "decision_recorded", pipeline, review_id=review_id, action=effective.action)
        return self.get_job(job_id, owner_session=owner_session)

    def run(self, job_id: str, *, owner_session: str | None = None) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        pending = [item for item in self.store.list_reviews(job_id) if item.get("stage") == "pre_apply" and item.get("status") == "pending"]
        if pending:
            raise JobConflict("REVIEW_PENDING", "Pre-apply review must be completed before execution")
        if job["pipeline_status"] == "blocked":
            raise JobConflict("JOB_BLOCKED", "The job was blocked by a reviewer")
        workspace = self._workspace_for(job)
        response = StructureDecisionResponse.from_dict(from_json_file(workspace / "decision_response.json"), validate=False)
        response = self._apply_review_decisions(job_id, response)
        request = StructureDecisionRequest.from_dict(from_json_file(workspace / "decision_request.json"), validate=True)
        response.request_hash = request.request_hash
        response.validate(request)
        plan_hash = canonical_hash({
            "job_spec_hash": canonical_hash(job["spec"]),
            "decision_response_hash": canonical_hash(response.to_dict()),
            "revision": job["plan_revision"],
        })
        to_json_file(response.to_dict(), workspace / "decision_response.approved.json")
        self.store.update_job(job_id, stage="running", plan_hash=plan_hash, pipeline_status="review_required", release_status="not_ready")
        self._event(job_id, "execute", "started", "started")
        result = compile_workspace(workspace, response=response)
        cancelled = self._finish_cancel_if_requested(job_id, owner_session)
        if cancelled is not None:
            return cancelled
        result_status = str(result.get("status", "failed"))
        output = result.get("output_docx")
        diff_report = self._write_diff_attribution(job, Path(output), workspace) if output and Path(output).is_file() else {
            "status": "failed", "issues": [{"code": "OUTPUT_MISSING"}], "changes": [],
        }
        post_reviews = self._post_review_items(workspace, int(job["plan_revision"]))
        self.store.add_reviews(job_id, [item.to_dict() for item in post_reviews])
        pipeline = "blocked" if result_status == "blocked" else "failed" if result_status == "failed" else "review_required"
        if diff_report.get("status") != "passed":
            pipeline = "blocked"
        elif result_status == "passed" and not post_reviews:
            pipeline = "passed"
        gates = self._gate_snapshot(result, workspace, diff_report)
        self.store.update_job(
            job_id, stage="executed", pipeline_status=pipeline, release_status="not_ready",
            output_docx=output, gate_json=gates, error_json=result.get("error"), plan_hash=plan_hash,
        )
        self._event(job_id, "execute", "completed", pipeline, output_docx=bool(output))
        return self.get_job(job_id, owner_session=owner_session)

    def verify(self, job_id: str, *, owner_session: str | None = None) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        if not job.get("output_docx") or not Path(job["output_docx"]).is_file():
            raise JobConflict("VERIFY_NOT_READY", "No workspace DOCX is available for verification")
        reviews = self.store.list_reviews(job_id)
        pending = [item for item in reviews if item.get("status") == "pending"]
        blocked = [item for item in reviews if item.get("status") == "blocked" or item.get("severity") in {"S0", "S1"}]
        required_gates = dict(job["gates"])
        gate_passed = all(value in {"passed", "valid", "success", "not_required", "skipped"} for value in required_gates.values())
        if blocked or not gate_passed:
            pipeline, release = "blocked", "not_ready"
        elif pending:
            pipeline, release = "review_required", "not_ready"
        else:
            pipeline, release = "passed", "pending_approval"
        self.store.update_job(job_id, stage="verified", pipeline_status=pipeline, release_status=release)
        self._event(job_id, "verify", "completed", pipeline, pending_reviews=len(pending), gates=required_gates)
        return self.get_job(job_id, owner_session=owner_session)

    def release(
        self,
        job_id: str,
        *,
        reviewer: str,
        artifact_hash: str,
        owner_session: str | None = None,
    ) -> dict[str, Any]:
        job = self.store.get_job(job_id, owner_session=owner_session)
        if job["pipeline_status"] != "passed" or job["release_status"] != "pending_approval":
            raise JobConflict("RELEASE_NOT_ELIGIBLE", "All gates and reviews must pass before final approval")
        if not reviewer.strip():
            raise ValueError("reviewer is required")
        output = Path(str(job["output_docx"]))
        actual_hash = _sha256(output)
        if artifact_hash != actual_hash:
            raise JobConflict("ARTIFACT_HASH_MISMATCH", "The approved DOCX hash does not match the current artifact")
        approval = ReleaseApproval(
            job_id=job_id,
            reviewer=reviewer.strip(),
            job_spec_hash=canonical_hash(job["spec"]),
            plan_hash=str(job["plan_hash"]),
            docx_hash=actual_hash,
            gate_snapshot=dict(job["gates"]),
        ).to_dict()
        self.store.add_approval(job_id, approval)
        deliverables = self._job_root(job_id) / "deliverables"
        deliverables.mkdir(exist_ok=True)
        source_name = Path(job["spec"]["input_path"]).stem
        docx_target = deliverables / f"{source_name}.formatted.docx"
        shutil.copy2(output, docx_target)
        audit_target = deliverables / f"{source_name}.audit.zip"
        self._write_audit_zip(job_id, audit_target, approval, docx_target)
        self.store.update_job(job_id, stage="released", release_status="released")
        self._event(job_id, "release", "completed", "released", docx_hash=actual_hash)
        return self.get_job(job_id, owner_session=owner_session)

    def artifact(self, job_id: str, kind: str, *, owner_session: str | None = None) -> Path:
        job = self.store.get_job(job_id, owner_session=owner_session)
        if kind == "pdf":
            raise JobConflict("PDF_NOT_IMPLEMENTED", "PDF artifact is reserved but not implemented")
        if kind == "workspace-docx":
            path = Path(str(job.get("output_docx") or ""))
        elif kind in {"docx", "audit"}:
            suffix = ".formatted.docx" if kind == "docx" else ".audit.zip"
            candidates = list((self._job_root(job_id) / "deliverables").glob(f"*{suffix}"))
            path = candidates[0] if candidates else Path()
            if job["release_status"] != "released":
                raise JobConflict("ARTIFACT_NOT_RELEASED", "Final artifacts require release approval")
        else:
            raise KeyError(kind)
        if not path.is_file() or not _is_within(path, self._job_root(job_id)):
            raise KeyError(kind)
        return path

    def events(self, job_id: str, after: int = 0, *, owner_session: str | None = None) -> list[dict[str, Any]]:
        self.store.get_job(job_id, owner_session=owner_session)
        return self.store.events_after(job_id, after)

    def _finish_cancel_if_requested(self, job_id: str, owner_session: str | None) -> dict[str, Any] | None:
        current = self.store.get_job(job_id, owner_session=owner_session)
        if current["stage"] != "cancel_requested":
            return None
        self.store.update_job(
            job_id, stage="cancelled", pipeline_status="blocked", release_status="not_ready",
            output_docx=None, gate_json={}, error_json={"code": "JOB_CANCELLED"},
        )
        self._event(job_id, "job", "cancelled", "blocked")
        return self.get_job(job_id, owner_session=owner_session)

    def _semantic_plan(
        self, job_id: str, spec: FormattingJobSpec, request: StructureDecisionRequest, revision: int,
    ) -> tuple[StructureDecisionResponse, list[ReviewItem]]:
        self._event(job_id, "semantic", "rules_completed", "passed")
        if spec.recognition_policy == "deepseek-rules":
            self._event(job_id, "semantic", "deepseek_started", "started")
            try:
                response = DeepSeekHybridDecisionProvider.from_config(
                    self.provider_config,
                    event_sink=lambda event: self.store.append_event(job_id, event),
                ).decide(request)
                self._event(job_id, "semantic", "deepseek_completed", "passed", model=response.provider.model)
            except Exception as exc:
                response = RuleOnlyDecisionProvider().decide(request)
                response.warnings.append({"code": "DEEPSEEK_PROVIDER_DEGRADED", "error_type": type(exc).__name__})
                hard = _hard_fact_ids(request)
                for decision in response.decisions:
                    if decision.source_id not in hard:
                        response.warnings.append({
                            "code": "REVIEW_REQUIRED", "reason": "DEEPSEEK_UNAVAILABLE",
                            "source_id": decision.source_id, "rules": decision.to_dict(), "flash": None, "pro": None,
                        })
                self._event(job_id, "semantic", "deepseek_degraded", "review_required", error_type=type(exc).__name__)
        else:
            response = RuleOnlyDecisionProvider().decide(request)
            hard = _hard_fact_ids(request)
            for decision in response.decisions:
                if decision.source_id not in hard:
                    response.warnings.append({
                        "code": "REVIEW_REQUIRED", "reason": "RULES_MANUAL_MODE",
                        "source_id": decision.source_id, "rules": decision.to_dict(), "flash": None, "pro": None,
                    })
        block_index = {str(item["source_id"]): item for item in request.blocks}
        decision_index = {item.source_id: item for item in response.decisions}
        reviews: list[ReviewItem] = []
        for warning in response.warnings:
            if warning.get("code") != "REVIEW_REQUIRED" or not warning.get("source_id"):
                continue
            source_id = str(warning["source_id"])
            decision = decision_index[source_id]
            block = block_index[source_id]
            reviews.append(ReviewItem(
                review_id=f"review_{uuid.uuid4().hex}",
                stage="pre_apply",
                object_type=str(block.get("object_kind", "paragraph")),
                source_ids=[source_id],
                current_value=warning.get("rules"),
                proposed_value=decision.to_dict(),
                candidates=list(decision.alternatives),
                evidence={"reason": warning.get("reason"), "rules": warning.get("rules"), "flash": warning.get("flash"), "pro": warning.get("pro")},
                confidence=decision.confidence,
                severity="S2",
                allowed_actions=["accept_proposal", "choose_alternative", "override_label", "adjust_parameters", "skip_target", "block_job"],
                plan_revision=revision,
            ))
        return response, reviews

    def _apply_review_decisions(self, job_id: str, response: StructureDecisionResponse) -> StructureDecisionResponse:
        reviews = {item["review_id"]: item for item in self.store.list_reviews(job_id)}
        decisions = self.store.latest_decisions(job_id)
        by_source = {item.source_id: item for item in response.decisions}
        for review_id, choice in decisions.items():
            item = reviews.get(review_id, {})
            if item.get("stage") != "pre_apply" or choice.get("action") == "block_job":
                continue
            source_ids = item.get("source_ids", [])
            if not source_ids:
                continue
            target = by_source.get(source_ids[0])
            if target is None:
                continue
            value = dict(choice.get("value", {}))
            if choice.get("action") == "skip_target":
                value = {"role": "passthrough", "level": None}
            if choice.get("action") in {"choose_alternative", "override_label", "skip_target"}:
                target.role = str(value.get("role", target.role))
                target.level = value.get("level", target.level)
            target.confidence = 1.0
            target.reason_codes = ["human_confirmed", *[code for code in target.reason_codes if code != "human_confirmed"]]
        return response

    def _post_review_items(self, workspace: Path, revision: int) -> list[ReviewItem]:
        path = workspace / "review_items.json"
        if not path.is_file():
            return []
        payload = from_json_file(path)
        items = payload.get("items", []) if isinstance(payload, dict) else []
        result = []
        for source in items:
            raw = source.to_dict() if hasattr(source, "to_dict") else dict(source)
            severity = str(raw.get("severity", "S2")).upper()
            result.append(ReviewItem(
                review_id=f"review_{uuid.uuid4().hex}",
                stage="post_verify",
                object_type=str(raw.get("object_type", raw.get("plugin", "document"))),
                source_ids=[str(item) for item in raw.get("source_ids", [])],
                current_value=raw.get("current_value"),
                proposed_value=raw.get("proposed_value", raw),
                evidence={"engine_review": raw},
                confidence=raw.get("confidence"),
                severity=severity if severity in {"S0", "S1", "S2", "S3"} else "S2",
                blocking=severity in {"S0", "S1"} or bool(raw.get("blocking", False)),
                allowed_actions=["accept_proposal", "skip_target", "block_job"],
                plan_revision=revision,
            ))
        return result

    def _record_feedback(self, job: dict[str, Any], item: dict[str, Any], decision: ReviewDecision) -> None:
        evidence = dict(item.get("evidence", {}))
        record = FeedbackRecord(
            job_id=job["job_id"],
            document_hash=_sha256(Path(job["spec"]["input_path"])),
            source_id=str((item.get("source_ids") or [""])[0]),
            object_type=str(item.get("object_type", "unknown")),
            features={"stage": item.get("stage"), "severity": item.get("severity")},
            rule_prediction=dict(evidence.get("rules") or {}),
            flash_prediction=dict(evidence.get("flash") or {}),
            pro_prediction=dict(evidence.get("pro") or {}),
            human_value={"action": decision.action, "value": decision.value, "rationale": decision.rationale},
            reviewer=decision.reviewer,
            provenance={"plan_revision": decision.expected_revision, "schema_version": decision.schema_version},
        ).to_dict()
        self.store.add_feedback(job["job_id"], record)

    def _engine_config(self, spec: FormattingJobSpec) -> EngineConfig:
        caption = spec.capability_config.get("caption_style", {})
        return EngineConfig(
            recognition_mode="rules-only",
            provider_type="rule-only",
            strictness="strict" if spec.strict else "permissive",
            preserve_text=True,
            rewrite_numbering=False,
            direct_formatting_policy="safe",
            caption_binding_threshold=float(caption.get("binding_threshold", 0.72)),
            refinement=refinement_payload_for(spec.capabilities, spec.capability_config),
            scope_policy="strict-selected",
            selected_capabilities=list(spec.capabilities),
            capability_config={key: dict(value) for key, value in spec.capability_config.items()},
        )

    def _gate_snapshot(self, result: dict[str, Any], workspace: Path, diff_report: dict[str, Any]) -> dict[str, Any]:
        return {
            "pipeline": "passed" if result.get("status") in {"passed", "review_required"} else str(result.get("status", "failed")),
            "content_integrity": str(result.get("content_integrity", "failed")),
            "template_validation": str(result.get("template_validation", "failed")),
            "output_exists": "passed" if result.get("output_docx") and Path(result["output_docx"]).is_file() else "failed",
            "capability_write_scope": str(diff_report.get("status", "failed")),
            "pdf": "not_required",
        }

    def _write_diff_attribution(self, job: dict[str, Any], output: Path, workspace: Path) -> dict[str, Any]:
        source = Path(job["spec"]["input_path"])
        selected = list(job["spec"].get("capabilities", []))
        changes: list[dict[str, Any]] = []
        with zipfile.ZipFile(source) as before, zipfile.ZipFile(output) as after:
            before_names, after_names = set(before.namelist()), set(after.namelist())
            for name in sorted(before_names | after_names):
                before_bytes = before.read(name) if name in before_names and not name.endswith("/") else None
                after_bytes = after.read(name) if name in after_names and not name.endswith("/") else None
                if before_bytes == after_bytes:
                    continue
                if name == "word/settings.xml":
                    attribution = ["system.field-update-policy"]
                elif name in {"word/document.xml", "word/styles.xml"}:
                    attribution = selected
                else:
                    attribution = []
                changes.append({
                    "part": name,
                    "before_hash": f"sha256:{hashlib.sha256(before_bytes).hexdigest()}" if before_bytes is not None else None,
                    "after_hash": f"sha256:{hashlib.sha256(after_bytes).hexdigest()}" if after_bytes is not None else None,
                    "capabilities": attribution,
                })
        unattributed = [item["part"] for item in changes if not item["capabilities"]]
        operation_provenance: list[dict[str, Any]] = []
        render_path = workspace / "render.json"
        if render_path.is_file():
            render = from_json_file(render_path)
            for node in render.get("nodes", {}).values():
                for operation in node.get("operations", []):
                    metadata = operation.get("metadata", {})
                    capability_id = metadata.get("capability_id")
                    if capability_id:
                        operation_provenance.append({
                            "operation_id": operation.get("operation_id"),
                            "operation": operation.get("operation"),
                            "capability": capability_id,
                            "source_id": operation.get("source_id"),
                            "origin_intent_id": operation.get("origin_intent_id"),
                        })
        report = {
            "schema_version": "ooxml-diff-attribution-v1",
            "status": "failed" if unattributed else "passed",
            "selected_capabilities": selected,
            "changes": changes,
            "operation_provenance": operation_provenance,
            "issues": ([{"code": "UNATTRIBUTED_OOXML_CHANGE", "parts": unattributed}] if unattributed else []),
        }
        to_json_file(report, workspace / "ooxml_diff_attribution.json")
        return report

    def _write_audit_zip(self, job_id: str, target: Path, approval: dict[str, Any], released_docx: Path) -> None:
        job = self.store.get_job(job_id)
        workspace = self._workspace_for(job)
        report = {
            "schema_version": "wordformatter-audit-bundle-v1",
            "job_id": job_id,
            "job_spec": job["spec"],
            "job_spec_hash": canonical_hash(job["spec"]),
            "plan_hash": job["plan_hash"],
            "capabilities": [item for item in list_capabilities() if item["id"] in job["spec"]["capabilities"]],
            "reviews": self.store.list_reviews(job_id),
            "review_history": self.store.decision_history(job_id),
            "feedback": self.store.list_feedback(job_id),
            "release_approval": approval,
            "gates": job["gates"],
            "hashes": {"input": _sha256(Path(job["spec"]["input_path"])), "output": _sha256(released_docx)},
            "artifacts": {"docx": "released", "audit": "released", "pdf": "not_implemented"},
            "created_at": utc_now(),
        }
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("audit.json", json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
            for name in (
                "application_plan.json", "decision_response.approved.json", "document_refinement_plan.json",
                "refinement_validation_report.json", "render_execution_report.json", "quality_report.json",
                "pre_finalize_integrity_report.json", "post_finalize_integrity_report.json", "run_result.json",
                "ooxml_diff_attribution.json",
            ):
                source = workspace / name
                if source.is_file():
                    archive.write(source, f"reports/{name}")

    def _artifact_status(self, job: dict[str, Any]) -> dict[str, Any]:
        result: dict[str, Any] = {"workspace_docx": None, "docx": None, "audit": None, "pdf": {"status": "not_implemented"}}
        output = str(job.get("output_docx") or "")
        if output and Path(output).is_file():
            result["workspace_docx"] = {"path": output, "sha256": _sha256(Path(output))}
        deliverables = self._job_root(job["job_id"]) / "deliverables"
        if deliverables.is_dir():
            for path in deliverables.iterdir():
                if path.name.endswith(".formatted.docx"):
                    result["docx"] = {"path": str(path), "sha256": _sha256(path)}
                elif path.name.endswith(".audit.zip"):
                    result["audit"] = {"path": str(path), "sha256": _sha256(path)}
        return result

    def _workspace_for(self, job: dict[str, Any]) -> Path:
        return self._job_root(job["job_id"]) / "workspaces" / f"revision-{int(job['plan_revision'])}"

    def _job_root(self, job_id: str) -> Path:
        if not job_id.startswith("job_") or not job_id[4:].isalnum():
            raise ValueError("Invalid job id")
        result = (self.root / "jobs" / job_id).resolve()
        if not _is_within(result, self.root):
            raise ValueError("Invalid job path")
        return result

    def _event(self, job_id: str, stage: str, event: str, status: str, **details: Any) -> None:
        self.store.append_event(job_id, {"stage": stage, "event": event, "status": status, **details})

def _hard_fact_ids(request: StructureDecisionRequest) -> set[str]:
    return {str(item.get("source_id")) for item in request.rule_evidence if item.get("hard_constraint") and item.get("source_id")}


def _validate_docx_upload(path: Path, *, max_bytes: int = 100 * 1024 * 1024) -> None:
    if path.suffix.lower() != ".docx" or not path.is_file():
        raise ValueError("Only an existing DOCX file can be uploaded")
    if path.stat().st_size > max_bytes:
        raise ValueError("DOCX exceeds the 100 MiB upload limit")
    try:
        with zipfile.ZipFile(path) as package:
            infos = package.infolist()
            if len(infos) > 20000:
                raise ValueError("DOCX contains too many ZIP entries")
            total = 0
            for info in infos:
                pure = Path(info.filename.replace("\\", "/"))
                if pure.is_absolute() or ".." in pure.parts or info.flag_bits & 0x1:
                    raise ValueError("DOCX contains an unsafe ZIP entry")
                total += info.file_size
                if total > 1024 * 1024 * 1024:
                    raise ValueError("DOCX expands beyond the 1 GiB safety limit")
    except zipfile.BadZipFile as exc:
        raise ValueError("DOCX is not a valid ZIP package") from exc


def _safe_filename(value: str) -> str:
    cleaned = "".join(character for character in Path(value).name if character.isalnum() or character in "._- ()[]")
    return cleaned or "document.docx"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False
