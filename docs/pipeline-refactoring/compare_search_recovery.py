"""Replay R1 with one test harness, changing only search.py between runs."""
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
BASE = "53eea87064bd5634dee2fe2ac8e1a904f9eda5e5"
SEARCH = "ar2s/astra63/grasp_alignment/search.py"
SAMPLE = "samples/droid_one_rpl/cp2_m9_grasp_alignment"


def probe(version):
    # Each isolated interpreter imports the copy under the temporary directory.
    root = Path.cwd()
    sys.path[:0] = [str(root), str(root / "tests")]
    import test_astra_search_recovery as recovery

    if Path(recovery.search.__file__).resolve() != root / SEARCH:
        raise RuntimeError("Unexpected search.py outside the isolated checkout")
    for scenario, interrupt in (("A", None), ("B", "before"), ("C", "legacy")):
        case = recovery.SearchRecovery()
        try:
            case.setUp()
            state, indices, boundary = case.replay(interrupt)
            stop = state.get("stop_reason")
            print(f"{version} {scenario}  calls={state['calls']}  stale={state['stale']}  "
                  f"propose={indices}  stop={stop}")
            missed = version == BASE[:7] and interrupt is not None
            case.assertEqual((state["stale"], indices, stop), (2, [3, 4], None) if missed
                             else (3, [3], "no_improvement_patience"))
            case.assertIsInstance(boundary, recovery.NextProposal if missed else recovery.SelectionReached)
        finally:
            case.doCleanups()


def compare():
    files = [
        "ar2s/__init__.py", "ar2s/astra63", "ar2s/droid_sim/__init__.py",
        "ar2s/droid_sim/scene/__init__.py", "ar2s/droid_sim/scene/robot_profile.py",
        f"{SAMPLE}/calls/003/memory.json", f"{SAMPLE}/calls/003/proposal.json",
        f"{SAMPLE}/candidates/c004/evaluation.json", f"{SAMPLE}/candidates/c004/override.json",
    ]
    archive = subprocess.check_output(["git", "archive", "--format=zip", BASE, "--", *files], cwd=ROOT)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        with ZipFile(BytesIO(archive)) as package:
            package.extractall(work)
        (work / "tests").mkdir()
        shutil.copy(ROOT / "tests/test_astra_search_recovery.py", work / "tests")
        shutil.copy(ROOT / "tests/astra_history_fixture.py", work / "tests")
        # Keep the shared evaluation checks identical for both search implementations.
        evaluator = Path(SEARCH).with_name("evaluator.py")
        shutil.copy(ROOT / evaluator, work / evaluator)
        for version in (BASE[:7], "current"):
            if version == "current":
                shutil.copy(ROOT / SEARCH, work / SEARCH)
            subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), version],
                           cwd=work, check=True)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        compare()
    else:
        probe(sys.argv[1])
