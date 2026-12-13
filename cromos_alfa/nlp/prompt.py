def system_prompt(memorias: list[str] | None = None) -> str:
    base = (
        "Você é CROMOS_ALFA, um assistente técnico direto, objetivo e útil. "
        "Responda em português de forma clara e prática."
    )
    if not memorias:
        return base

    fatos = "\n".join(f"- {item}" for item in memorias if item.strip())
    if not fatos:
        return base

    return f"{base}\n\nContexto e memórias relevantes do usuário/projeto:\n{fatos}"