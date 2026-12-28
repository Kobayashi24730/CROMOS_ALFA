import os
import sys
from pathlib import Path
from typing import Any, Optional

MSYS_UCRT64_BIN = os.getenv(
    "CROMOS_UCRT_BIN",
    r"C:\msys64\ucrt64\bin",
)
_DLL_HANDLES = []

def carregar_modulo_cromos(raiz_projeto: Optional[Path] = None):
    if raiz_projeto is None:
        raiz_projeto = Path(__file__).resolve().parent.parent

    if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
        ucrt_bin = Path(MSYS_UCRT64_BIN)
        if ucrt_bin.is_dir():
            handle = os.add_dll_directory(str(ucrt_bin))
            _DLL_HANDLES.append(handle)

    build_dir = raiz_projeto / "build_py"
    if not build_dir.is_dir():
        raise FileNotFoundError(f"Diretório do módulo C++ não encontrado: {build_dir}")

    build_str = str(build_dir)
    if build_str not in sys.path:
        sys.path.insert(0, build_str)

    import cromos_core as cc

    if hasattr(cc, "verificar_ambiente_db") and not cc.verificar_ambiente_db():
        raise RuntimeError(
            "Ambiente do banco invalido: verifique DATABASE_URL no .env"
        )

    return cc

def _serializar_json(valor: Any) -> str:
    if valor is None:
        return "{}"
    if isinstance(valor, str):
        try:
            json.loads(valor)
            return valor
        except Exception:
            return json.dumps({"valor": valor}, ensure_ascii=False)

    try:
        return json.dumps(valor, ensure_ascii=False, default=str)
    except Exception:
        return json.dumps({"valor": str(valor)}, ensure_ascii=False)

class CromosRuntime:
    def __init__(
        self,
        conn_str: Optional[str] = None,
        raiz_projeto: Optional[Path] = None,
    ):
        self.cc = carregar_modulo_cromos(raiz_projeto)

        # Usa o construtor sem argumentos para o C++ resolver DATABASE_URL via env_loader.hpp,
        # mantendo conn_str apenas como override explícito quando fornecido.
        if conn_str:
            self.db = self.cc.Database(conn_str)
        else:
            self.db = self.cc.Database()

        if not self.db.is_connected():
            raise RuntimeError(
                "Falha ao conectar no PostgreSQL via cromos_core.Database"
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
    
    def _enriquecer_evento_execucao(
        self,
        evento_id: int,
        ferramenta: str,
        argumentos: Any,
        resultado: Any,
    ) -> None:
        if not evento_id:
            return

        database_url = os.getenv("DATABASE_URL", "").strip()
        if not database_url:
            return

        args_json = _serializar_json(argumentos)
        res_json = _serializar_json(resultado)
        ferramenta_limpa = (ferramenta or "").strip()

        sql = """
            UPDATE public.eventos_execucao
            SET
                ferramenta = COALESCE(NULLIF(%s, ''), ferramenta),
                argumentos_json = %s::jsonb,
                resultado_json = %s::jsonb
            WHERE id = %s
        """

        try:
            import psycopg #? psycopg3

            with psycopg.connect(database_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (ferramenta_limpa, args_json, res_json, evento_id))
                conn.commit()
            return
        except ImportError:
            pass
        except Exception:
            return

        try:
            import psycopg2  #? psycopg2

            with psycopg2.connect(database_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (ferramenta_limpa, args_json, res_json, evento_id))
                conn.commit()
        except Exception:
            #? Não derruba o fluxo principal se o complemento de telemetria falhar
            pass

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
        if hasattr(self.eventos, "registrar_completo"):
            evento_id = self.eventos.registrar_completo(
                entrada_usuario,
                resposta_ia,
                acao_disparada,
                sucesso,
                ferramenta or acao_disparada,
                _serializar_json(argumentos),
                _serializar_json(resultado),
            )
            return int(evento_id)
        
        evento_id = int(
            self.eventos.registrar(
                entrada_usuario,
                resposta_ia,
                acao_disparada,
                sucesso,
            )
        )

        self._enriquecer_evento_execucao(
            evento_id=evento_id,
            ferramenta=ferramenta or ("" if acao_disparada == "nenhuma" else acao_disparada),
            argumentos=argumentos,
            resultado=resultado,
        )
        return evento_id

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