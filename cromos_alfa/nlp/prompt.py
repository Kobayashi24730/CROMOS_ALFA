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
    base = (
        "Responda em português."
    )
    if not memorias:
        return base

    fatos = "\n".join(f"- {item.strip()}" for item in memorias if item and item.strip())
    if not fatos:
        return base

    return f"{base}\n\nContexto e memórias relevantes do usuário/projeto:\n{fatos}"
