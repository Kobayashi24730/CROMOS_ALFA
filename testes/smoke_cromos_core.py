import os
import sys
import uuid
from pathlib import Path

msys_bin = r"C:\msys64\ucrt64\bin"
if os.path.isdir(msys_bin):
    os.add_dll_directory(msys_bin)

raiz_projeto = Path(__file__).resolve().parent.parent
build_dir = raiz_projeto / "build_py"
sys.path.insert(0, str(build_dir))


def carregar_dotenv_para_os_environ(env_path: Path) -> None:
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


carregar_dotenv_para_os_environ(raiz_projeto / ".env")

import cromos_core as cc

assert cc.verificar_ambiente_db(), "DATABASE_URL nao encontrada no .env"

conn_str = os.environ.get("DATABASE_URL")
if not conn_str:
    raise RuntimeError("DATABASE_URL nao definida apos carregar o .env")

db = cc.Database(conn_str)
assert db.is_connected(), "Falha ao conectar no banco"

cc.criar_tabelas(db)

# 1. Sessoes e ConfigUsuario
sessoes_repo = cc.SessoesConfigRepository(db)
sessao_id = sessoes_repo.criar_sessao("Teste bindings Python")
print("Sessao criada:", sessao_id)

sessoes_repo.tocar_sessao(sessao_id)
sessoes_recentes = sessoes_repo.listar_sessoes(limite=5)
print("Sessoes recentes listadas:", len(sessoes_recentes))

# Se voce tiver um UUID real na tabela `usuarios`, pode testar `obter_config_usuario`
# e `salvar_config_usuario` com ele. Para um UUID inexistente, o INSERT em
# `config_usuario` tende a falhar por causa da FK `usuario_id -> usuarios(id)`.
usuario_teste_uuid = os.environ.get("TEST_USUARIO_UUID")
if usuario_teste_uuid:
    uuid.UUID(usuario_teste_uuid)  # valida formato UUID
    cfg = sessoes_repo.obter_config_usuario(usuario_teste_uuid)
    tema_original = cfg.tema_tui
    cfg.tema_tui = "teste_smoke"
    sessoes_repo.salvar_config_usuario(cfg)
    cfg_recarregada = sessoes_repo.obter_config_usuario(usuario_teste_uuid)
    assert cfg_recarregada.tema_tui == "teste_smoke"
    # Restaura tema original para nao sujar o registro
    cfg_recarregada.tema_tui = tema_original
    sessoes_repo.salvar_config_usuario(cfg_recarregada)
    print("ConfigUsuario testada para usuario:", usuario_teste_uuid)
else:
    print("ConfigUsuario pulada (defina TEST_USUARIO_UUID no ambiente para testar)")

# 2. Mensagens
msgs_repo = cc.MensagensRepository(db)
msgs_repo.salvar(sessao_id, "user", "Ola via pybind11", "texto")
print("Mensagens na sessao:", len(msgs_repo.listar(sessao_id)))

# 3. Memorias
mem_repo = cc.MemoriaRepository(db)
mem_repo.salvar("preferencia", "linguagem_core", "C++20 + pybind11", 4)
print("Memorias ativas:", len(mem_repo.listar_ativas()))

# 4. AcoesEngine (listar + resolver_acao)
acoes_engine = cc.AcoesEngine(db)
acoes_ativas = acoes_engine.listar_ativas()
print("Acoes ativas:", len(acoes_ativas))

if acoes_ativas:
    # Testa usando o gatilho da primeira acao ativa para garantir match acima do limiar
    entrada_teste = acoes_ativas[0].gatilho
    match = acoes_engine.resolver_acao(
        entrada_usuario=entrada_teste,
        role_usuario="admin",
        limiar_minimo=0.5,
    )
    print("Match encontrado:", match is not None)
    if match is not None:
        print(
            f"  -> gatilho='{match.acao.gatilho}' | tipo='{match.acao.tipo_acao}' "
            f"| score={match.score:.2f} | permitida_para_role={match.permitida_para_role}"
        )
else:
    match_vazio = acoes_engine.resolver_acao("abrir navegador", role_usuario="user", limiar_minimo=0.6)
    print("Match sem acoes cadastradas:", match_vazio)

# 5. EventoRepository (registrar retornando id + adicionar_feedback)
ev_repo = cc.EventoRepository(db)
evento_id = ev_repo.registrar("teste bindings", "ok", "nenhuma", True)
print("Evento registrado com id:", evento_id)

ev_repo.adicionar_feedback(evento_id, "feedback ok via smoke test")
print("Feedback adicionado ao evento:", evento_id)

# Se quiser testar adicionar_feedback, informe EV_ID no .env ou ambiente:
ev_id_str = os.environ.get("TEST_EVENTO_ID")
if ev_id_str:
    ev_repo.adicionar_feedback(int(ev_id_str), "feedback ok via smoke test")
    print("Feedback adicionado ao evento:", ev_id_str)
else:
    print("Feedback pulado (defina TEST_EVENTO_ID para testar adicionar_feedback)")

print("Smoke test expandido concluido com sucesso!")
