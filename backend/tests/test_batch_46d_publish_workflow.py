"""Focused validation tests for Phase 4.6-D GHCR publishing workflow."""

from pathlib import Path
import re
import yaml


REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLISH_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "docker-publish.yml"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_publish_workflow_triggers_and_permissions():
    data = _load_yaml(PUBLISH_WORKFLOW)
    assert data["permissions"] == {"contents": "read"}

    job = data["jobs"]["build-scan-publish"]
    assert job["permissions"] == {
        "contents": "read",
        "actions": "read",
        "packages": "write",
    }

    cond = job["if"]
    for required in (
        "github.event_name == 'workflow_dispatch'",
        "github.ref == 'refs/heads/main'",
        "github.event.workflow_run.name == 'SYNTHFORGE CI'",
        "github.event.workflow_run.conclusion == 'success'",
        "github.event.workflow_run.event == 'push'",
        "github.event.workflow_run.head_branch == 'main'",
        "github.event.workflow_run.head_repository.full_name == github.repository",
    ):
        assert required in cond, f"Missing condition in job if: {required}"


def test_all_actions_pinned_to_full_sha():
    sha_re = re.compile(r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+@[0-9a-f]{40}$")
    for wf_path in (CI_WORKFLOW, PUBLISH_WORKFLOW):
        data = _load_yaml(wf_path)
        for job_name, job in data["jobs"].items():
            assert not job.get("continue-on-error", False), f"{job_name} sets continue-on-error"
            for step in job.get("steps", []):
                assert not step.get("continue-on-error", False), f"{job_name} step sets continue-on-error"
                uses = step.get("uses")
                if uses:
                    assert sha_re.match(uses), f"Unpinned action in {wf_path.name}/{job_name}: {uses}"


def test_publish_workflow_sequence_and_remote_digest_verification():
    text = PUBLISH_WORKFLOW.read_text(encoding="utf-8")
    data = _load_yaml(PUBLISH_WORKFLOW)
    steps = data["jobs"]["build-scan-publish"]["steps"]
    names = [s.get("name", "") for s in steps]

    # Verify strict ordering: CI check -> checkout -> build -> smoke -> Trivy -> login -> push
    idx_ci = next(i for i, n in enumerate(names) if "Verify SYNTHFORGE CI" in n)
    idx_checkout = next(i for i, n in enumerate(names) if "Checkout" in n)
    idx_build = next(i for i, n in enumerate(names) if "Build production images" in n)
    idx_smoke = next(i for i, n in enumerate(names) if "smoke" in n.lower())
    idx_trivy = next(i for i, n in enumerate(names) if "Trivy" in n)
    idx_login = next(i for i, n in enumerate(names) if "Log in to GitHub Container Registry" in n)
    idx_push = next(i for i, n in enumerate(names) if "Push immutable SHA-tagged images" in n)

    assert idx_ci < idx_checkout < idx_build < idx_smoke < idx_trivy < idx_login < idx_push
    trivy_lines = [
        line for line in steps[idx_trivy]["run"].splitlines()
        if "aquasec/trivy" in line
    ]
    assert trivy_lines and all("--ignore-unfixed" not in line for line in trivy_lines)
    assert "--severity CRITICAL --exit-code 1" in text
    assert "docker buildx imagetools inspect" in text
    assert 'if [ -z "${digest_sha}" ] || [ "${digest_sha}" != "${digest_short}" ] || [ "${digest_sha}" != "${digest_main}" ]' in text
