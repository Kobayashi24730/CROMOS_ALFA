from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class FerramentaSpec:
    nome: str
    descricao: str
    parametros: dict[str, Any]
    handler: Callable[[dict[str, Any], str], dict[str, Any]]
    requer_confirmacao_padrao: bool = False
    gatilhos: tuple[str, ...] = ()


@dataclass(frozen=True)
class GatilhoRegra:
    gatilho: str
    ferramenta: str
    argumentos_padrao: dict[str, Any] = field(default_factory=dict)
    requer_confirmacao: Optional[bool] = None
    ativo: bool = True


def to_ollama_tool(spec: FerramentaSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.nome,
            "description": spec.descricao,
            "parameters": spec.parametros,
        },
    }


class RegistroFerramentas:
    def __init__(self) -> None:
        self._ferramentas: dict[str, FerramentaSpec] = {}
        self._gatilhos: dict[str, GatilhoRegra] = {}

    def registrar(self, spec: FerramentaSpec, sobrescrever: bool = True) -> None:
        nome = spec.nome.strip()
        if not nome:
            raise ValueError("Nome da ferramenta não pode ser vazio.")
        if not sobrescrever and nome in self._ferramentas:
            raise KeyError(f"Ferramenta já registrada: {nome}")
        self._ferramentas[nome] = spec

        for g in spec.gatilhos:
            chave = g.strip().upper()
            if chave and chave not in self._gatilhos:
                self._gatilhos[chave] = GatilhoRegra(gatilho=chave, ferramenta=nome)

    def get(self, nome: str) -> Optional[FerramentaSpec]:
        return self._ferramentas.get(nome.strip())

    def exigir(self, nome: str) -> FerramentaSpec:
        spec = self.get(nome)
        if spec is None:
            raise KeyError(f"Ferramenta não encontrada: {nome}")
        return spec

    def registrar_gatilho(self, regra: GatilhoRegra) -> None:
        chave = regra.gatilho.strip().upper()
        if regra.ferramenta not in self._ferramentas:
            raise KeyError(
                f"Gatilho '{chave}' aponta para ferramenta inexistente: {regra.ferramenta}"
            )
        self._gatilhos[chave] = GatilhoRegra(
            gatilho=chave,
            ferramenta=regra.ferramenta,
            argumentos_padrao=dict(regra.argumentos_padrao),
            requer_confirmacao=regra.requer_confirmacao,
            ativo=regra.ativo,
        )

    def resolver_gatilho(self, gatilho: str) -> Optional[tuple[FerramentaSpec, GatilhoRegra]]:
        regra = self._gatilhos.get(gatilho.strip().upper())
        if regra is None or not regra.ativo:
            return None
        spec = self._ferramentas.get(regra.ferramenta)
        if spec is None:
            return None
        return spec, regra

    def listar_ollama_tools(self) -> list[dict[str, Any]]:
        return [to_ollama_tool(spec) for spec in self._ferramentas.values()]

    def nomes(self) -> list[str]:
        return sorted(self._ferramentas.keys())