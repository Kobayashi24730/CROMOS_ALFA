"""Mostra, frase por frase, TUDO que o fluxo do agente faz: o que cada etapa recebe,
o que o modelo devolve, as candidatas, a ferramenta chamada com seus argumentos e o resultado.

Uso (PowerShell, na raiz do projeto):
    & $PenvPy -X utf8 testes\\diagnostico_fluxo.py                     # as 2 frases padrao, modelo real
    & $PenvPy -X utf8 testes\\diagnostico_fluxo.py --frase "abre o youtube"
    & $PenvPy -X utf8 testes\\diagnostico_fluxo.py --fake              # sem modelo (so testa a fiacao)
    & $PenvPy -X utf8 testes\\diagnostico_fluxo.py --sem-banco         # nao consulta o Supabase
    & $PenvPy -X utf8 testes\\diagnostico_fluxo.py --gravar            # notas gravadas em data\\notas de verdade

Por padrao NADA e executado de verdade: acoes do PC sao so impressas e as notas vao
para uma pasta temporaria.
"""
from __future__ import annotations

import argparse
import inspect
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

FRASES_PADRAO = ["Me lembre de lavar meu sapato amanhã", "estou estudando c++ agora"]

CIANO, AMARELO, VERDE, VERMELHO, CINZA, RESET = (
    "\x1b[96m", "\x1b[93m", "\x1b[92m", "\x1b[91m", "\x1b[90m", "\x1b[0m")


def titulo(txt: str) -> None:
    print(f"\n{CIANO}{'=' * 100}\n{txt}\n{'=' * 100}{RESET}")


def secao(txt: str, cor: str = AMARELO) -> None:
    print(f"\n{cor}--- {txt} ---{RESET}")


def bonito(obj: Any) -> str:
    try:
        return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
    except Exception:
        return repr(obj)


def etapa_do_system(system: str) -> str:
    s = (system or "").lower()
    if "seletor" in s:
        return "SELETOR (escolhe a ferramenta entre as candidatas)"
    if "correção" in s or "correcao" in s:
        return "REPLANEJADOR (corrige passo que falhou)"
    if "extrai fatos" in s or "fatos duráveis" in s:
        return "EXTRATOR DE FATOS (memoria de longo prazo)"
    if "planejador" in s:
        return "PLANEJADOR (destrincha o pedido em passos)"
    return "RESPOSTA FINAL / TEXTO LIVRE"


def montar_gerador(fake: bool, verboso: bool):
    contador = {"n": 0}

    def real_ou_fake():
        if fake:
            return _gerador_falso()
        from cromos_alfa.nlp.llm import criar_gerador_texto
        return criar_gerador_texto(temperature=0.1)

    base = real_ou_fake()

    def gerar(system: str, prompt: str) -> str:
        contador["n"] += 1
        n = contador["n"]
        secao(f"CHAMADA AO MODELO #{n}: {etapa_do_system(system)}")
        if verboso:
            print(f"{CINZA}[system]\n{system.strip()}{RESET}")
        else:
            print(f"{CINZA}[system] {len(system)} caracteres (use --verboso para ver){RESET}")
        print("[o que o modelo RECEBE (prompt do usuario)]")
        print(prompt)
        ini = time.time()
        saida = base(system, prompt)
        print(f"\n[o que o modelo DEVOLVEU] ({time.time() - ini:.1f}s)")
        print(saida)
        return saida

    gerar.contador = contador  # type: ignore[attr-defined]
    return gerar


def _gerador_falso():
    #? Respostas roteirizadas: so para testar a fiacao sem esperar o modelo.
    def g(system: str, prompt: str) -> str:
        s = system.lower()
        pedido = prompt.split("PEDIDO:")[-1].split("\n")[0].lower()  # ignora CONVERSA_RECENTE
        if "seletor" in s:
            if "lembre" in pedido or "lavar" in pedido:
                return '{"ferramenta": "salvar_nota", "gatilho": null, "args": {"titulo": "Lembretes", "conteudo": "- lavar o sapato amanhã"}}'
            return '{"ferramenta": null}'
        if "planejador" in s:
            if "lembre" in pedido:
                return '{"passos": [{"descricao": "guardar um lembrete: lavar o sapato amanhã", "titulo": "Lembretes", "conteudo": "- lavar o sapato amanhã"}]}'
            return '{"passos": []}'
        return "(resposta livre simulada)"
    return g


def montar_registro_diagnostico(sem_banco: bool, gravar: bool, pasta_tmp: Path):
    from cromos_alfa.agente.notas import specs_notas
    from cromos_alfa.agente.registro_padrao import montar_registro

    acoes_mapa: dict[str, Any] = {}
    rt = None
    if not sem_banco:
        try:
            from cromos_alfa.nlp.runtime import mapa_acoes_db, obter_runtime
            rt = obter_runtime()
            acoes_mapa = mapa_acoes_db(rt)
        except Exception as exc:
            print(f"{VERMELHO}Banco indisponivel ({exc}); usando acoes de exemplo.{RESET}")
    if not acoes_mapa:
        acoes_mapa = {
            "ABRIR YOUTUBE": {"gatilho": "ABRIR YOUTUBE", "permitido_user": True, "alvo": "https://youtube.com",
                              "palavras_chave": ["youtube", "videos"]},
            "PESQUISAR YOUTUBE": {"gatilho": "PESQUISAR YOUTUBE", "permitido_user": True,
                                  "alvo": "https://youtube.com/results?search_query={termo}",
                                  "palavras_chave": ["youtube", "pesquisar", "buscar"]},
            "PESQUISAR GOOGLE": {"gatilho": "PESQUISAR GOOGLE", "permitido_user": True,
                                 "alvo": "https://google.com/search?q={termo}",
                                 "palavras_chave": ["google", "pesquisar", "buscar"]},
        }

    def acao_simulada(gatilho: str, args: dict, entrada: str) -> dict:
        print(f"{VERDE}   [SIMULADO] acao do PC NAO executada: gatilho={gatilho} args={args}{RESET}")
        return {"ok": True, "texto": f"(simulado) acao {gatilho} {args}"}

    def memoria_simulada(tipo: str, chave: str, fato: str, importancia: int) -> None:
        print(f"{VERDE}   [SIMULADO] memoria NAO salva: {tipo}/{chave}: {fato} ({importancia}){RESET}")

    registro = montar_registro(acoes_mapa, executar_acao_tipada=acao_simulada,
                               salvar_memoria_banco=memoria_simulada)
    if not gravar:  # notas em pasta temporaria
        for spec in specs_notas(pasta=pasta_tmp):
            registro.registrar(spec)
    return registro, rt


def instrumentar(registro) -> None:
    #? Imprime candidatas e cada chamada de ferramenta (nome, argumentos, resultado).
    if hasattr(registro, "buscar_candidatas"):
        orig_busca = registro.buscar_candidatas

        def busca(descricao: str, *a: Any, **k: Any):
            res = orig_busca(descricao, *a, **k)
            secao(f"BUSCA DE CANDIDATAS para o passo: {descricao!r}", AMARELO)
            if not res:
                print("(nenhuma candidata)")
            for c in res:
                print(f"  - ferramenta={c.get('ferramenta')}  gatilho={c.get('gatilho')}")
            return res

        registro.buscar_candidatas = busca  # type: ignore[method-assign]

    orig_exec = registro.executar

    def executar(nome: str, args: dict, entrada_usuario: str, *a: Any, **k: Any):
        secao(f"FERRAMENTA CHAMADA: {nome}", VERDE)
        print("argumentos:", bonito(args))
        res = orig_exec(nome, args, entrada_usuario, *a, **k)
        print("resultado:", bonito(res))
        return res

    registro.executar = executar  # type: ignore[method-assign]


def rodar_frase(frase: str, args: argparse.Namespace, pasta_tmp: Path, historico: list[dict]) -> None:
    from cromos_alfa.agente.laco import rodar_laco_agente
    from cromos_alfa.agente.notas import titulos_notas

    titulo(f"FRASE: {frase}")
    registro, rt = montar_registro_diagnostico(args.sem_banco, args.gravar, pasta_tmp)
    instrumentar(registro)
    gerar = montar_gerador(args.fake, args.verboso)

    def confirmar(nome: str, a: dict, _exige: bool) -> bool:
        print(f"{AMARELO}   [CONFIRMACAO pedida para {nome} {a}] -> negada no diagnostico{RESET}")
        return False

    params = inspect.signature(rodar_laco_agente).parameters
    kwargs: dict[str, Any] = dict(
        entrada_usuario=frase, registro=registro, gerar_texto=gerar,
        titulos_notas=titulos_notas(pasta_tmp if not args.gravar else None), confirmar=confirmar,
    )
    if "contexto_recente" in params:
        kwargs["contexto_recente"] = historico
    if "delegar_conversa" in params:
        kwargs["delegar_conversa"] = True
    else:
        print(f"{CINZA}(esta versao do laco nao tem delegar_conversa; sem passos ele mesmo responde){RESET}")

    ini = time.time()
    out = rodar_laco_agente(**kwargs)
    total = time.time() - ini

    titulo(f"RESULTADO PARA: {frase}")
    print(f"chamadas ao modelo : {gerar.contador['n']}   tempo total: {total:.1f}s")  # type: ignore[attr-defined]
    print(f"selecoes           : {getattr(out, 'selecoes', '?')}")
    print(f"replans            : {out.replans}")
    print(f"sem_passos (conversa): {getattr(out, 'sem_passos', 'n/a')}")
    print(f"abortado_por_erro  : {out.abortado_por_erro}")
    print("passos executados  :")
    for p in out.passos_executados:
        print(f"  - rodada {p.get('rodada')}: {p.get('ferramenta')} {bonito(p.get('args'))} -> ok={ (p.get('resultado') or {}).get('ok')}")
    if not out.passos_executados:
        print("  (nenhum)")
    if getattr(out, "sem_passos", False):
        print(f"\n{AMARELO}Nenhuma acao: no app essa frase iria para o CHAT NORMAL (persona + memorias).{RESET}")
        mostrar_chat(frase, args)
    else:
        print(f"\nRESPOSTA AO USUARIO:\n{out.resposta}")
    historico.append({"role": "user", "content": frase})
    historico.append({"role": "assistant", "content": out.resposta or "(chat)"})


def mostrar_chat(frase: str, args: argparse.Namespace) -> None:
    try:
        from cromos_alfa.nlp.prompt import system_prompt
        sp = system_prompt(["(memorias do usuario viriam aqui)"], acoes=[])
        secao("SYSTEM PROMPT que o chat normal usaria", AMARELO)
        print(sp)
        if args.fake:
            return
        from cromos_alfa.nlp.llm import consultar_llm
        secao("RESPOSTA DO CHAT NORMAL", AMARELO)
        print(consultar_llm([{"role": "system", "content": sp}, {"role": "user", "content": frase}]))
    except Exception as exc:
        print(f"{VERMELHO}Nao consegui montar o chat: {exc}{RESET}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Diagnostico do fluxo do agente")
    ap.add_argument("--frase", action="append", help="frase para testar (pode repetir)")
    ap.add_argument("--fake", action="store_true", help="sem modelo: respostas roteirizadas")
    ap.add_argument("--sem-banco", action="store_true", help="nao consulta o Supabase")
    ap.add_argument("--gravar", action="store_true", help="grava notas de verdade em data/notas")
    ap.add_argument("--verboso", action="store_true", help="mostra tambem os prompts de sistema")
    args = ap.parse_args()

    frases = args.frase or FRASES_PADRAO
    historico: list[dict] = []
    with tempfile.TemporaryDirectory() as td:
        for frase in frases:
            rodar_frase(frase, args, Path(td), historico)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
