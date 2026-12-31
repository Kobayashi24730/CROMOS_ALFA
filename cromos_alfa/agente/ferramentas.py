import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TypedDict

from cromos_alfa.agente import risco as _risco


class ResultadoFerramenta(TypedDict, total=False):
    ok: bool                  #? obrigatório no retorno real
    texto: str                #? obrigatório no retorno real (vai para o LLM / log)
    dados: dict[str, Any]     


HandlerFerramenta = Callable[[dict[str, Any], str], ResultadoFerramenta]
ConfirmadorCallback = Callable[[str, dict[str, Any], bool], bool]


@dataclass(frozen=True)
class FerramentaSpec:
    nome: str
    descricao: str
    parametros: dict[str, Any]
    handler: HandlerFerramenta
    requer_confirmacao_padrao: bool = False
    gatilhos: tuple[str, ...] = ()
    risco: str = "leitura"  #? leitura | escrita_sandbox | executa | externo (ver risco.py)


@dataclass
class FerramentaRuntime:
    spec: FerramentaSpec
    descricao: str
    parametros: dict[str, Any]
    requer_confirmacao: bool
    ativo: bool = True
    risco: str = "leitura"

    @property
    def nome(self) -> str:
        return self.spec.nome

    @property
    def handler(self) -> HandlerFerramenta:
        return self.spec.handler

    def to_ollama_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.spec.nome,
                "description": self.descricao,
                "parameters": self.parametros,
            },
        }

_PREFIXOS_FALHA_TEXTO = ("erro", "cancelado", "falha")

@dataclass(frozen=True)
class GatilhoRegra:
    gatilho: str
    ferramenta: str
    argumentos_padrao: dict[str, Any] = field(default_factory=dict)
    requer_confirmacao: Optional[bool] = None
    ativo: bool = True
    descricao: str = ""         #? texto do banco (palavras-chave) que alimenta a busca de candidatas
    aceita_termo: bool = False  #? True quando a acao usa {termo} (pesquisas)


def _args_resumo(parametros: dict[str, Any]) -> dict[str, str]:
    #? {"titulo*": "Titulo da nota", "conteudo*": "..."}  (* = obrigatorio).
    #? O seletor PRECISA ver os nomes dos argumentos; sem isso ele inventa ("termo").
    props = (parametros or {}).get("properties") or {}
    obrig = set((parametros or {}).get("required") or [])
    resumo: dict[str, str] = {}
    for nome, info in props.items():
        ajuda = str(info.get("description") or "") if isinstance(info, dict) else ""
        resumo[f"{nome}{'*' if nome in obrig else ''}"] = ajuda[:70]
    return resumo


def _sem_acento(texto: str) -> str:
    import unicodedata

    base = unicodedata.normalize("NFD", str(texto or "").lower())
    return "".join(c for c in base if unicodedata.category(c) != "Mn")


def normalizar_resultado(retorno: Any) -> ResultadoFerramenta:
    #? Garante o contrato {'ok': bool, 'texto': str} mesmo em handlers legados.
    if not isinstance(retorno, dict):
        if retorno is None:
            return {"ok": False, "texto": "Falha sem detalhe."}
        
        texto = str(retorno).strip()
        if isinstance(retorno, str):
            minuscula = texto.lower()
            ok = bool(minuscula) and not minuscula.startswith(_PREFIXOS_FALHA_TEXTO)
        else:
            ok = bool(retorno)

        return {
            "ok": ok,
            "texto": texto or ("Executado com sucesso." if ok else "Falha sem detalhe."),
        }

    ok = bool(retorno.get("ok", False))
    texto = retorno.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        erro = retorno.get("erro")
        if isinstance(erro, str) and erro.strip():
            texto = erro.strip()
        elif "conteudo" in retorno:
            texto = str(retorno["conteudo"])
        else:
            texto = "Executado com sucesso." if ok else "Falha na execução da ferramenta."

    normalizado: ResultadoFerramenta = {"ok": ok, "texto": texto}
    dados_existentes = retorno.get("dados")
    extras = {k: v for k, v in retorno.items() if k not in ("ok", "texto", "dados")}
    if isinstance(dados_existentes, dict):
        dados = dict(dados_existentes)
        dados.update(extras)
        normalizado["dados"] = dados
    elif dados_existentes is not None:
        normalizado["dados"] = {"valor": dados_existentes, **extras}
    elif extras:
        normalizado["dados"] = extras
    return normalizado


def to_ollama_tool(spec: FerramentaSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": spec.nome,
            "description": spec.descricao,
            "parameters": spec.parametros,
        },
    }

def _validar_parametros_schema(
    parametros: Any,
    fallback: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(parametros, dict):
        return fallback
    if parametros.get("type") != "object" or not isinstance(parametros.get("properties"), dict):
        return fallback
    return parametros


class RegistroFerramentas:
    def __init__(self) -> None:
        self._runtimes: dict[str, FerramentaRuntime] = {}
        self._gatilhos: dict[str, GatilhoRegra] = {}
        self.origem_padrao: str = "local"  #? "remoto" num registro usado por canal remoto
        self.auditor: Optional[Callable[[dict[str, Any]], None]] = None

    def elevar_risco(self, nome: str, nivel: str) -> None:
        #? Só sobe: nada rebaixa o risco declarado no código.
        rt = self._runtimes.get(nome.strip())
        if rt is not None:
            rt.risco = _risco.nivel_maximo(rt.risco, nivel)

    def registrar(self, spec: FerramentaSpec, sobrescrever: bool = True) -> None:
        nome = spec.nome.strip()
        if not nome:
            raise ValueError("Nome da ferramenta não pode ser vazio.")
        if not sobrescrever and nome in self._runtimes:
            raise KeyError(f"Ferramenta já registrada: {nome}")

        self._runtimes[nome] = FerramentaRuntime(
            spec=spec,
            descricao=spec.descricao,
            parametros=dict(spec.parametros),
            requer_confirmacao=spec.requer_confirmacao_padrao,
            ativo=True,
            risco=_risco.normalizar_nivel(spec.risco),
        )

        for g in spec.gatilhos:
            chave = g.strip().upper()
            if chave and chave not in self._gatilhos:
                self._gatilhos[chave] = GatilhoRegra(gatilho=chave, ferramenta=nome)

    def get_runtime(self, nome: str) -> Optional[FerramentaRuntime]:
        return self._runtimes.get(nome.strip())

    def get(self, nome: str) -> Optional[FerramentaSpec]:
        rt = self.get_runtime(nome)
        return rt.spec if rt is not None else None

    def exigir(self, nome: str) -> FerramentaSpec:
        spec = self.get(nome)
        if spec is None:
            raise KeyError(f"Ferramenta não encontrada: {nome}")
        return spec

    def registrar_gatilho(self, regra: GatilhoRegra) -> None:
        chave = regra.gatilho.strip().upper()
        if regra.ferramenta not in self._runtimes:
            raise KeyError(
                f"Gatilho '{chave}' aponta para ferramenta inexistente: {regra.ferramenta}"
            )
        self._gatilhos[chave] = GatilhoRegra(
            gatilho=chave,
            ferramenta=regra.ferramenta,
            argumentos_padrao=dict(regra.argumentos_padrao),
            requer_confirmacao=regra.requer_confirmacao,
            ativo=regra.ativo,
            descricao=regra.descricao,
            aceita_termo=regra.aceita_termo,
        )

    def resolver_gatilho(self, gatilho: str) -> Optional[tuple[FerramentaRuntime, GatilhoRegra]]:
        regra = self._gatilhos.get(gatilho.strip().upper())
        if regra is None or not regra.ativo:
            return None
        rt = self._runtimes.get(regra.ferramenta)
        if rt is None or not rt.ativo:
            return None
        return rt, regra

    def aplicar_config_banco(self, linhas: list[dict[str, Any]]) -> dict[str, list[str]]:
        #? Aplica apenas metadata do banco em ferramentas já registradas em Python.
        aplicadas: list[str] = []
        ignoradas: list[str] = []

        for linha in linhas:
            nome = str(linha.get("nome", "")).strip()
            rt = self._runtimes.get(nome)
            if rt is None:
                if nome:
                    ignoradas.append(nome)
                continue

            descricao = linha.get("descricao")
            if isinstance(descricao, str) and descricao.strip():
                rt.descricao = descricao.strip()

            rt.parametros = _validar_parametros_schema(
                linha.get("parametros_json"),
                fallback=rt.spec.parametros,
            )

            if linha.get("requer_confirmacao") is not None:
                rt.requer_confirmacao = rt.spec.requer_confirmacao_padrao or bool(linha["requer_confirmacao"])

            if linha.get("risco"):
                rt.risco = _risco.nivel_maximo(rt.risco, linha["risco"])  #? banco só eleva

            if linha.get("ativo") is not None:
                rt.ativo = bool(linha["ativo"])

            aplicadas.append(nome)

        return {"aplicadas": aplicadas, "ignoradas": ignoradas}

    def listar_ollama_tools(self) -> list[dict[str, Any]]:
        return [rt.to_ollama_tool() for rt in self._runtimes.values() if rt.ativo]

    def nomes(self) -> list[str]:
        return sorted(self._runtimes.keys())

    def gatilhos_ativos(self) -> list[str]:
        return sorted(k for k, v in self._gatilhos.items() if v.ativo)

    def buscar_candidatas(self, descricao_passo: str, limite: int = 8) -> list[dict[str, Any]]:
        #? Etapa 2 do fluxo: a partir da descricao ABSTRATA do passo (sem o
        #? modelo conhecer ferramentas), devolve as candidatas provaveis:
        #? ferramentas Python (ler_nota, salvar_nota...) e gatilhos do banco
        #? via executar_acao. O seletor escolhe a melhor somente entre estas.
        #? Permissões e tipo de intenção já foram definidos pelo Intent Engine.
        #? Aqui fazemos apenas a busca lexical de ferramentas compatíveis.
        consulta = _sem_acento(descricao_passo or "")
        tokens = [t for t in re.findall(r"[a-z0-9]+", consulta) if len(t) >= 3]

        def _score(texto: str) -> int:
            #? igual ou mesmo radical de 4 letras (abre/abrir, lembra/lembrete...)
            alvo = [w for w in re.findall(r"[a-z0-9]+", _sem_acento(texto or "")) if len(w) >= 3]
            total = 0
            for tok in set(tokens):
                if any(tok == w or (len(tok) >= 4 and len(w) >= 4 and tok[:4] == w[:4]) for w in alvo):
                    total += 1
            return total

        # A política e as permissões vêm do PlanoInterpretado. O registro não
        # reclassifica a descrição: apenas encontra ferramentas/gatilhos candidatos.
        candidatas: list[tuple[int, dict[str, Any]]] = []
        for rt in self._runtimes.values():
            if not rt.ativo or rt.nome == "executar_acao":
                continue
            pontos = _score(f"{rt.nome} {rt.descricao}")
            candidatas.append((pontos, {
                "ferramenta": rt.nome,
                "gatilho": None,
                "descricao": rt.descricao,
                "args": _args_resumo(rt.parametros),
            }))

        for chave, regra in self._gatilhos.items():
            if not regra.ativo:
                continue
            pontos = 2 * _score(chave.replace("_", " ")) + _score(regra.descricao)
            candidatas.append((pontos, {
                "ferramenta": regra.ferramenta,
                "gatilho": chave,
                "descricao": (chave.replace("_", " ").lower()
                              + (f" ({regra.descricao})" if regra.descricao else "")),
                "args": {"termo*": "o que pesquisar"} if regra.aceita_termo else {},
            }))

        candidatas.sort(key=lambda item: -item[0])
        #? Sem pontuacao = sem relacao com o passo: nao entra na lista (antes a lista
        #? era "completada" com acoes aleatorias, e o replan chegou a abrir o Google).
        return [c for pontos, c in candidatas if pontos > 0][:limite]

    def executar(
        self,
        nome: str,
        args: dict[str, Any],
        entrada_usuario: str,
        confirmar: Optional[ConfirmadorCallback] = None,
        requer_confirmacao_override: Optional[bool] = None,
        origem: Optional[str] = None,
    ) -> ResultadoFerramenta:
        origem_ef = (origem or self.origem_padrao or "local").strip().lower()
        resultado = self._executar_interno(
            nome, args, entrada_usuario, confirmar, requer_confirmacao_override, origem_ef
        )
        if self.auditor is not None:
            rt = self.get_runtime(nome)
            try:
                self.auditor(_risco.montar_evento(
                    nome, rt.risco if rt else "desconhecido", origem_ef, args, resultado
                ))
            except Exception:
                pass  #? auditoria nunca derruba a execução
        return resultado

    def _executar_interno(
        self,
        nome: str,
        args: dict[str, Any],
        entrada_usuario: str,
        confirmar: Optional[ConfirmadorCallback],
        requer_confirmacao_override: Optional[bool],
        origem: str,
    ) -> ResultadoFerramenta:
        rt = self.get_runtime(nome)
        if rt is None:
            return {"ok": False, "texto": f"Ferramenta desconhecida: {nome}"}
        if not rt.ativo:
            return {"ok": False, "texto": f"Ferramenta desativada: {rt.nome}"}
        if not _risco.permitido_para_origem(rt.risco, origem):
            return {
                "ok": False,
                "texto": f"'{rt.nome}' (risco {rt.risco}) não pode ser disparada por canal remoto.",
            }

        exige_conf = (
            rt.requer_confirmacao
            if requer_confirmacao_override is None
            else requer_confirmacao_override
        )
        #? Risco 'externo' confirma SEMPRE: nem override, nem banco, nem modelo desligam.
        if _risco.exige_confirmacao_sempre(rt.risco):
            exige_conf = True

        try:
            if args is None:
                args_limpos: dict[str, Any] = {}
            elif isinstance(args, dict):
                args_limpos = dict(args)
            elif isinstance(args, str):
                decodificado = json.loads(args)
                if not isinstance(decodificado, dict):
                    return {
                        "ok": False,
                        "texto": f"Argumentos inválidos para '{rt.nome}': esperado objeto JSON.",
                    }
                args_limpos = decodificado
            else:
                args_limpos = dict(*args)

            #? Dados obrigatorios faltando: erro claro ANTES de pedir confirmacao ou executar.
            faltando = [
                k for k in (rt.parametros.get("required") or [])
                if args_limpos.get(k) is None or args_limpos.get(k) == ""
            ]
            if faltando:
                return {
                    "ok": False,
                    "texto": f"Faltam dados para '{rt.nome}': {', '.join(faltando)}.",
                }

            if exige_conf:
                if confirmar is None or not confirmar(rt.nome, args_limpos, True):
                    return {"ok": False, "texto": f"'{rt.nome}' cancelada: confirmação necessária."}

            bruto = rt.handler(args_limpos, entrada_usuario)
        except Exception as exc:
            return {"ok": False, "texto": f"Erro em '{rt.nome}': {exc}"}

        return normalizar_resultado(bruto)

    def executar_gatilho(
        self,
        gatilho: str,
        args: Optional[dict[str, Any]],
        entrada_usuario: str,
        confirmar: Optional[ConfirmadorCallback] = None,
        origem: Optional[str] = None,
    ) -> ResultadoFerramenta:
        resolvido = self.resolver_gatilho(gatilho)
        if resolvido is None:
            return {"ok": False, "texto": f"Gatilho inativo ou inexistente: {gatilho}"}

        rt, regra = resolvido
        args_mesclados = {**regra.argumentos_padrao, **(args or {})}
        exige_conf = rt.requer_confirmacao or bool(regra.requer_confirmacao)

        return self.executar(
            nome=rt.nome,
            args=args_mesclados,
            entrada_usuario=entrada_usuario,
            confirmar=confirmar,
            requer_confirmacao_override=exige_conf,
            origem=origem,
        )
