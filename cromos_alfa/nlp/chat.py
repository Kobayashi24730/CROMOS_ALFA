from __future__ import annotations

import traceback
import importlib
import json
import os
import re
from typing import Any, Optional
from urllib.parse import quote_plus
from cromos_alfa.agente.ferramentas import RegistroFerramentas
from cromos_alfa.agente.laco import rodar_laco_agente
from cromos_alfa.agente.memorias_agente import extrair_e_salvar_fatos
from cromos_alfa.agente.notas import titulos_notas, contexto_notas_relevantes
from cromos_alfa.agente.interpretador_entrada import interpretar_entrada
from cromos_alfa.agente.protocolo_resposta import criar_evento_final, normalizar_evento_resposta
from cromos_alfa.agente.registro_padrao import montar_registro
from cromos_alfa.nlp import estado
from cromos_alfa.nlp.config import console
from cromos_alfa.nlp.historico import carregar_historico_json, salvar_historico_json
from cromos_alfa.nlp.llm import consultar_llm, criar_gerador_texto
from cromos_alfa.nlp.memorias import buscar_memorias_ativas, buscar_memorias_json_fallback
from cromos_alfa.nlp.mensagens import montar_mensagens
from cromos_alfa.nlp.runtime import mapa_acoes_db, obter_runtime, obter_sessao_id


def _carregar_executor_tipado() -> Optional[Any]:
    for modulo_nome in (
        "cromos_alfa.nlp.executor",
        "cromos_alfa.acoes.executor",
        "cromos_alfa.acoes",
        "modules.executor",
    ):
        try:
            mod = importlib.import_module(modulo_nome)
            fn = getattr(mod, "executar_acao_tipada", None)
            if callable(fn):
                return fn
        except ImportError:
            continue
    return None


executar_acao_tipada = _carregar_executor_tipado()

try:
    from cromos_alfa.acoes.executor import confirmar_execucao_acao
except ImportError:
    confirmar_execucao_acao = None

try:
    from cromos_alfa.nlp.config import MODO_AGENTE as _MODO_AGENTE_CFG  #? type: ignore[attr-defined]
except ImportError:
    _MODO_AGENTE_CFG = None


def _resolver_modo_agente() -> bool:
    if isinstance(_MODO_AGENTE_CFG, bool):
        return _MODO_AGENTE_CFG
    env_val = os.getenv("MODO_AGENTE", "1").strip().lower()
    return env_val not in ("0", "false", "nao", "não", "off")


MODO_AGENTE: bool = _resolver_modo_agente()

if not estado.historico_sessao:
    estado.historico_sessao = carregar_historico_json()

#? Alias para compatibilidade com quem importar `historico` de chat.py
historico = estado.historico_sessao

_VERBOS_IMPERATIVOS = (
    "abre", "abrir", "fecha", "fechar", "pesquisa", "pesquisar", "busca", "buscar",
    "toca", "tocar", "pausa", "pausar", "executa", "executar", "roda", "rodar",
    "cria", "criar", "salva", "salvar", "edita", "editar", "altera", "alterar",
    "anota", "anotar", "escreve", "escrever", "lê", "ler", "apaga", "apagar",
    "remove", "remover", "lista", "listar", "manda", "mandar", "envia", "enviar",
    "ativa", "ativar", "desativa", "desativar", "mostra", "mostrar",
)
_ALVOS_COMANDO = (
    "nota", "notas", "youtube", "spotify", "chrome", "navegador", "arquivo",
    "pasta", "janela", "volume", "música", "musica", "alarme", "lembrete",
)

def parece_comando_imperativo(texto: str) -> bool:
    #? Heurística barata para evitar rodar o planejador em perguntas comuns.
    limpo = (texto or "").strip().lower()
    if not limpo:
        return False

    #? Perguntas diretas raramente são comandos de execução local
    if limpo.endswith("?") and not any(v in limpo.split()[:3] for v in _VERBOS_IMPERATIVOS):
        return False

    tokens = re.findall(r"[a-zà-ú0-9_-]+", limpo)
    if not tokens:
        return False

    if tokens[0] in _VERBOS_IMPERATIVOS:
        return True

    #? Cadeias curtas tipo "youtube gatinhos" ou "nota compras"
    if len(tokens) <= 4 and any(t in _ALVOS_COMANDO for t in tokens):
        return True

    #? Cláusulas encadeadas com verbo de ação ("e pesquisa", "depois salva")
    return any(
        re.search(rf"\b(?:e|depois|em seguida|,)\s+{re.escape(verbo)}\b", limpo)
        for verbo in _VERBOS_IMPERATIVOS
    )

def _deve_usar_agente(texto: str) -> bool:
    """Compatibilidade: decide pela saída do Intent Engine, sem classificador paralelo."""
    try:
        plano = interpretar_entrada(texto, contexto_recente=list(estado.historico_sessao[-8:]))
        return bool(plano.deve_usar_agente or parece_comando_imperativo(texto))
    except Exception:
        return parece_comando_imperativo(texto)


def _ler_meta_acao(meta: Any, chave: str, padrao: str = "") -> str:
    if meta is None:
        return padrao
    if isinstance(meta, dict):
        valor = meta.get(chave, padrao)
    else:
        valor = getattr(meta, chave, padrao)
    return "" if valor is None else str(valor)

def _adaptar_retorno_executor(bruto: Any, gatilho: str) -> dict[str, Any]:
    if bruto is None:
        return {"ok": False, "texto": f"Falha sem detalhe ao executar '{gatilho}'."}

    if isinstance(bruto, dict):
        ok = bool(bruto.get("ok", bruto.get("Ok", False)))
        texto = str(bruto.get("texto") or bruto.get("mensagem") or "").strip()
        if not texto:
            texto = "OK" if ok else f"Falha sem detalhe ao executar '{gatilho}'."
        return {"ok": ok, "texto": texto}

    texto = str(bruto).strip()
    lower = texto.lower()

    if lower.startswith("cancelado"):
        return {"ok": False, "texto": texto}
    if lower.startswith("erro:") or lower.startswith("erro ") or lower.startswith("falha"):
        return {"ok": False, "texto": texto}
    if lower.startswith("ok:") or lower == "ok":
        limpo = texto[3:].strip() if lower.startswith("ok:") else "OK"
        return {"ok": True, "texto": limpo or "OK"}
    if not texto:
        return {"ok": False, "texto": f"Falha sem detalhe ao executar '{gatilho}'."}
    return {"ok": True, "texto": texto}

def _extrair_termo_pesquisa(entrada_usuario: str, args: dict[str, Any]) -> str:
    def limpar_termo(valor: str) -> str:
        termo = valor.strip().strip('"').strip("'")

        #? Remove a indicação da plataforma no final da frase.
        termo = re.sub(
            r"\s+(?:no|na)\s+youtube\s*$",
            "",
            termo,
            flags=re.IGNORECASE,
        )

        return termo.strip()

    for chave in ("termo", "query", "busca", "texto_ia", "alvo"):
        val = str(args.get(chave) or "").strip()

        if val and val.lower() not in ("{termo}", "termo", "none", "null"):
            return limpar_termo(val)

    m = re.search(
        r"\b(?:pesquisa(?:r)?|busca(?:r)?|procura(?:r)?)\s+(?:por\s+)?(.+)$",
        (entrada_usuario or "").strip(),
        flags=re.IGNORECASE,
    )

    if m:
        return limpar_termo(m.group(1))

    return ""

def _criar_adaptador_acao_tipada(
    acoes_mapa: dict[str, Any],
    confirmados: Optional[set[str]] = None,
):
    def _adaptador(gatilho: str, args: dict[str, Any], entrada_usuario: str) -> dict[str, Any]:
        if executar_acao_tipada is None:
            return {
                "ok": False,
                "texto": f"Executor tipado indisponível para o gatilho '{gatilho}'.",
            }

        chave = (gatilho or "").strip().upper()
        meta = (acoes_mapa or {}).get(chave)
        if meta is None:
            for k, v in (acoes_mapa or {}).items():
                if str(k).strip().upper() == chave:
                    meta = v
                    break

        #? A ação precisa existir no mapa carregado do banco.
        if meta is None:
            return {"ok": False, "texto": f"Ação '{chave}' não está cadastrada ou não está ativa."}
        
        #? Tipo e alvo são sempre definidos pelo banco, nunca pelo LLM.
        tipo_acao = _ler_meta_acao(meta, "tipo_acao").strip().lower()
        alvo = _ler_meta_acao(meta, "alvo").strip()

        if not tipo_acao:
            return { "ok": False, "texto": f"A ação '{chave}' não possui tipo_acao configurado no banco."}

        if not alvo:
            return { "ok": False, "texto": f"A ação '{chave}' não possui alvo configurado no banco."}

        eh_pesquisa = (
            any(p in chave for p in ("PESQUIS", "BUSC", "PROCUR"))
            or "{termo}" in alvo.lower()
        )

        termo = (
            _extrair_termo_pesquisa(entrada_usuario, args)
            if eh_pesquisa
            else ""
        )

        if "{termo}" in alvo.lower():
            if not termo:
                return {"ok": False, "texto": f"Termo de busca ausente para '{chave}'."}
            alvo = re.sub(r"\{termo\}", quote_plus(termo), alvo, flags=re.IGNORECASE)

        texto_ia = (termo or str(args.get("texto_ia") or args.get("termo") or entrada_usuario).strip())

        try:
            _DESTRUTIVO_RE = re.compile(
                r"\b("
                r"shutdown|restart|del|erase|rmdir|rd|format|"
                r"taskkill|remove-item|ri|clear-content|diskpart|bcdedit|cipher"
                r")\b",
                flags=re.IGNORECASE,
            )

            eh_destrutivo = tipo_acao == "comando_sistema" and bool(_DESTRUTIVO_RE.search(alvo))
            #? Só o registro (via `confirmar`) marca um gatilho como confirmado; o modelo não controla isso.
            confirmado_registro = chave in (confirmados or set())
            #? Comando destrutivo mantém a confirmação do executor como segunda barreira.
            ja_confirmado = confirmado_registro and not eh_destrutivo

            bruto = executar_acao_tipada(
                tipo_acao,
                alvo,
                texto_ia,
                entrada_usuario,
                gatilho=chave,
                ja_confirmado=ja_confirmado,
            )
        except Exception as exc:
            return {"ok": False, "texto": f"Erro ao executar '{chave}': {exc}"}

        return _adaptar_retorno_executor(bruto, chave)

    return _adaptador

def _registrar_evento_rt(
    rt: Any,
    sessao_id: Optional[str],
    evento: dict[str, Any],
) -> None:
    if rt is None:
        return 
    entrada = str(evento.get("entrada_usuario") or "")
    resposta = str(evento.get("resposta_ia") or "")
    acao_raw = evento.get("acao_disparada")
    acao = "" if acao_raw is None else str(acao_raw)
    sucesso = bool(evento.get("sucesso", False))
    ferramenta = evento.get("ferramenta")

    args_obj = evento.get("argumentos_json")
    res_obj = evento.get("resultado_json")
    args_json = json.dumps(args_obj, ensure_ascii=False, default=str) if args_obj is not None else None
    res_json = json.dumps(res_obj, ensure_ascii=False, default=str) if res_obj is not None else None

    try:
        evento_id = rt.finalizar_resposta(
            sessao_id=sessao_id,
            entrada_usuario=entrada,
            resposta_ia=resposta,
            acao_disparada=acao,
            sucesso=sucesso,
            ferramenta=ferramenta,
            argumentos_json=args_json,
            resultado_json=res_json,
        )
    except TypeError:
        #? Compatibilidade temporária antes de recompilar o cromos_core
        if ferramenta != "resposta_final":
            return
        evento_id = rt.finalizar_resposta(
            sessao_id=sessao_id,
            entrada_usuario=entrada,
            resposta_ia=resposta,
            acao_disparada=acao,
            sucesso=sucesso,
        )

    if evento.get("ferramenta") == "resposta_final":
        estado.ultimo_evento_id = evento_id

def _montar_registro_atual(
    acoes_mapa: dict[str, Any],
    confirmados: Optional[set[str]] = None,
    salvar_memoria_banco: Optional[Any] = None,
) -> RegistroFerramentas:
    return montar_registro(
        acoes_mapa,
        executar_acao_tipada=_criar_adaptador_acao_tipada(acoes_mapa, confirmados),
        incluir_editar_nota=True,
        salvar_memoria_banco=salvar_memoria_banco,
    )

def _processar_com_agente(
    texto_limpo: str,
    rt: Any,
    sessao_id: Optional[str],
    acoes_mapa: dict[str, dict[str, Any]],
    *,
    gerar_texto: Optional[Any] = None,
    plano_interpretado: Any = None,
    on_progresso: Optional[Any] = None,
) -> str:
    confirmados: set[str] = set()

    def _salvar_memoria_banco(tipo: str, chave: str, fato: str, importancia: int) -> None:
        if rt is None:
            raise RuntimeError("runtime indisponivel")
        rt.memorias.salvar(tipo, chave, fato, importancia)

    registro = _montar_registro_atual(acoes_mapa, confirmados, _salvar_memoria_banco)
    gerar_texto = gerar_texto or criar_gerador_texto(temperature=0.1)
    notas_disponiveis = titulos_notas()

    def _confirmar(nome: str, args: dict[str, Any], _exige: bool) -> bool:
        #? Chamado pelo registro antes de executar uma ação que exige confirmação.
        if confirmar_execucao_acao is None:
            return False  #? sem confirmador disponível, nega (falha segura)

        gatilho = str(args.get("gatilho") or "").strip().upper() or nome
        alvo = _ler_meta_acao((acoes_mapa or {}).get(gatilho), "alvo")

        #? O spinner "Pensando..." do main.py embaralha o input(): pausa durante a pergunta.
        spinner = getattr(estado, "spinner_pensando", None)
        try:
            if spinner is not None:
                spinner.stop()
            aceitou = bool(confirmar_execucao_acao(gatilho, alvo, "ação exige confirmação"))
        finally:
            if spinner is not None:
                spinner.start()

        if aceitou:
            confirmados.add(gatilho)
        return aceitou

    def _registrar_evento(evento: dict[str, Any]) -> None:
        if rt is None or not sessao_id:
            return
        
        try:
            _registrar_evento_rt(rt, sessao_id, evento)
        except Exception as exc:
            console.print(f"[yellow]⚠️ Falha ao registrar evento do agente: {exc}[/yellow]")

    resultado = rodar_laco_agente(
        entrada_usuario=texto_limpo,
        registro=registro,
        gerar_texto=gerar_texto,
        registrar_evento=_registrar_evento,
        on_progresso=on_progresso,
        sessao_id=sessao_id,
        titulos_notas=notas_disponiveis,
        confirmar=_confirmar,
        contexto_recente=list(estado.historico_sessao[-8:]),
        plano_interpretado=plano_interpretado,
    )

    resposta_ia = _sanitizar_resposta_agente(resultado.resposta, resultado.passos_executados)
    estado.historico_sessao.append({"role": "user", "content": texto_limpo})
    estado.historico_sessao.append({"role": "assistant", "content": resposta_ia})

    if not (rt is not None and sessao_id):
        salvar_historico_json(estado.historico_sessao)

    # Declarações já persistidas em Markdown não são duplicadas na memória SQL/JSON.
    if getattr(resultado, "tipo_entrada", None) not in {
        "fato_estado", "lembrete_tarefa", "preferencia_gosto",
        "correcao_estado", "consulta_memoria",
    }:
        try:
            fatos_conhecidos = buscar_memorias_ativas(rt)[:15]
            extrair_e_salvar_fatos(
                texto_limpo,
                resposta_ia,
                fatos_conhecidos,
                gerar_texto,
                salvar_no_banco=_salvar_memoria_banco if rt is not None else None,
            )
        except Exception:
            pass

    return resposta_ia

def _sanitizar_resposta_agente(texto: str, passos: list[dict[str, Any]] | None = None) -> str:
    limpo = re.sub(
        r"\[(?:A[ÇC][ÃA]O|ACAO)[^\]]*\]",
        "",
        texto or "",
        flags=re.IGNORECASE,
    ).strip()
    limpo = re.sub(r"\n{3,}", "\n\n", limpo).strip()

    if limpo:
        return limpo

    if passos:
        partes = []
        for p in passos:
            res = p.get("resultado") or {}
            ok = bool(res.get("ok"))
            nome = (p.get("args") or {}).get("gatilho") or p.get("ferramenta") or "passo"
            partes.append(f"{nome}: {'ok' if ok else res.get('texto') or 'falhou'}")
        return " | ".join(partes)

    return ""
    

def _emitir_evento_resposta_final(
    callback: Optional[Any], resposta: str, *, ok: bool = True
) -> None:
    """Notifica a interface que a geração terminou; não entrega o texto."""
    if not callable(callback):
        return
    try:
        callback(criar_evento_final(resposta, ok=ok))
    except Exception:
        # A interface não pode impedir a entrega da resposta ao usuário.
        pass


def chat_process(texto_usuario: str, *, on_progresso: Optional[Any] = None) -> str:
    texto_limpo = texto_usuario.strip()

    if not texto_limpo:
        estado.ultimo_turno_usou_agente = False
        return ""

    estado.ultima_entrada_usuario = texto_limpo
    estado.ultimo_turno_usou_agente = False

    rt = obter_runtime()
    sessao_id = obter_sessao_id(rt)
    acoes_mapa = mapa_acoes_db(rt)

    #? 1. Registra a mensagem do usuário antes de qualquer processamento.
    memorias: list[str] = []
    match_acao = None
    ja_salvou_user_no_db = False

    if rt is not None and sessao_id:
        try:
            ctx = rt.processar_entrada(
                sessao_id=sessao_id,
                entrada_usuario=texto_limpo,
            )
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
            console.print(
                f"[yellow]⚠️ Falha em processar_entrada, usando fallback: {e}[/yellow]"
            )
            memorias = buscar_memorias_ativas(None)
    else:
        memorias = buscar_memorias_ativas(None)

    estado.ultimo_match_acao = match_acao

    #? 2. O Intent Engine interpreta uma única vez. O chat usa o plano para
    #? decidir o roteamento e o laco consome exatamente a mesma instância.
    plano_interpretado = None
    gerar_texto_agente = None
    if MODO_AGENTE:
        try:
            gerar_texto_agente = criar_gerador_texto(temperature=0.1)
            plano_interpretado = interpretar_entrada(
                texto_limpo,
                contexto_recente=list(estado.historico_sessao[-8:]),
                gerar_texto=gerar_texto_agente,
            )
        except Exception as exc:
            console.print(f"[yellow]⚠️ Intent Engine indisponível nesta entrada: {exc}[/yellow]")

    usar_agente = bool(
        MODO_AGENTE
        and plano_interpretado is not None
        and (
            plano_interpretado.deve_usar_agente
            or parece_comando_imperativo(texto_limpo)
        )
    )
    if usar_agente:
        try:
            resposta = _processar_com_agente(
                texto_limpo,
                rt,
                sessao_id,
                acoes_mapa,
                gerar_texto=gerar_texto_agente,
                plano_interpretado=plano_interpretado,
                on_progresso=on_progresso,
            )

            estado.ultimo_turno_usou_agente = True
            resposta_final = _sanitizar_resposta_agente(resposta)
            _emitir_evento_resposta_final(
                on_progresso, resposta_final, ok=bool(resposta_final.strip())
            )
            return resposta_final

        except Exception as exc:
            print(f"⚠️ Falha no laço do agente: {exc}")
            traceback.print_exc()
            console.print(
                f"[yellow]⚠️ Falha no laço do agente, usando chat direto: {exc}[/yellow]"
            )

    #? 3. Caminho normal do chat.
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
        contexto_notas = contexto_notas_relevantes(texto_limpo)
        if contexto_notas:
            indice_usuario = next(
                (i for i, msg in enumerate(mensagens_envio)
                 if msg.get("role") == "user" and msg.get("content") == texto_limpo),
                len(mensagens_envio),
            )
            mensagens_envio.insert(indice_usuario, {"role": "system", "content": contexto_notas})
    except Exception as exc:
        console.print(f"[yellow]⚠️ Não foi possível recuperar notas para o contexto: {exc}[/yellow]")

    try:
        if callable(on_progresso):
            try:
                on_progresso(normalizar_evento_resposta({
                    "tipo": "pensando", "mensagem": "Gerando a resposta."
                }))
            except Exception:
                pass
        resposta_ia = consultar_llm(mensagens_envio)

        estado.historico_sessao.append(
            {"role": "user", "content": texto_limpo}
        )
        estado.historico_sessao.append(
            {"role": "assistant", "content": resposta_ia}
        )

        acao_disparada = (
            match_acao.acao.gatilho
            if (
                match_acao is not None
                and getattr(match_acao, "acao", None) is not None
                and getattr(match_acao, "permitida_para_role", False)
            )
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
                console.print(
                    f"[yellow]⚠️ Falha ao finalizar resposta no banco: {e}[/yellow]"
                )

        if not salvou_no_banco:
            salvar_historico_json(estado.historico_sessao)

        _emitir_evento_resposta_final(
            on_progresso, resposta_ia, ok=bool(resposta_ia and resposta_ia.strip())
        )
        return resposta_ia

    except Exception as e:
        msg_erro = f"Erro ao connectar {e}"

        if rt is not None and sessao_id:
            try:
                estado.ultimo_evento_id = rt.finalizar_resposta(
                    sessao_id=sessao_id,
                    entrada_usuario=texto_limpo,
                    resposta_ia=msg_erro,
                    acao_disparada=(
                        match_acao.acao.gatilho
                        if match_acao and getattr(match_acao, "acao", None)
                        else "nenhuma"
                    ),
                    sucesso=False,
                )
            except Exception:
                pass

        _emitir_evento_resposta_final(on_progresso, msg_erro, ok=False)
        return msg_erro