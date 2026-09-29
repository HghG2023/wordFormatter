from pathlib import Path

from fastapi.testclient import TestClient

from document_engine.webapp import create_app


ROOT = Path(__file__).resolve().parents[2]


def test_local_web_upload_csrf_ownership_and_pdf_contract(tmp_path: Path) -> None:
    app = create_app(tmp_path, inline_worker=True)
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "WordFormatter" in home.text
        csrf = home.headers["x-csrf-token"]
        source = ROOT / "examples" / "enterprise" / "input.docx"
        with source.open("rb") as stream:
            created = client.post(
                "/api/v1/jobs",
                headers={"Accept": "application/json"},
                data={
                    "csrf_token": csrf,
                    "recognition_policy": "rules-manual",
                    "mode": "headings",
                    "capability_config": "{}",
                },
                files={"document": ("../unsafe.docx", stream, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        assert created.status_code == 201, created.text
        job = created.json()
        assert job["spec"]["input_path"].endswith("unsafe.docx")

        rejected = client.post(f"/api/v1/jobs/{job['job_id']}/plan")
        assert rejected.status_code == 403
        planned = client.post(f"/api/v1/jobs/{job['job_id']}/plan", headers={"X-CSRF-Token": csrf})
        assert planned.status_code == 200
        pdf = client.get(f"/api/v1/jobs/{job['job_id']}/artifacts/pdf")
        assert pdf.status_code == 501
        assert pdf.json()["code"] == "PDF_NOT_IMPLEMENTED"
