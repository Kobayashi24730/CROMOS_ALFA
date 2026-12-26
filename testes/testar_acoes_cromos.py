from __future__ import annotations

import argparse
import inspect
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

# Garante DLLs do MSYS2 UCRT64 antes de importar cromos_core
ucrt_bin = Path(r"C:\msys64\ucrt64\bin")
if os.name == "nt" and ucrt_bin.exists() and hasattr(os, "add_dll_directory"):
    os.add_dll_directory(str(ucrt_bin))

from cromos_alfa.acoes import executor as mod_executor  # noqa: E402
from cromos_alfa.nlp import chat as mod_chat  # noqa: E402


@dataclass
class RegistroTeste:
    caso: str
    camada: str  # "executor_direto" | "adaptador_chat"
    entrada: dict[str, Any]
    efeitos_colaterais: list[dict[str, Any]]
    retorno_bruto: Any
    tipo_retorno: str
    retorno_normalizado: dict[str, Any] | None
    excecao: str | None
    duracao_ms: float
    aprovado: bool
    motivo: str


def _serializar(obj: Any) -> Any:
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _serializar(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serializar(v) for v in obj]
    return repr(obj)


def _normalizar_retorno(bruto: Any) -> dict[str, Any] | None:
    if isinstance(bruto, dict):
        return {
            "ok": bool(bruto.get("ok", False)),
            "texto": str(bruto.get("texto", "")),
            "chaves": sorted(bruto.keys()),
        }
    if isinstance(bruto, str):
        baixo = bruto.strip().lower()
        ok = not baixo.startswith(("erro", "cancelado", "falha"))
        return {"ok": ok, "texto": bruto, "chaves": ["<str>"]}
    if bruto is None:
        return {"ok": False, "texto": "<None>", "chaves": []}
    return {"ok": bool(bruto), "texto": repr(bruto), "chaves": ["<outro>"]}


def _imprimir_detalhe(reg: RegistroTeste) -> None:
    status = "PASS" if reg.aprovado else "FAIL"
    print("=" * 80)
    print(f"[{status}] {reg.caso}  ({reg.camada})  {reg.duracao_ms:.2f} ms")
    print(f"  IN   : {json.dumps(_serializar(reg.entrada), ensure_ascii=False)}")
    if reg.efeitos_colaterais:
        print("  SIDE :")
        for fx in reg.efeitos_colaterais:
            print(f"         - {json.dumps(_serializar(fx), ensure_ascii=False)}")
    else:
        print("  SIDE : (nenhum)")
    print(f"  RAW  : ({reg.tipo_retorno}) {json.dumps(_serializar(reg.retorno_bruto), ensure_ascii=False)}")
    print(f"  NORM : {json.dumps(_serializar(reg.retorno_normalizado), ensure_ascii=False)}")
    if reg.excecao:
        print(f"  EXC  : {reg.excecao}")
    print(f"  OBS  : {reg.motivo}")


def _montar_casos_executor() -> list[dict[str, Any]]:
    termo_unicode = "gatos & c\u00e3es #1"
    return [
        # --- abrir_url / busca ---
        {
            "nome": "url_youtube_busca_unicode",
            "espera_ok": True,
            "kwargs": {
                "tipo_acao": "abrir_url",
                "alvo": "https://www.youtube.com/results?search_query={termo}",
                "texto_ia": termo_unicode,
                "entrada_usuario": f"abre o youtube e pesquisa {termo_unicode}",
                "gatilho": "PESQUISAR_YOUTUBE",
                "ja_confirmado": True,
            },
        },
        {
            "nome": "url_youtube_sem_termo_deve_falhar",
            "espera_ok": False,
            "kwargs": {
                "tipo_acao": "abrir_url",
                "alvo": "https://www.youtube.com/results?search_query={termo}",
                "texto_ia": "",
                "entrada_usuario": "abre o youtube",
                "gatilho": "PESQUISAR_YOUTUBE",
                "ja_confirmado": True,
            },
        },
        {
            "nome": "url_alvo_vazio_deve_falhar",
            "espera_ok": False,
            "kwargs": {
                "tipo_acao": "abrir_url",
                "alvo": "",
                "texto_ia": "gatinhos",
                "entrada_usuario": "pesquisa gatinhos",
                "gatilho": "PESQUISAR_GOOGLE",
                "ja_confirmado": True,
            },
        },
        {
            "nome": "url_sem_esquema_completa_https",
            "espera_ok": True,
            "kwargs": {
                "tipo_acao": "abrir_url",
                "alvo": "youtube.com",
                "texto_ia": "",
                "entrada_usuario": "abre o youtube",
                "gatilho": "ABRIR_YOUTUBE",
                "ja_confirmado": True,
            },
        },
        # --- exec_app ---
        {
            "nome": "exec_app_calculadora",
            "espera_ok": True,
            "kwargs": {
                "tipo_acao": "exec_app",
                "alvo": "calc.exe",
                "texto_ia": "",
                "entrada_usuario": "abrir calculadora",
                "gatilho": "ABRIR_CALCULADORA",
                "ja_confirmado": True,
            },
        },
        {
            "nome": "exec_app_alvo_vazio_deve_falhar",
            "espera_ok": False,
            "kwargs": {
                "tipo_acao": "exec_app",
                "alvo": "",
                "texto_ia": "",
                "entrada_usuario": "abrir app",
                "gatilho": "ABRIR_APP",
                "ja_confirmado": True,
            },
        },
        # --- comando_sistema ---
        {
            "nome": "comando_sistema_uri_ms_settings",
            "espera_ok": True,
            "kwargs": {
                "tipo_acao": "comando_sistema",
                "alvo": "ms-settings:display",
                "texto_ia": "",
                "entrada_usuario": "abrir configuracoes de tela",
                "gatilho": "CONFIG_TELA",
                "ja_confirmado": True,
            },
        },
        {
            "nome": "comando_sistema_destrutivo_cancelado",
            "espera_ok": False,
            "confirmar_resp": "n",
            "kwargs": {
                "tipo_acao": "comando_sistema",
                "alvo": "shutdown /s /t 60",
                "texto_ia": "",
                "entrada_usuario": "desligar pc",
                "gatilho": "DESLIGAR_PC",
                "ja_confirmado": False,
            },
        },
        {
            "nome": "comando_sistema_destrutivo_confirmado",
            "espera_ok": True,
            "confirmar_resp": "s",
            "kwargs": {
                "tipo_acao": "comando_sistema",
                "alvo": "shutdown /r /t 10",
                "texto_ia": "",
                "entrada_usuario": "reiniciar pc",
                "gatilho": "REINICIAR_PC",
                "ja_confirmado": False,
            },
        },
        # --- tipo desconhecido ---
        {
            "nome": "tipo_acao_desconhecido",
            "espera_ok": False,
            "kwargs": {
                "tipo_acao": "formato_inexistente",
                "alvo": "algo",
                "texto_ia": "",
                "entrada_usuario": "fazer algo estranho",
                "gatilho": "DESCONHECIDO",
                "ja_confirmado": True,
            },
        },
    ]


def _rodar_casos_executor(real: bool) -> list[RegistroTeste]:
    resultados: list[RegistroTeste] = []
    fn = mod_executor.executar_acao_tipada

    for caso in _montar_casos_executor():
        efeitos: list[dict[str, Any]] = []
        excecao_txt: str | None = None
        bruto: Any = None
        resp_confirm = caso.get("confirmar_resp", "n")

        def _fake_open(url: str, *args: Any, **kwargs: Any) -> bool:
            efeitos.append({"api": "webbrowser.open", "url": url})
            return True

        def _fake_startfile(path: str, *args: Any, **kwargs: Any) -> None:
            efeitos.append({"api": "os.startfile", "path": path})

        class _FakeProc:
            def __init__(self, args: Any, **kwargs: Any) -> None:
                self.args = args
                self.kwargs = kwargs

        def _fake_popen(args: Any, **kwargs: Any) -> _FakeProc:
            efeitos.append({"api": "subprocess.Popen", "args": args, "shell": kwargs.get("shell", False)})
            return _FakeProc(args, **kwargs)

        def _fake_input(prompt: str = "") -> str:
            efeitos.append({"api": "input", "prompt": prompt, "resposta_simulada": resp_confirm})
            return resp_confirm

        t0 = time.perf_counter()
        try:
            if real:
                bruto = fn(**caso["kwargs"])
            else:
                with (
                    patch.object(mod_executor.webbrowser, "open", side_effect=_fake_open),
                    patch.object(mod_executor.os, "startfile", side_effect=_fake_startfile, create=True),
                    patch.object(mod_executor.subprocess, "Popen", side_effect=_fake_popen),
                    patch("builtins.input", side_effect=_fake_input),
                ):
                    bruto = fn(**caso["kwargs"])
        except Exception as exc:
            excecao_txt = f"{type(exc).__name__}: {exc}"
        dt = (time.perf_counter() - t0) * 1000.0

        norm = _normalizar_retorno(bruto)
        ok_atual = False if excecao_txt else bool(norm and norm["ok"])
        espera_ok = bool(caso["espera_ok"])
        aprovado = ok_atual == espera_ok
        motivo = (
            f"ok={ok_atual} (esperado={espera_ok})"
            if aprovado
            else f"divergencia: ok={ok_atual}, esperado={espera_ok}"
        )

        # Checagem extra de encoding em URL de busca
        if caso["nome"] == "url_youtube_busca_unicode" and efeitos:
            url_aberta = str(efeitos[0].get("url", ""))
            if "%25" in url_aberta or "{termo}" in url_aberta:
                aprovado = False
                motivo += f"; URL suspeita: {url_aberta}"

        resultados.append(
            RegistroTeste(
                caso=caso["nome"],
                camada="executor_direto",
                entrada=caso["kwargs"],
                efeitos_colaterais=efeitos,
                retorno_bruto=bruto,
                tipo_retorno=type(bruto).__name__,
                retorno_normalizado=norm,
                excecao=excecao_txt,
                duracao_ms=dt,
                aprovado=aprovado,
                motivo=motivo,
            )
        )

    return resultados


def _rodar_casos_adaptador(real: bool) -> list[RegistroTeste]:
    resultados: list[RegistroTeste] = []
    criar = getattr(mod_chat, "_criar_adaptador_acao_tipada", None)
    if not callable(criar):
        return resultados

    mapa_fake = {
        "ABRIR_YOUTUBE": {"tipo_acao": "abrir_url", "alvo": "https://www.youtube.com"},
        "PESQUISAR_YOUTUBE": {
            "tipo_acao": "abrir_url",
            "alvo": "https://www.youtube.com/results?search_query={termo}",
        },
        "ABRIR_CALCULADORA": {"tipo_acao": "exec_app", "alvo": "calc.exe"},
        "DESLIGAR_PC": {"tipo_acao": "comando_sistema", "alvo": "shutdown /s /t 60"},
    }

    adaptador = criar(mapa_fake)
    casos = [
        ("adaptador_pesquisar_youtube_unicode", "PESQUISAR_YOUTUBE", {"termo": "gatos & c\u00e3es #1"}, "pesquisa gatos & c\u00e3es #1", True),
        ("adaptador_abrir_calculadora", "ABRIR_CALCULADORA", {}, "abrir calculadora", True),
        ("adaptador_desligar_cancelado", "DESLIGAR_PC", {}, "desligar pc", False),
    ]

    for nome, gatilho, args, entrada_usr, espera_ok in casos:
        efeitos: list[dict[str, Any]] = []
        excecao_txt: str | None = None
        bruto: Any = None

        def _spy_exec(tipo_acao: str, alvo: str, texto_ia: str, entrada_usuario: str, gatilho: str = "", ja_confirmado: bool = False) -> Any:
            efeitos.append(
                {
                    "api": "executar_acao_tipada",
                    "tipo_acao": tipo_acao,
                    "alvo": alvo,
                    "texto_ia": texto_ia,
                    "gatilho": gatilho,
                    "ja_confirmado": ja_confirmado,
                }
            )
            if real:
                return mod_executor.executar_acao_tipada(
                    tipo_acao, alvo, texto_ia, entrada_usuario, gatilho=gatilho, ja_confirmado=ja_confirmado
                )
            if tipo_acao == "comando_sistema" and not ja_confirmado:
                return {"ok": False, "texto": "cancelado"}
            return {"ok": True, "texto": f"mock ok: {alvo}"}

        t0 = time.perf_counter()
        try:
            with patch.object(mod_chat, "executar_acao_tipada", side_effect=_spy_exec):
                bruto = adaptador(gatilho, args, entrada_usr)
        except Exception as exc:
            excecao_txt = f"{type(exc).__name__}: {exc}"
        dt = (time.perf_counter() - t0) * 1000.0

        norm = _normalizar_retorno(bruto)
        ok_atual = False if excecao_txt else bool(norm and norm["ok"])
        aprovado = ok_atual == espera_ok
        resultados.append(
            RegistroTeste(
                caso=nome,
                camada="adaptador_chat",
                entrada={"gatilho": gatilho, "args": args, "entrada_usuario": entrada_usr},
                efeitos_colaterais=efeitos,
                retorno_bruto=bruto,
                tipo_retorno=type(bruto).__name__,
                retorno_normalizado=norm,
                excecao=excecao_txt,
                duracao_ms=dt,
                aprovado=aprovado,
                motivo=f"ok={ok_atual} (esperado={espera_ok})",
            )
        )

    return resultados


def main() -> int:
    parser = argparse.ArgumentParser(description="Testa todas as ações do CROMOS_ALFA com log detalhado.")
    parser.add_argument("--real", action="store_true", help="Executa navegador/apps/comandos de verdade (cuidado!).")
    parser.add_argument("--salvar-json", action="store_true", help="Salva o relatório em logs/acoes_teste_<timestamp>.json.")
    args = parser.parse_args()

    print(f"Assinatura executar_acao_tipada: {inspect.signature(mod_executor.executar_acao_tipada)}")
    print(f"Modo: {'REAL' if args.real else 'DRY-RUN (mocks)'}\n")

    todos = _rodar_casos_executor(real=args.real) + _rodar_casos_adaptador(real=args.real)
    for r in todos:
        _imprimir_detalhe(r)

    passou = sum(1 for r in todos if r.aprovado)
    print("=" * 80)
    print(f"Resumo: {passou}/{len(todos)} aprovados.")

    if args.salvar_json:
        out_dir = RAIZ / "logs"
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_file = out_dir / f"acoes_teste_{stamp}.json"
        out_file.write_text(
            json.dumps([_serializar(asdict(r)) for r in todos], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Relatório salvo em: {out_file}")

    return 0 if passou == len(todos) else 1


if __name__ == "__main__":
    raise SystemExit(main())