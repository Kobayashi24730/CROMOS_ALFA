import os
import sys
from pathlib import Path
from typing import Any, Optional

MSYS_UCRT64_BIN = r"C:\msys64\ucrt64\bin"

def _carregar_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return 
    for linha in env_path.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        chave = chave.strip()
        valor = valor.strip().strip('"').strip("'")
        os.environ.setdefault(chave, valor)

def carregar_modulo_cromos(raiz_projeto: Optional[Path] = None):
    if raiz_projeto is None:
        raiz_projeto = Path(__file__).resolve().parent.parent

    if os.path.isdir(MSYS_UCRT64_BIN):
        os.add_dll_directory(MSYS_UCRT64_BIN)

    build_dir = raiz_projeto / "build_py"
    build_str = str(build_dir)
    if build_dir.is_dir() and build_str not in sys.path:
        sys.path.insert(0, build_str)

    _carregar_dotenv(raiz_projeto / ".env")

    import cromos_core as cc

    if hasattr(cc, "verificar_ambiente_db"):
        ok = cc.verificar_ambiente_db()
    elif hasattr(cc, "iniciar_core"):
        ok = cc.iniciar_core()
    else:
        ok = bool(os.environ.get("DATABASE_URL"))
    if not ok:
        raise RuntimeError("Ambiente do banco invalido: verifique DATABASE_URL no .env")

    return cc

class CromosRuntime:

    def __init__(self, conn_str: Optional[str] = None, raiz_projeto: Optional[Path] = None):
        self.cc = carregar_modulo_cromos(raiz_projeto)
        url = conn_str or os.environ.get("DATABASE_URL")
        if not url:
            raise RuntimeError("DATABASE_URL nao encontrada no ambiente")

        self.db = self.cc.Database(url)
        if not self.db.is_connected():
            raise RuntimeError("Falha ao conectar no PostgreSQL via cromos_core.Database")

        self.cc.criar_tabelas(self.db)

        self.sessoes = self.cc.SessoesConfigRepository(self.db)
        self.mensagens = self.cc.MensagensRepository(self.db)
        self.memorias = self.cc.MemoriaRepository(self.db)
        self.acoes = self.cc.AcoesEngine(self.db)
        self.eventos = self.cc.EventoRepository(self.db)

    def iniciar_sessao(self, titulo: str = "Nova sessao") -> str:
        sessao_id = self.sessoes.criar_sessao(titulo)
        self.sessoes.tocar_sessao(sessao_id)
        return sessao_id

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
    ) -> int:
        self.mensagens.salvar(sessao_id, "assistant", resposta_ia, "texto")
        evento_id = self.eventos.registrar(
            entrada_usuario,
            resposta_ia,
            acao_disparada,
            sucesso,
        )
        return evento_id

    def status_db(self) -> dict[str, Any]:
        try:
            dados = self.cc.status(self.db)
            return dict(dados) if isinstance(dados, dict) else {"status": str(dados)}
        except Exception as e:
            return {"conectado": False, "status": "erro", "erro": str(e)}
