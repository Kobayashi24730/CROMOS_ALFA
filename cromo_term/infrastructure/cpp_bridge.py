import importlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

MSYS_UCRT64_BIN = os.getenv(
    "CROMO_TERM_UCRT_BIN",
    r"C:\msys64\ucrt64\bin",
)
_DLL_HANDLES = []


def _serializar_json(valor: Any) -> str:
    if valor is None:
        return "{}"
    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            return "{}"
        try:
            json.loads(texto)
            return texto
        except Exception:
            return json.dumps({"valor": valor}, ensure_ascii=False)
    try:
        return json.dumps(valor, ensure_ascii=False, default=str)
    except Exception:
        return "{}"



def carregar_modulo_cromo_term(raiz_projeto: Optional[Path] = None):
    if raiz_projeto is None:
        raiz_projeto = Path(__file__).resolve().parents[2]

    raiz_projeto = Path(raiz_projeto).resolve()

    # Registra os diretórios necessários para carregar as DLLs.
    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        diretorios_dll = [
            Path(MSYS_UCRT64_BIN),
            Path(sys.base_prefix),
            Path(sys.executable).parent,
            Path.home() / ".platformio" / "python3",
        ]

        registrados = set()

        for diretorio in diretorios_dll:
            diretorio = diretorio.resolve()

            if diretorio.is_dir() and str(diretorio).lower() not in registrados:
                try:
                    handle = os.add_dll_directory(str(diretorio))
                    _DLL_HANDLES.append(handle)
                    registrados.add(str(diretorio).lower())
                except OSError:
                    pass

    # Prioriza o build Python 3.11 que já foi testado.
    builds = [
        raiz_projeto / "build_py_311",
        raiz_projeto / "build_py",
    ]

    erros = []

    for build_dir in builds:
        if not build_dir.is_dir():
            continue

        build_str = str(build_dir.resolve())

        if build_str not in sys.path:
            sys.path.insert(0, build_str)

        # Primeiro tenta o nome atual; depois, o nome legado.
        for nome_modulo in ("cromo_term_core", "cromos_core"):
            try:
                cc = importlib.import_module(nome_modulo)

                if hasattr(cc, "verificar_ambiente_db"):
                    if not cc.verificar_ambiente_db():
                        raise RuntimeError(
                            "Ambiente do banco inválido: "
                            "verifique DATABASE_URL no .env"
                        )

                return cc

            except ModuleNotFoundError as erro:
                # Só continua se o próprio módulo não foi encontrado.
                if erro.name == nome_modulo:
                    erros.append(f"{nome_modulo}: não encontrado em {build_dir}")
                    continue
                raise

            except ImportError as erro:
                erros.append(
                    f"Falha ao importar {nome_modulo} em {build_dir}: {erro}"
                )

    detalhes = "\n".join(erros)

    raise ImportError(
        "Não foi possível carregar o núcleo C++ do CROMO_TERM.\n"
        f"Builds verificados: {builds}\n"
        f"Detalhes:\n{detalhes}"
    )


class CromoTermRuntime:
    def __init__(
        self,
        conn_str: Optional[str] = None,
        raiz_projeto: Optional[Path] = None,
    ):
        self.cc = carregar_modulo_cromo_term(raiz_projeto)

        #? Usa o construtor sem argumentos para o C++ resolver DATABASE_URL via env_loader.hpp,
        #? mantendo conn_str apenas como override explícito quando fornecido.
        if conn_str:
            self.db = self.cc.Database(conn_str)
        else:
            self.db = self.cc.Database()

        if not self.db.is_connected():
            raise RuntimeError(
                "Falha ao conectar no PostgreSQL via cromo_term_core.Database"
            )

        self.cc.criar_tabelas(self.db)

        self.sessoes = self.cc.SessoesConfigRepository(self.db)
        self.mensagens = self.cc.MensagensRepository(self.db)
        self.memorias = self.cc.MemoriaRepository(self.db)
        self.acoes = self.cc.AcoesEngine(self.db)
        self.eventos = self.cc.EventoRepository(self.db)

    def iniciar_sessao(self, titulo: str = "Nova sessao") -> str:
        return self.sessoes.criar_sessao(titulo)

    def processar_entrada(
        self,
        sessao_id: str,
        entrada_usuario: str,
        role_usuario: str = "user",
        limiar_acao: float = 0.6,
    ) -> dict[str, Any]:
        self.sessoes.tocar_sessao(sessao_id)
        self.mensagens.salvar(sessao_id, "user", entrada_usuario, "texto")

        memorias_ativas = self.memorias.listar_ativas()
        match = self.acoes.resolver_acao(
            entrada_usuario=entrada_usuario,
            role_usuario=role_usuario,
            limiar_minimo=limiar_acao,
        )

        return {
            "sessao_id": sessao_id,
            "memorias": memorias_ativas,
            "match_acao": match,
        }

    def finalizar_resposta(
        self,
        sessao_id: str,
        entrada_usuario: str,
        resposta_ia: str,
        acao_disparada: str = "nenhuma",
        sucesso: bool = True,
        ferramenta: Optional[str] = None,
        argumentos: Any = None,
        resultado: Any = None,
    ) -> int:
        self.mensagens.salvar(sessao_id, "assistant", resposta_ia, "texto")

        ferramenta_efetiva = (
            ferramenta.strip()
            if isinstance(ferramenta, str) and ferramenta.strip()
            else ("" if acao_disparada == "nenhuma" else acao_disparada)
        )

        if hasattr(self.eventos, "registrar_completo"):
            return int(
                self.eventos.registrar_completo(
                    entrada_usuario,
                    resposta_ia,
                    acao_disparada,
                    sucesso,
                    ferramenta_efetiva,
                    _serializar_json(argumentos),
                    _serializar_json(resultado),
                )
            )

        return int(
            self.eventos.registrar(
                entrada_usuario,
                resposta_ia,
                acao_disparada,
                sucesso,
            )
        )

    def status_db(self) -> dict[str, Any]:
        try:
            if hasattr(self.cc, "status_db"):
                raw = self.cc.status_db(self.db)
            else:
                raw = self.cc.status(self.db)

            if isinstance(raw, dict):
                return dict(raw)

            texto = str(raw)
            conectado = texto.startswith("online")
            return {"conectado": conectado, "status": texto}
        except Exception as e:
            return {"conectado": False, "status": "erro", "erro": str(e)}