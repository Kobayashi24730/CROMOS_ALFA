from native.memory.memory_acoes import acoes_disponiveis


def obter_comando_legado(nome: str) -> str | None:
    return acoes_disponiveis.get(nome)