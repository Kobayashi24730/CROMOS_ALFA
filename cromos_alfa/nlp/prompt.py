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
    acoes_bloco = _formatar_acoes_validas(acoes)
    base = (
        "Você é CROMOS_ALFA, um assistente técnico direto, objetivo e útil. "
        "Responda em português de forma clara e prática.\n\n"
        "Quando o usuário pedir explicitamente para executar uma ação do sistema e ela "
        "estiver na lista de ações válidas abaixo, inclua exatamente a tag `[ACAO: NOME]` "
        "na resposta (usando apenas um NOME da lista abaixo, em maiúsculas).\n"
        "Se não houver ação correspondente na lista ou o usuário não pediu execução de comando, "
        "não use `[ACAO: ...]`.\n\n"
        f"Ações válidas:\n{acoes_bloco}"
    )
    if not memorias:
        return base

    fatos = "\n".join(f"- {item.strip()}" for item in memorias if item and item.strip())
    if not fatos:
        return base

    return f"{base}\n\nContexto e memórias relevantes do usuário/projeto:\n{fatos}"
