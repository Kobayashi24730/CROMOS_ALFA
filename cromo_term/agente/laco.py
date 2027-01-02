from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from cromo_term.agente.recuperacao import PREFIXO_PERGUNTA, recuperar_falha
from cromo_term.agente.ferramentas import (
    ConfirmadorCallback,
    RegistroFerramentas,
    ResultadoFerramenta,
)
from cromo_term.agente.mensagens_agente import (
    SYSTEM_REPLANEJADOR,
    SYSTEM_SELETOR,
    montar_prompt_selecao,
    montar_prompt_replanejamento,
)
from cromo_term.agente.interpretador_entrada import interpretar_entrada
from cromo_term.agente.protocolo_resposta import normalizar_evento_resposta

GerarTextoCallback = Callable[[str, str], str]
RegistrarEventoCallback = Callable[[dict[str, Any]], None]
RegistrarProgressoCallback = Callable[[dict[str, Any]], None]


@dataclass
class ResultadoLaco:
    resposta: str
    passos_executados: list[dict[str, Any]] = field(default_factory=list)
    erros_seguidos: int = 0
    abortado_por_erro: bool = False
    replans: int = 0
    selecoes: int = 0
    sem_passos: bool = False  #? True: nada a executar (conversa); o chat responde
    tipo_entrada: Optional[str] = None
    tipos_entrada: list[str] = field(default_factory=list)


def _extrair_json_plano(texto: str) -> list[dict[str, Any]]:
    bruto = (texto or "").strip()
    if not bruto:
        return []

    # Remove cercas ```json ... ``` se o 3B insistir em formatar
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()

    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return []

    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    if not isinstance(dados, dict):
        return []

    passos = dados.get("passos")
    if not isinstance(passos, list):
        return []

    return [p for p in passos if isinstance(p, dict)]

def _extrair_json_objeto(texto: str) -> dict[str, Any]:
    bruto = (texto or "").strip()
    if not bruto:
        return {}
    bruto = re.sub(r"^```(?:json)?\s*|\s*```$", "", bruto, flags=re.IGNORECASE | re.DOTALL).strip()
    match = re.search(r"\{.*\}", bruto, flags=re.DOTALL)
    if not match:
        return {}
    try:
        dados = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return dados if isinstance(dados, dict) else {}

def _descricao_do_passo(passo: dict[str, Any]) -> str:
    #? Etapa 1 gera descricao abstrata; falls back para os campos legados
    #? (gatilho/ferramenta) para nao quebrar planos no formato antigo.
    for chave in ("descricao", "intencao", "acao", "gatilho", "ferramenta"):
        valor = str(passo.get(chave) or "").strip()
        if valor:
            return valor
    return ""

def _normalizar_texto_seletor(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(
        caractere for caractere in texto if not unicodedata.combining(caractere)
    )
    return re.sub(r"\s+", " ", texto.lower()).strip()

def _familia_da_intencao(descricao: str) -> str:
    texto = _normalizar_texto_seletor(descricao)

    #? Não interpretar perguntas ou pedidos de explicação como comandos.
    padrao_explicativo = (
        r"^\s*(?:"
        r"como\b|"
        r"por que\b|"
        r"porque\b|"
        r"o que\b|"
        r"qual\b|"
        r"quais\b|"
        r"quando\b|"
        r"onde\b|"
        r"de que forma\b|"
        r"explique\b|"
        r"explica\b|"
        r"explicar\b|"
        r"me explique\b|"
        r"me explica\b|"
        r"me ensine\b|"
        r"ensine\b|"
        r"voce sabe\b|"
        r"sabe me dizer\b|"
        r"gostaria de saber\b"
        r")"
    )
    if re.search(padrao_explicativo, texto):
        return ""
    if re.search( r"\b(?:pesquis\w*|busc\w*|procur\w*)\b", texto):
        return "pesquisa"
    if re.search(r"\b(?:abr\w*|inici\w*|execut\w*|rod\w*)\b", texto):
        return "abrir"
    return ""

def _extrair_aliases_candidata(candidata: dict[str, Any]) -> list[str]:
    descricao = str(candidata.get("descricao") or "")
    match = re.search(r"\((.*?)\)", descricao)

    if not match:
        return[]
    
    aliases = []

    for item in match.group(1).split(","):
        alias = _normalizar_texto_seletor(item)
        if not alias:
            continue
        #? Remove verbos de aÃ§Ã£o do inÃ­cio para obter o destino.
        alias = re.sub(
            r"^(?:abrir|abra|pesquisar|pesquise|pesquisa|"
            r"buscar|busque|busca|procurar|procure|procura)\s+",
            "",
            alias,
        ).strip()
        if len(alias) >= 3 and alias not in aliases:
            aliases.append(alias)
    return aliases

def _candidata_corresponde_ao_destino(
    descricao: str,
    candidata: dict[str, Any],
) -> bool:
    texto = _normalizar_texto_seletor(descricao)
    for alias in _extrair_aliases_candidata(candidata):
        alias_norm = _normalizar_texto_seletor(alias)
        if not alias_norm:
            continue
        padrao = (
            rf"(?<![a-z0-9])"
            rf"{re.escape(alias_norm)}"
            rf"(?![a-z0-9])"
        )

        if re.search(padrao, texto):
            return True
    return False

def _extrair_termo_do_passo(
    descricao: str,
    candidata: dict[str, Any],
) -> str:
    texto = _normalizar_texto_seletor(descricao)

    texto = re.sub(
        r"^\s*(?:pesquisar|pesquise|pesquisa|buscar|busque|"
        r"busca|procurar|procure|procura)\s+"
        r"(?:(?:por|sobre)\s+)?",
        "",
        texto,
        flags=re.IGNORECASE,
    )

    # Remove somente a indicação final da plataforma reconhecida.
    for alias in _extrair_aliases_candidata(candidata):
        alias_norm = _normalizar_texto_seletor(alias)
        padrao = (
            rf"\s+(?:no|na|em|pelo|pela)\s+"
            rf"{re.escape(alias_norm)}\s*$"
        )

        texto = re.sub(
            padrao,
            "",
            texto,
            flags=re.IGNORECASE,
        )

    return texto.strip(" .,!?:;")
def _selecionar_deterministicamente(
    descricao: str,
    candidatas: list[dict[str, Any]],
) -> Optional[dict[str, Any]]:
    familia = _familia_da_intencao(descricao)
    if not familia:
        return None

    correspondencias = []

    for candidata in candidatas:
        gatilho = str(candidata.get("gatilho") or "").upper()
        #? SÃ³ seleciona gatilhos cadastrados no banco.
        if familia == "pesquisa":
            if not gatilho.startswith(("PESQUIS", "BUSC", "PROCUR")):
                continue
        elif familia == "abrir":
            if gatilho.startswith(("PESQUIS", "BUSC", "PROCUR")):
                continue
        if not _candidata_corresponde_ao_destino(descricao, candidata):
            continue

        correspondencias.append(candidata)

    #? NÃ£o arrisca escolher quando hÃ¡ mais de uma possibilidade.
    if len(correspondencias) != 1:
        return None

    escolhida = correspondencias[0]
    resultado = {
        "ferramenta": str(escolhida.get("ferramenta") or ""),
        "gatilho": str(escolhida.get("gatilho") or ""),
        "args": {},
    }
    if familia == "pesquisa":
        termo = _extrair_termo_do_passo(
            descricao,
            escolhida,
        )
        if not termo:
            return None

        resultado["args"]["termo"] = termo

    return resultado

def _selecionar_ferramenta(
    registro: RegistroFerramentas,
    passo_abstrato: dict[str, Any],
    entrada_usuario: str,
    gerar_texto: GerarTextoCallback,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
    ferramentas_permitidas: Optional[set[str]] = None,
) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    #? Etapas 2+3: busca candidatas pela descricao do passo e deixa o modelo
    #? escolher a melhor SOMENTE entre elas. Retorna (passo_concreto, candidatas).
    descricao = _descricao_do_passo(passo_abstrato)
    candidatas = registro.buscar_candidatas(descricao)
    if ferramentas_permitidas is not None:
        candidatas = [c for c in candidatas if str(c.get("ferramenta") or "") in ferramentas_permitidas]
    if not candidatas:
        return None, candidatas
    
    #? Primeiro tenta selecionar sem chamar o LLM.
    escolha = _selecionar_deterministicamente(descricao, candidatas)
    #? Se nÃ£o houver correspondÃªncia inequÃ­voca, usa o Llama.
    if escolha is None:
        prompt = montar_prompt_selecao(passo_abstrato, candidatas, entrada_usuario, contexto_recente)
        try:
            bruto = gerar_texto(SYSTEM_SELETOR, prompt)
        except Exception:
            return None, candidatas
        escolha = _extrair_json_objeto(bruto)

    ferramenta = str(escolha.get("ferramenta") or "").strip()
    if not ferramenta or ferramenta.lower() == "null":
        return None, candidatas

    #? Validacao dura: a escolha precisa estar na lista de candidatas.
    #? Gatilho so conta para candidatas de acao; em ferramentas comuns o campo e ignorado
    #? (o 3B escreveu "anexar ao final" como gatilho de salvar_nota).
    gatilho_escolhido = escolha.get("gatilho")
    gatilho_norm = (
        _normalizar_gatilho(str(gatilho_escolhido)) if gatilho_escolhido else ""
    )
    escolhida: Optional[dict[str, Any]] = None
    for cand in candidatas:
        if ferramenta != str(cand.get("ferramenta") or ""):
            continue
        cand_gatilho = str(cand.get("gatilho") or "")
        if not cand_gatilho:
            escolhida = cand
            break
        if gatilho_norm == _normalizar_gatilho(cand_gatilho):
            escolhida = cand
            break
    if escolhida is None:
        return None, candidatas

    #? Argumentos permitidos = os do catalogo da ferramenta escolhida (nada de "termo" em nota).
    permitidos = {str(k).rstrip("*") for k in (escolhida.get("args") or {})}
    if escolhida.get("gatilho"):
        permitidos.add("termo")  #? acoes do banco sempre aceitam termo (o executor ignora se nao usa)
    concreto: dict[str, Any] = {"ferramenta": ferramenta}
    if escolhida.get("gatilho"):
        concreto["gatilho"] = str(escolhida["gatilho"])  #? nome canonico do catalogo

    def _aceitar(fonte: dict[str, Any]) -> None:
        for k, v in fonte.items():
            if k in permitidos and v not in (None, "") and k not in concreto:
                concreto[k] = v

    _aceitar(passo_abstrato)  #? o que o planejador extraiu tem prioridade
    escolha_args = escolha.get("args") if isinstance(escolha.get("args"), dict) else {}
    _aceitar(escolha_args)
    # Valida caminhos de notas sem achatar subpastas. O handler repete a
    # validacao no momento da gravacao, como segunda barreira de seguranca.
    if "titulo" in permitidos and isinstance(concreto.get("titulo"), str):
        try:
            from cromo_term.agente.notas import _caminho_nota_seguro
            slug, _ = _caminho_nota_seguro(concreto["titulo"])
            concreto["titulo"] = slug
        except (ImportError, ValueError):
            return None, candidatas
    return concreto, candidatas

def _passo_concreto_permitido(
    registro: RegistroFerramentas,
    passo: dict[str, Any],
    *,
    tipo_chave: str | None = None,
    tipo_entrada: Any = None,
    pedido_explicito_nota: bool = False,
    ferramentas_permitidas: Optional[set[str]] = None,
) -> bool:
    """Valida a operaÃ§Ã£o contra as permissÃµes definidas pelo interpretador."""
    ferramenta = str(passo.get("ferramenta") or "").strip()
    gatilho = str(passo.get("gatilho") or "").strip()

    if ferramentas_permitidas is not None:
        ferramenta_real = ferramenta
        if gatilho:
            ferramenta_real = "executar_acao"
        elif ferramenta and ferramenta != "executar_acao":
            mapa = {_normalizar_gatilho(g): g for g in registro.gatilhos_ativos()}
            if _resolver_gatilho_candidato(_normalizar_gatilho(ferramenta), mapa):
                ferramenta_real = "executar_acao"
        return ferramenta_real in ferramentas_permitidas

    if tipo_chave == "acao_externa":
        if ferramenta == "executar_acao":
            return True
        mapa = {_normalizar_gatilho(g): g for g in registro.gatilhos_ativos()}
        candidato = gatilho or ferramenta
        return bool(candidato and _resolver_gatilho_candidato(_normalizar_gatilho(candidato), mapa))

    if pedido_explicito_nota:
        return ferramenta in {"ler_nota", "salvar_nota", "editar_nota"}

    if tipo_entrada is not None:
        permitidas = set(getattr(tipo_entrada, "ferramentas_sugeridas", ()) or ())
        if permitidas:
            return ferramenta in permitidas

    return True


def _tem_passo_executavel(plano: list[dict[str, Any]]) -> bool:
    return bool(plano)

def _passo_ja_concreto(passo: dict[str, Any]) -> bool:
    #? Compatibilidade: plano antigo ja traz ferramenta+gatilho explicitos
    #? e a ferramenta existe no registro -> executa direto, sem selecao.
    return bool(str(passo.get("ferramenta") or "").strip())

def _emitir_evento(
    registrar_evento: Optional[RegistrarEventoCallback],
    evento: dict[str, Any],
) -> None:
    if registrar_evento is None:
        return
    try:
        registrar_evento(evento)
    except Exception:
        #? Falha de telemetria/banco nÃ£o deve abortar a resposta ao usuÃ¡rio
        pass

def _emitir_progresso(
    callback: Optional[RegistrarProgressoCallback], evento: dict[str, Any]
) -> None:
    """Emite progresso para a interface sem deixar falhas visuais abortarem o agente."""
    if callback is None:
        return
    try:
        callback(normalizar_evento_resposta(evento))
    except Exception:
        pass

def _normalizar_gatilho(nome: str) -> str:
    return re.sub(r"\s+", " ", nome.replace("_", " ")).strip().upper()

def _eh_erro_de_confirmacao(texto_res: str) -> bool:
    t = (texto_res or "").lower()
    return "confirma" in t and ("cancelad" in t or "necess" in t)

def _filtrar_passos_replan(
    passos: list[dict[str, Any]],
    gatilhos_vistos: set[tuple[str, str]],
    tentativas_restantes: int,
) -> list[dict[str, Any]]:
    #? O replan sÃ³ pode trazer passos NOVOS (gatilho+termo nÃ£o executado),
    #? senÃ£o o modelo entra em loop repetindo o passo que falhou.
    uteis: list[dict[str, Any]] = []
    for passo in passos:
        cand = _normalizar_gatilho(str(passo.get("gatilho") or passo.get("ferramenta") or ""))
        termo = str(passo.get("termo") or passo.get("query") or passo.get("busca") or "").strip().lower()
        if cand and (cand, termo) in gatilhos_vistos:
            continue
        uteis.append(passo)
    return uteis[: max(0, tentativas_restantes)]

def _resolver_gatilho_candidato(
    candidato_norm: str,
    mapa_gatilhos: dict[str, str],
) -> Optional[str]:
    #? CorrespondÃªncia exata primeiro (comportamento atual).
    if candidato_norm in mapa_gatilhos:
        return mapa_gatilhos[candidato_norm]

    cand = candidato_norm.split()
    if not cand:
        return None

    #? TolerÃ¢ncia por prefixo de tokens para variaÃ§Ãµes tÃ­picas do planejador
    #? (ex.: "PESQUISAR_NO_YOUTUBE_COM_TERMO" -> "PESQUISAR_NO_YOUTUBE").
    #? SÃ³ vale relaÃ§Ã£o de prefixo; gatilho inventado sem prefixo conhecido
    #? (ex.: "ABRIR_YOUTUBE_RESULTADO") continua invÃ¡lido.
    melhor: Optional[str] = None
    melhor_len = 0
    for norm, raw in mapa_gatilhos.items():
        known = norm.split()
        if len(cand) > len(known) and cand[:len(known)] == known:
            if len(known) > melhor_len:
                melhor, melhor_len = raw, len(known)
        elif len(known) > len(cand) >= 2 and known[:len(cand)] == cand:
            if len(cand) > melhor_len:
                melhor, melhor_len = raw, len(cand)
    return melhor

def _executar_passo(
    registro: RegistroFerramentas,
    passo: dict[str, Any],
    entrada_usuario: str,
    confirmar: Optional[ConfirmadorCallback],
) -> tuple[str, dict[str, Any], ResultadoFerramenta]:
    ferramenta = str(passo.get("ferramenta", "")).strip()
    gatilho = str(passo.get("gatilho", "")).strip()
    gatilhos_raw = registro.gatilhos_ativos()
    mapa_gatilhos = {_normalizar_gatilho(g): g for g in gatilhos_raw}

    args = {
        k: v
        for k, v in passo.items()
        if k != "ferramenta"
        and v is not None
        and (v != "" or (k == "conteudo" and passo.get("modo") == "substituir_tudo"))
    }

    #? Caso 1: passo via gatilho explÃ­cito
    if gatilho:
        gatilho_norm = _normalizar_gatilho(gatilho)
        gatilho_resolvido = _resolver_gatilho_candidato(gatilho_norm, mapa_gatilhos)
        if gatilho_resolvido is None:
            return (
                "passo_invalido", args,
                {"ok": False, "texto": (
                        f"Gatilho nÃ£o autorizado ou inexistente: "
                        f"{gatilho}"
                    ),
                },
            )

        args_gatilho = {
            k: v for k, v in args.items()
            if k != "gatilho"
        }

        res = registro.executar_gatilho(
            gatilho=gatilho_resolvido,
            args=args_gatilho,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
        )

        args_log = {
            "gatilho": gatilho_resolvido,
            **args_gatilho
        }

        return "executar_acao", args_log, res

    #? Caso 2: modelo colocou o nome do gatilho no campo `ferramenta`
    ferramenta_norm = _normalizar_gatilho(ferramenta)
    gatilho_via_ferramenta = (
        _resolver_gatilho_candidato(ferramenta_norm, mapa_gatilhos) if not gatilho else None
    )
    if gatilho_via_ferramenta is not None:
        gatilho_resolvido = gatilho_via_ferramenta
        res = registro.executar_gatilho(
            gatilho=gatilho_resolvido,
            args=args,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
        )
        args_log = {"gatilho": gatilho_resolvido, **args}
        return "executar_acao", args_log, res

    if not ferramenta:
        return (
            "passo_invalido",
            args,
            {"ok": False, "texto": "Passo sem 'ferramenta' ou 'gatilho' vÃ¡lido."},
        )

    res = registro.executar(
        nome=ferramenta,
        args=args,
        entrada_usuario=entrada_usuario,
        confirmar=confirmar,
    )
    return ferramenta, args, res


def criar_registrador_evento_final(
    rt: Any,
    *,
    on_evento_final: Optional[Callable[[dict[str, Any], Any], None]] = None,
) -> Callable[[dict[str, Any]], None]:
    #? Grava apenas o evento 'resposta_final' via rt.finalizar_resposta.
    def registrar_evento(evento: dict[str, Any]) -> None:
        if not isinstance(evento, dict):
            return
        if evento.get("ferramenta") != "resposta_final":
            return
        entrada = str(evento.get("entrada_usuario") or "")
        resposta = str(evento.get("resposta_ia") or "")
        acao_raw = evento.get("acao_disparada")
        acao = "" if acao_raw is None else str(acao_raw)
        sucesso = bool(evento.get("sucesso", False))

        retorno_rt = rt.finalizar_resposta(entrada, resposta, acao, sucesso)
        if on_evento_final is not None:
            on_evento_final(evento, retorno_rt)

    return registrar_evento

def _montar_resposta_deterministica(
    contexto_modelo: list[dict[str, Any]],
    abortado_por_erro: bool,
) -> Optional[str]:
    #? Resposta montada so com o texto dos resultados (nunca devolve JSON ao usuario).
    if not contexto_modelo:
        return None
    oks: list[str] = []
    falhas: list[str] = []
    simulados: list[str] = []

    for item in contexto_modelo:
        texto = str(item.get("texto") or "").strip()
        if not texto:
            continue

        if "[SIMULADO]" in texto.upper():
            simulados.append(texto)
        elif item.get("ok"):
            oks.append(texto)
        else:
            falhas.append(texto)

    falhas = list(dict.fromkeys(falhas))
    partes: list[str] = list(oks)

    if simulados:
        partes.append(
            "As operaÃ§Ãµes foram apenas simuladas. "
            "Nenhuma aÃ§Ã£o foi executada de verdade."
        )
        partes.extend(simulados)

    if falhas:
        perguntas = [t for t in falhas if t.startswith(PREFIXO_PERGUNTA)]
        falhas = [t for t in falhas if not t.startswith(PREFIXO_PERGUNTA)]
        partes.extend(perguntas)
        faltam = [t for t in falhas if t.startswith("Faltam dados")]
        if faltam:
            partes.append("NÃ£o deu para fazer: " + " ".join(faltam)
                          + " Me diga o que falta e eu tento de novo.")
        elif falhas:
            partes.append("NÃ£o consegui concluir: " + " ".join(falhas))
    return "\n".join(partes) if partes else None


def rodar_laco_agente(
    entrada_usuario: str,
    registro: RegistroFerramentas,
    gerar_texto: GerarTextoCallback,
    registrar_evento: Optional[RegistrarEventoCallback] = None,
    on_progresso: Optional[RegistrarProgressoCallback] = None,
    sessao_id: Optional[str] = None,
    titulos_notas: Optional[list[str]] = None,
    confirmar: Optional[ConfirmadorCallback] = None,
    max_rodadas: int = 3,
    max_erros_seguidos: int = 3,
    max_replans: int = 2,
    limite_candidatas: int = 8,
    contexto_recente: Optional[list[dict[str, Any]]] = None,
    delegar_conversa: bool = False,
    plano_interpretado: Any = None,
) -> ResultadoLaco:
    #? contexto_recente: ultimas mensagens ({"role","content"}) p/ resolver "isso", "o que eu falei".
    #? delegar_conversa=True: sem nenhuma acao a executar devolve sem_passos=True e
    #? resposta vazia, para o chat responder com a persona (em vez de eu responder aqui).
    _ = titulos_notas  #? titulos nao entram mais no prompt inicial; a busca
    #? de candidatas por descricao cobre notas quando o passo menciona nota.
    _ = limite_candidatas

    # O Intent Engine e o unico componente que interpreta a mensagem original.
    # O laÃ§o apenas consome as intenÃ§Ãµes e executa os passos que jÃ¡ vÃªm autorizados.
    interpretacao = plano_interpretado or interpretar_entrada(
        texto=entrada_usuario,
        contexto_recente=contexto_recente,
        gerar_texto=gerar_texto,
    )
    tipo_chave = interpretacao.tipo_entrada
    tipos_chave = interpretacao.tipos_entrada
    intencoes_planejadas = [
        {
            "indice": item.indice,
            "tipo": item.tipo,
            "objetivo": item.objetivo or item.texto,
            "responder": item.responder,
            "depende_de": list(item.depende_de),
            "operacoes": [
                str(p.get("descricao") or p.get("intencao") or p.get("acao") or "OperaÃ§Ã£o planejada")
                for p in item.passos
            ],
        }
        for item in interpretacao.intencoes
    ]
    resumo_plano = str(getattr(interpretacao, "resumo", "") or "").strip()
    total_operacoes = sum(len(item.passos) for item in interpretacao.intencoes)
    mensagem_plano = resumo_plano or (
        f"Plano definido: {len(intencoes_planejadas)} intenÃ§Ã£o(Ãµes) e "
        f"{total_operacoes} operaÃ§Ã£o(Ãµes)."
    )
    _emitir_progresso(
        on_progresso,
        {
            "tipo": "plano_pronto",
            "mensagem": mensagem_plano,
            "origem_plano": getattr(interpretacao, "origem", "desconhecida"),
            "total_intencoes": len(intencoes_planejadas),
            "total_operacoes": total_operacoes,
            "intencoes": intencoes_planejadas,
        },
    )
    # O limite considera a quantidade real de operaÃ§Ãµes planejadas, nÃ£o apenas
    # a quantidade de intenÃ§Ãµes. Uma frase pode exigir vÃ¡rias aÃ§Ãµes ordenadas.
    limite_passos = min(
        64,
        max(max_rodadas, sum(len(item.passos) for item in interpretacao.intencoes)),
    )
    plano = interpretacao.passos_para_execucao()[:limite_passos]
    intencoes_resposta = [
        {
            "indice": item.indice,
            "tipo": item.tipo,
            "texto": item.texto,
            "objetivo": item.objetivo,
            "responder": item.responder,
            "depende_de": list(item.depende_de),
        }
        for item in interpretacao.intencoes
    ]

    if delegar_conversa and not plano:
        return ResultadoLaco(
            resposta="", sem_passos=True, tipo_entrada=tipo_chave,
            tipos_entrada=tipos_chave,
        )

    historico_passos: list[dict[str, Any]] = []
    contexto_modelo: list[dict[str, Any]] = []
    erros_seguidos = 0
    abortado_por_erro = False
    gatilhos_vistos: set[tuple[str, str]] = set()
    notas_gravadas: set[str] = set()
    pesquisa_ja_executada = False
    replans = 0
    selecoes = 0
    fila: list[dict[str, Any]] = list(plano)
    rodada = 0
    # IntenÃ§Ãµes sem operaÃ§Ãµes jÃ¡ estÃ£o satisfeitas do ponto de vista da execuÃ§Ã£o.
    # As demais sÃ³ ficam concluÃ­das quando todos os seus passos terminam com sucesso.
    status_intencoes: dict[int, str] = {
        item.indice: ("concluida" if not item.passos else "pendente")
        for item in interpretacao.intencoes
    }

    meta_referencia: dict[str, Any] = {}
    while fila:
        envelope = fila.pop(0)
        rodada += 1
        meta = envelope.pop("__meta_intencao", {}) if isinstance(envelope, dict) else {}
        meta_referencia = dict(meta or {})
        texto_intencao = str(meta_referencia.get("texto") or entrada_usuario)
        tipo_passo = str(meta_referencia.get("tipo") or tipo_chave or "")
        permitidas_lista = meta_referencia.get("ferramentas_permitidas")
        permitidas = set(permitidas_lista) if isinstance(permitidas_lista, (list, tuple, set)) else None
        passo_abstrato = envelope
        indice_intencao = meta_referencia.get("indice")

        # Não executar outros passos de uma intenção que já falhou
        # ou foi bloqueada por uma dependência.
        status_atual = (
            status_intencoes.get(indice_intencao)
            if isinstance(indice_intencao, int) else None
        )
        if status_atual in ("falhou", "bloqueada"):
            continue

        dependencias = meta_referencia.get("depende_de", [])
        dependencias = [d for d in dependencias if isinstance(d, int)] if isinstance(dependencias, list) else []
        bloqueadas = [d for d in dependencias if status_intencoes.get(d) != "concluida"]
        if bloqueadas:
            motivo = (
                "Etapa ignorada porque depende de uma intenÃ§Ã£o que nÃ£o foi concluÃ­da "
                f"(Ã­ndice(s): {', '.join(str(d + 1) for d in bloqueadas)})."
            )
            if isinstance(indice_intencao, int):
                status_intencoes[indice_intencao] = "bloqueada"
            contexto_modelo.append({
                "intencao": indice_intencao,
                "ok": False,
                "ignorada": True,
                "texto": motivo,
            })
            _emitir_progresso(on_progresso, {
                "tipo": "etapa_pulada", "mensagem": motivo,
                "intencao": indice_intencao, "depende_de": bloqueadas,
            })
            continue

        # O passo concreto continua sujeito Ã  polÃ­tica definida pelo Intent Engine.
        passo = passo_abstrato
        if _passo_ja_concreto(passo_abstrato):
            if not _passo_concreto_permitido(
                registro, passo_abstrato,
                tipo_chave=tipo_passo,
                ferramentas_permitidas=permitidas,
            ):
                if isinstance(indice_intencao, int):
                    status_intencoes[indice_intencao] = "falhou"
                continue
        else:
            concreto, candidatas = _selecionar_ferramenta(
                registro, passo_abstrato, texto_intencao, gerar_texto,
                contexto_recente, ferramentas_permitidas=permitidas,
            )
            if concreto is None:
                # O interpretador jÃ¡ decidiu a intenÃ§Ã£o; sem candidata, nÃ£o inventamos outra operaÃ§Ã£o.
                if isinstance(indice_intencao, int):
                    status_intencoes[indice_intencao] = "falhou"
                continue
            selecoes += 1
            passo = concreto

        #? O 3B costuma gerar 2-3 passos para o mesmo pedido de nota ("criar", "anexar",
        #? "salvar"). Depois de gravar uma nota neste turno, nao grava de novo na mesma.
        titulo_nota = ""
        if str(passo.get("ferramenta") or "") in ("salvar_nota", "editar_nota"):
            titulo_nota = re.sub(
                r"\.md$", "", str(passo.get("titulo") or "").strip(), flags=re.IGNORECASE
            ).replace(" ", "-").lower()
            if titulo_nota and titulo_nota in notas_gravadas:
                continue

        gatilho_candidato = _normalizar_gatilho(
            str(passo.get("gatilho") or passo.get("ferramenta") or "")
        )
        termo_candidato = str(
            passo.get("termo") or passo.get("query") or passo.get("busca") or ""
        ).strip()

        termo_norm = "" if termo_candidato.lower() in ("{termo}", "termo", "none", "null") else termo_candidato.lower()
        #? Bloqueia chamadas de pesquisa sem termo explÃ­cito no passo (evita search_query= vazio)
        eh_pesquisa = any(p in gatilho_candidato for p in ("PESQUIS", "BUSC", "PROCUR"))
        if eh_pesquisa:
            if pesquisa_ja_executada and not termo_norm:
                continue
            if not termo_norm and historico_passos:
                continue

        #? Evita repetir exatamente o mesmo gatilho + termo no mesmo turno
        #? Assinatura = todos os argumentos (antes so o termo: 3 notas diferentes com o
        #? mesmo "termo" eram descartadas como repeticao).
        assinatura = termo_norm or json.dumps(
            {k: v for k, v in passo.items() if k not in ("ferramenta", "gatilho")},
            sort_keys=True, ensure_ascii=False, default=str,
        )
        chave_dedup = (gatilho_candidato, assinatura)
        if gatilho_candidato and chave_dedup in gatilhos_vistos:
            continue
        if gatilho_candidato:
            gatilhos_vistos.add(chave_dedup)

        descricao_etapa = _descricao_do_passo(passo_abstrato) or str(passo.get("ferramenta") or "Executando ferramenta")
        _emitir_progresso(
            on_progresso,
            {
                "tipo": "etapa_iniciada",
                "mensagem": descricao_etapa or "Executando ferramenta...",
                "ferramenta": str(passo.get("ferramenta") or ""),
            },
        )
        ferramenta, args_log, res = _executar_passo(
            registro=registro,
            passo=passo,
            entrada_usuario=texto_intencao,
            confirmar=confirmar,
        )

        #? RecuperaÃ§Ã£o (uma vez por passo): corrige argumentos, aceita "jÃ¡ existe" ou pergunta.
        if not bool(res.get("ok", False)):
            rec = recuperar_falha(ferramenta, args_log, res)
            if rec is not None:
                if rec["tipo"] == "tratar_como_ok":
                    res = {"ok": True, "texto": rec["texto"],
                           "dados": {**(res.get("dados") or {}), "recuperado": True}}
                elif rec["tipo"] == "retentar":
                    passo_corrigido = {**passo, **rec["args"]}
                    ferramenta, args_log, res2 = _executar_passo(
                        registro=registro, passo=passo_corrigido,
                        entrada_usuario=texto_intencao, confirmar=confirmar,
                    )
                    if res2.get("ok"):
                        res = {**res2, "texto": f"{res2.get('texto', '')} ({rec['motivo']})".strip()}
                    else:
                        res = res2
                elif rec["tipo"] == "perguntar":
                    res = {**res, "texto": rec["texto"]}

        ok = bool(res.get("ok", False))
        if ok and eh_pesquisa:
            pesquisa_ja_executada = True
        if ok and titulo_nota:
            notas_gravadas.add(titulo_nota)
        texto_res = str(res.get("texto", ""))
        _emitir_progresso(
            on_progresso,
            {
                "tipo": "etapa_concluida" if ok else "etapa_falhou",
                "mensagem": texto_res or ("Etapa concluÃ­da." if ok else "A etapa falhou."),
                "ferramenta": ferramenta,
                "sucesso": ok,
            },
        )
        #? Passo invÃ¡lido DEPOIS de um sucesso neste turno Ã© cadeia inventada
        #? pelo planejador (ex.: "abrir resultado", "clicar vÃ­deo"). O pedido
        #? jÃ¡ foi cumprido: encerra sem contar erro e sem envenenar a resposta
        #? final com um "passo_invalido" que o usuÃ¡rio nÃ£o pediu.
        if ferramenta == "passo_invalido" and any(
            bool((p.get("resultado") or {}).get("ok")) for p in historico_passos
        ):
            if isinstance(indice_intencao, int):
                status_intencoes[indice_intencao] = "falhou"
            continue

        registro_passo = {
            "rodada": rodada,
            "ferramenta": ferramenta,
            "args": args_log,
            "resultado": dict(res),
        }
        historico_passos.append(registro_passo)
        contexto_modelo.append(
            {
                "rodada": rodada,
                "ferramenta": ferramenta,
                "ok": ok,
                "texto": texto_res,
            }
        )

        _emitir_evento(
            registrar_evento,
            {
                "sessao_id": sessao_id,
                "entrada_usuario": entrada_usuario,
                "acao_disparada": args_log.get("gatilho"),
                "ferramenta": ferramenta,
                "argumentos_json": args_log,
                "resultado_json": dict(res),
                "sucesso": ok,
            },
        )

        if ok:
            erros_seguidos = 0
            if isinstance(indice_intencao, int) and not any(
                isinstance(item, dict)
                and isinstance(item.get("__meta_intencao"), dict)
                and item["__meta_intencao"].get("indice") == indice_intencao
                for item in fila
            ):
                status_intencoes[indice_intencao] = "concluida"
        else:
            erros_seguidos += 1
            # Se o turno ja teve sucesso, a falha e de passo complementar
            # inventado pelo planejador: nao replaneja nem deixa o erro
            # antigo envenenar a resposta final.
            ja_houve_sucesso = any(
                bool((p.get("resultado") or {}).get("ok")) for p in historico_passos[:-1]
            )
            if ja_houve_sucesso:
                contexto_modelo.pop()
                if isinstance(indice_intencao, int):
                    status_intencoes[indice_intencao] = "falhou"

                if erros_seguidos >= max_erros_seguidos:
                    abortado_por_erro = True
                    break

                # A falha encerra esta intenção, não o turno inteiro.
                continue
            #? Devolve o erro ao modelo para ele corrigir o passo (replan).
            #? Sem correÃ§Ã£o possÃ­vel ou sem tentativas: mantÃ©m a trava atual
            #? de abortar apÃ³s max_erros_seguidos erros seguidos.
            if (
                replans < max_replans
                and erros_seguidos < max_erros_seguidos
                and not _eh_erro_de_confirmacao(texto_res)
                and not texto_res.startswith("Faltam dados")
                and tipo_passo in ("acao_externa", "pedido_nota")
            ):
                replans += 1
                #? Correcao tambem e destrinchamento abstrato (sem lista):
                #? os passos novos passam pela mesma busca+selecao.
                prompt_replan = montar_prompt_replanejamento(
                    entrada_usuario=texto_intencao,
                    historico_passos=historico_passos,
                    erro_atual={
                        "rodada": rodada,
                        "ferramenta": ferramenta,
                        "args": args_log,
                        "ok": False,
                        "texto": texto_res,
                    },
                    tentativas_restantes=max_replans - replans + 1,
                )
                try:
                    bruto_replan = gerar_texto(SYSTEM_REPLANEJADOR, prompt_replan)
                    novos = _filtrar_passos_replan(
                        _extrair_json_plano(bruto_replan),
                        gatilhos_vistos,
                        tentativas_restantes=max_replans - replans + 1
                    )
                except Exception:
                    novos = []
                if novos:
                    # A correÃ§Ã£o herda as permissÃµes da intenÃ§Ã£o original.
                    novos_envelopados = [
                        {**novo, "__meta_intencao": dict(meta_referencia)}
                        for novo in novos
                    ]
                    fila = novos_envelopados + fila
                    continue
            if isinstance(indice_intencao, int):
                status_intencoes[indice_intencao] = "falhou"
            if erros_seguidos >= max_erros_seguidos:
                abortado_por_erro = True
                break

    if delegar_conversa and not historico_passos:
        return ResultadoLaco(
            resposta="", sem_passos=True, selecoes=selecoes,
            tipo_entrada=tipo_chave, tipos_entrada=tipos_chave,
        )

    _emitir_progresso(
        on_progresso,
        {"tipo": "preparando_resposta", "mensagem": "Preparando a resposta final."},
    )

    resposta_det = _montar_resposta_deterministica(
        contexto_modelo=contexto_modelo,
        abortado_por_erro=abortado_por_erro,
    )
    somente_acoes_externas = (
        bool(interpretacao.intencoes) and all(getattr(item, "tipo", "") == "acao_externa" for item in interpretacao.intencoes)
    )
    ha_resultado_simulado = any(
        "[SIMULADO]" in str(item.get("texto") or "").upper() for item in contexto_modelo
    )

    if resposta_det is not None and (
        not interpretacao.requer_resposta
        or (somente_acoes_externas and ha_resultado_simulado)
    ):
        resposta = resposta_det
    else:
        system_final = (
            "[RESPOSTA_FINAL] Responda em texto corrido, nunca em JSON. "
            "VocÃª Ã© o cromo_term, um assistente pessoal local. "
            "Responda em portuguÃªs e atenda TODAS as intenÃ§Ãµes marcadas para resposta. "
            "Uma intenÃ§Ã£o de salvar/editar notas nÃ£o substitui uma pergunta tÃ©cnica presente na mesma mensagem. "
            "Quando houver um pedido de cÃ³digo, forneÃ§a o cÃ³digo solicitado. "
            "Use os resultados das ferramentas para confirmar operaÃ§Ãµes; nunca afirme sucesso quando ok=false. "
            "NÃ£o invente que uma operaÃ§Ã£o foi executada se ela nÃ£o aparece nos resultados."
        )
        payload_final = json.dumps(
            {
                "pedido_original": entrada_usuario,
                "intencoes_identificadas": intencoes_resposta,
                "abortado_por_erro": abortado_por_erro,
                "replans": replans,
                "selecoes": selecoes,
                "resultados_execucao": contexto_modelo,
            },
            ensure_ascii=False,
        )
        resposta = gerar_texto(system_final, payload_final).strip()

    ultimo_gatilho = (
        historico_passos[-1]["args"].get("gatilho")
        if historico_passos
        else None
    )

    _emitir_evento(
        registrar_evento,
        {
            "sessao_id": sessao_id,
            "entrada_usuario": entrada_usuario,
            "resposta_ia": resposta,
            "acao_disparada": ultimo_gatilho,
            "ferramenta": "resposta_final",
            "argumentos_json": None,
            "resultado_json": {
                "total_passos": len(historico_passos),
                "abortado_por_erro": abortado_por_erro,
                "replans": replans,
                "selecoes": selecoes,
                "passos": historico_passos,
            },
            "sucesso": (
                all(bool((p.get("resultado") or {}).get("ok")) for p in historico_passos)
                and not abortado_por_erro
            ),
        }
    )
    
    return ResultadoLaco(
        resposta=resposta,
        passos_executados=historico_passos,
        erros_seguidos=erros_seguidos,
        abortado_por_erro=abortado_por_erro,
        replans=replans,
        selecoes=selecoes,
        tipo_entrada=tipo_chave,
        tipos_entrada=tipos_chave,
    )
