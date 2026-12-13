from native.memory.memory_acoes import acoes_disponiveis    

def _formatar_acoes_validas() -> str:
    if not acoes_disponiveis:
        return "- (Nenhuma ação configurada no momento)"

    nomes = sorted(str(chave).strip().upper() for chave in acoes_disponiveis.keys() if str(chave).strip())
    return "\n".join(f"- {nome}" for nome in nomes)

def system_prompt(memorias: list[str] | None = None) -> str:
    acoes_bloco = _formatar_acoes_validas()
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