from cromos_alfa.nlp import estado
from cromos_alfa.nlp.historico import carregar_historico_json, salvar_historico_json
from cromos_alfa.nlp.llm import consultar_llm
from cromos_alfa.nlp.memorias import buscar_memorias_ativas, buscar_memorias_json_fallback
from cromos_alfa.nlp.mensagens import montar_mensagens
from cromos_alfa.nlp.runtime import mapa_acoes_db, obter_runtime, obter_sessao_id
from cromos_alfa.nlp.config import console

if not estado.historico_sessao:
    estado.historico_sessao = carregar_historico_json()

#? Alias para compatibilidade com quem importar `historico` de chat.py
historico = estado.historico_sessao


def chat_process(texto_usuario: str) -> str:
    texto_limpo = texto_usuario.strip()
    if not texto_limpo:
        return ""

    estado.ultima_entrada_usuario = texto_limpo
    rt = obter_runtime()
    sessao_id = obter_sessao_id(rt)
    memorias: list[str] = []
    match_acao = None
    acoes_mapa = mapa_acoes_db(rt)
    ja_salvou_user_no_db = False

    if rt is not None and sessao_id:
        try:
            ctx = rt.processar_entrada(sessao_id=sessao_id, entrada_usuario=texto_limpo)
            ja_salvou_user_no_db = True
            memorias = [
                m.conteudo.strip()
                for m in ctx.get("memorias", [])
                if getattr(m, "conteudo", "").strip()
            ][:15]
            if not memorias:
                memorias = buscar_memorias_json_fallback()
            match_acao = ctx.get("match_acao")
        except Exception as e:
            console.print(f"[yellow]⚠️ Falha em processar_entrada, usando fallback: {e}[/yellow]")
            memorias = buscar_memorias_ativas(None)
    else:
        memorias = buscar_memorias_ativas(None)

    estado.ultimo_match_acao = match_acao
    mensagens_envio = montar_mensagens(
        texto_limpo,
        memorias,
        acoes_mapa,
        match_acao,
        rt=rt,
        sessao_id=sessao_id,
        ja_salvou_user_no_db=ja_salvou_user_no_db,
    )

    try:
        resposta_ia = consultar_llm(mensagens_envio)
        estado.historico_sessao.append({"role": "user", "content": texto_limpo})
        estado.historico_sessao.append({"role": "assistant", "content": resposta_ia})

        acao_disparada = (
            match_acao.acao.gatilho
            if match_acao is not None and getattr(match_acao, "permitida_para_role", False)
            else "Nenhuma"
        )

        salvou_no_banco = False
        if rt is not None and sessao_id:
            try:
                estado.ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=resposta_ia,
                    acao_disparada=acao_disparada,
                    sucesso=True,
                )
                salvou_no_banco = True
            except Exception as e:
                console.print(f"[yellow]⚠️ Falha ao finalizar resposta no banco: {e}[/yellow]")

        if not salvou_no_banco:
            salvar_historico_json(estado.historico_sessao)

        return resposta_ia
    except Exception as e:
        msg_erro = f"Erro ao connectar {e}"
        if rt is not None and sessao_id:
            try:
                estado.ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=msg_erro,
                    acao_disparada=match_acao.acao.gatilho if match_acao else "nenhuma",
                    sucesso=False,
                )
            except Exception:
                pass
        return msg_erro