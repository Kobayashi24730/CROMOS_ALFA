"""Executa os quatro grupos funcionais oficiais do cromo_term."""
from __future__ import annotations
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

GROUPS = {
    "TESTE_CHAT": ["test_01_chat"],
    "TESTE_LACO": ["test_02_laco"],
    "TESTE_FERRAMENTAS": [
        "test_03_ferramentas",
        "test_05_risco_canal",
        "test_06_projetos",
        "test_07_tool_catalog",
    ],
    "TESTE_MODELO": ["test_04_modelo"],
}


def main() -> int:
    loader = unittest.TestLoader()
    total_failures = total_errors = total_skipped = total_run = 0
    for group, modules in GROUPS.items():
        suite = unittest.TestSuite()
        for module in modules:
            suite.addTests(loader.loadTestsFromName(module))
        print(f"\n===== {group} =====", flush=True)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        total_run += result.testsRun
        total_failures += len(result.failures)
        total_errors += len(result.errors)
        total_skipped += len(result.skipped)
        status = "PASSOU" if result.wasSuccessful() else "FALHOU"
        print(
            f"{group}: {status} | executados={result.testsRun} | "
            f"falhas={len(result.failures)} | erros={len(result.errors)} | "
            f"ignorados={len(result.skipped)}",
            flush=True,
        )
    print("\n===== RESUMO GERAL =====")
    print(
        f"executados={total_run} | falhas={total_failures} | "
        f"erros={total_errors} | ignorados={total_skipped}"
    )
    return 1 if total_failures or total_errors else 0


if __name__ == "__main__":
    sys.exit(main())
