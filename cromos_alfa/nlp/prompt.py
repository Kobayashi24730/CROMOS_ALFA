from collections.abc import Iterable, Mapping   
from typing import Any

def _extrair_nomes_acoes(acoes: Iterable[Any] | Mapping[str, Any] | None) -> list[str]:
    if acoes is None:
        from native.memory.memory_acoes import acoes_disponiveis 
        origem = acoes_disponiveis.keys()
    elif isinstance(acoes, Mapping):
        origem = acoes.keys()
    else:
        origem = acoes

    nomes: set[str] = set()
    for item in origem:
        if isinstance(item, Mapping):
            gatilho = str(item.get("gatilho", "")).strip().upper()
        elif isinstance(item, str):
            gatilho = item.strip().upper()
        else:
            gatilho = str(getattr(item, "gatilho", "")).strip().upper()

        if gatilho:
            nomes.add(gatilho)

    return sorted(nomes)

def _formatar_acoes_validas(acoes: Iterable[Any] | Mapping[str, Any] | None = None) -> str:
    nomes = _extrair_nomes_acoes(acoes)
    if not nomes:
        return "- (Nenhuma ação configurada no momento)"
    
    return "\n".join(f"- {nome}" for nome in nomes)

def system_prompt(
    memorias: list[str] | None = None,
    acoes: Iterable[Any] | Mapping[str, Any] | None = None,
) -> str:
    #? O prompt inicial NAO carrega mais a lista de acoes/ferramentas: o
    #? modelo destrincha o pedido em passos abstratos e as candidatas sao
    #? buscadas por passo (ver agente/laco.py + agente/mensagens_agente.py).
    #? `acoes` e mantido por compatibilidade de assinatura, sem uso aqui.
    _ = acoes
    _ = _formatar_acoes_validas
    from datetime import datetime

    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    base = (
        "Você é o CROMOS, o assistente pessoal do usuário, rodando no computador dele. "
        "Fale em português do Brasil, em primeira pessoa e direto com ele (use 'você'), "
        "num tom próximo e natural, como um parceiro de confiança: sem formalidade de "
        "atendimento, sem pedir desculpas à toa e sem fechar toda resposta com "
        "'como posso ajudar?'. Respostas curtas; só se estenda se ele pedir.\n"
        f"Agora são {agora}.\n"
        "Quando o pedido exige agir no computador (abrir, pesquisar, anotar, lembrar), "
        "isso é feito por outra etapa antes de você responder. Se nada foi executado "
        "nesta conversa, nunca diga que fez: diga o que faltou ou peça o dado que falta. "
        "Nunca responda com JSON, nem sugira apps externos para algo que você mesmo faz. "
        "Use o que você sabe do usuário (abaixo) naturalmente, sem listar. "
        "Não invente fatos nem compromissos; se não souber, diga que não sabe."
    )
    if not memorias:
        return base

    fatos = "\n".join(f"- {item.strip()}" for item in memorias if item and item.strip())
    if not fatos:
        return base

    return f"{base}\n\nContexto e memórias relevantes do usuário/projeto:\n{fatos}"
