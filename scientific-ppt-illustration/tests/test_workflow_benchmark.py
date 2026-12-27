# SPDX-License-Identifier: MIT
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

def test_workflow_benchmark_entrypoint_exists():
    assert (Path(__file__).resolve().parents[1] / 'scripts' / 'workflow_benchmark.py').is_file()


def test_installed_only_benchmark_explains_checkout_without_writing(tmp_path, monkeypatch, capsys):
    import workflow_benchmark as benchmark
    import pytest

    monkeypatch.setattr(benchmark, "DOCS_BENCHMARK", tmp_path/"absent-driver.py")
    dest = tmp_path/"new.json"
    with pytest.raises(SystemExit) as refused:
        benchmark.main(["--repeats", "1", "--output", str(dest)])
    assert refused.value.code == 2
    assert "full repository checkout" in capsys.readouterr().err
    assert not dest.exists()
