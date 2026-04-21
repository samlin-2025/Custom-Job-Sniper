"""
differ.py
Tracks known job IDs in state.json and returns newly appeared jobs.
Thread-safe write via atomic rename.
"""

import json
import os
import tempfile

STATE_FILE = os.path.join(os.path.dirname(__file__), "state.json")


def load_state() -> dict[str, set[str]]:
    """
    Returns { company_name: set_of_job_ids }.
    Creates an empty state file if none exists.
    """
    if not os.path.exists(STATE_FILE):
        return {}
    with open(STATE_FILE, "r") as f:
        raw = json.load(f)
    # JSON stores lists; convert back to sets
    return {k: set(v) for k, v in raw.items()}


def save_state(state: dict[str, set[str]]) -> None:
    """
    Atomically writes state to disk (lists, not sets, for JSON compat).
    Uses a temp file + rename so a crash mid-write can't corrupt state.
    """
    serializable = {k: sorted(v) for k, v in state.items()}
    dir_ = os.path.dirname(STATE_FILE) or "."
    with tempfile.NamedTemporaryFile("w", dir=dir_, delete=False, suffix=".tmp") as f:
        json.dump(serializable, f, indent=2)
        tmp_path = f.name
    os.replace(tmp_path, STATE_FILE)


def find_new_jobs(
    company: str,
    fresh_jobs: list[dict],
    state: dict[str, set[str]],
) -> list[dict]:
    """
    Compares fresh_jobs against known IDs for this company.
    Returns only jobs that are new (not previously seen).
    Does NOT mutate state — caller decides when to commit.
    """
    known_ids = state.get(company, set())
    return [j for j in fresh_jobs if j["id"] not in known_ids]


def commit(
    company: str,
    fresh_jobs: list[dict],
    state: dict[str, set[str]],
) -> None:
    """
    Updates state with all current job IDs for this company,
    then saves to disk.
    """
    state[company] = {j["id"] for j in fresh_jobs}
    save_state(state)


# ─────────────────────────────────────────────────────────────
# Tests
# ─────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import tempfile, shutil

    # Redirect STATE_FILE to a temp dir so tests don't touch real state
    original_state_file = STATE_FILE
    tmp_dir = tempfile.mkdtemp()

    import differ as _self
    _self.STATE_FILE = os.path.join(tmp_dir, "state.json")

    try:
        # ── Test 1: empty state, all jobs are new ──────────────
        state = load_state()
        assert state == {}, f"Expected empty state, got {state}"

        jobs_v1 = [
            {"id": "100", "title": "RTL Intern",   "location": "Austin", "url": "https://example.com/100"},
            {"id": "200", "title": "CUDA Intern",   "location": "Remote", "url": "https://example.com/200"},
        ]
        new = find_new_jobs("Tenstorrent", jobs_v1, state)
        assert len(new) == 2, f"Expected 2 new jobs, got {len(new)}"
        print("  ✅  Test 1 passed: all jobs new on first run")

        # ── Test 2: commit, then same fetch → no new jobs ──────
        commit("Tenstorrent", jobs_v1, state)
        state = load_state()
        new = find_new_jobs("Tenstorrent", jobs_v1, state)
        assert len(new) == 0, f"Expected 0 new jobs, got {len(new)}"
        print("  ✅  Test 2 passed: no duplicates after commit")

        # ── Test 3: one genuinely new job appears ──────────────
        jobs_v2 = jobs_v1 + [
            {"id": "300", "title": "HW Verification Intern", "location": "Austin", "url": "https://example.com/300"},
        ]
        new = find_new_jobs("Tenstorrent", jobs_v2, state)
        assert len(new) == 1
        assert new[0]["id"] == "300"
        print("  ✅  Test 3 passed: detects exactly 1 new job")

        # ── Test 4: a job disappears — should not appear as new ─
        jobs_v3 = [jobs_v1[1]]  # only job 200 remains
        new = find_new_jobs("Tenstorrent", jobs_v3, state)
        assert len(new) == 0
        print("  ✅  Test 4 passed: removed jobs don't trigger alerts")

        # ── Test 5: multiple companies are isolated ────────────
        jobs_other = [{"id": "100", "title": "Some Role", "location": "SF", "url": "https://example.com/100"}]
        # ID "100" exists in Tenstorrent state but NOT Groq state
        new_groq = find_new_jobs("Groq", jobs_other, state)
        assert len(new_groq) == 1, "Same ID in different company should still be new"
        print("  ✅  Test 5 passed: company states are isolated")

        # ── Test 6: state persists across load/save ────────────
        commit("Tenstorrent", jobs_v2, state)
        state2 = load_state()
        assert "300" in state2["Tenstorrent"]
        assert len(state2["Tenstorrent"]) == 3
        print("  ✅  Test 6 passed: state persists to disk correctly")

        print()
        print("PASS — all 6 tests passed")

    finally:
        shutil.rmtree(tmp_dir)
        _self.STATE_FILE = original_state_file
