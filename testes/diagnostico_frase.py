"""Diagnostico de UMA frase com varios comandos, etapa por etapa (para rodar no CMD).

    testes\\diagnostico_frase.cmd
    testes\\diagnostico_frase.cmd "abra o youtube e pesquise sobre gatos e abra o vscode"
    testes\\diagnostico_frase.cmd --executar      (abre de verdade; por padrao NADA e aberto)
    testes\\diagnostico_frase.cmd --fake          (sem Ollama: planejador/seletor roteirizados)
    testes\\diagnostico_frase.cmd --negar         (nega confirmacoes)

Mostra, na ordem em que acontece:
  0. AMBIENTE      provider, host, timeout, modelo, Ollama alcancavel?, runtime C++, acoes
  1. INTERPRETADOR texto limpo e plano (origem = planejador_llm ou heuristica_fallback)
  2. PLANEJADOR    prompt enviado, saida bruta do modelo, JSON valido?, tempo
  3. Por passo:    CANDIDATAS -> SELETOR (saida bruta) -> ESCOLHA + ARGS -> EXECUCAO -> RESULTADO
  4. CONSUMO       quem consumiu cada parametro (termo, gatilho, ...)
  5. RESPOSTA      rota da resposta final (deterministica ou LLM) e tempo
  6. RESUMO        linha do tempo + ONDE TRAVOU / FALHOU
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

# Le o .env da raiz SEM sobrescrever variaveis ja definidas (igual ao cromo-term.ps1).
_env = RAIZ / ".env"
if _env.exists():
    for _l in _env.read_text(encoding="utf-8", errors="replace").splitlines():
        _l = _l.strip()
        if not _l or _l.startswith("#") or "=" not in _l:
            continue
        _k, _v = _l.split("=", 1)
        _k, _v = _k.strip(), _v.strip().strip('"').strip("'")
        if _k.upper() != "DATABASE_URL":  # o Python nunca le DATABASE_URL (so o C++)
            os.environ.setdefault(_k, _v)

FRASE_PADRAO = "abra o youtube e pesquise sobre gatos engracados e abra o vscode"
ARGS = [a for a in sys.argv[1:]]
FAKE = "--fake" in ARGS
EXECUTAR = "--executar" in ARGS
NEGAR = "--negar" in ARGS
FRASE = " ".join(a for a in ARGS if not a.startswith("--")).strip() or FRASE_PADRAO

T0 = time.perf_counter()
LINHA_DO_TEMPO: list[tuple[float, str, str]] = []  # (seg, etapa, detalhe)
PROBLEMAS: list[str] = []
CONSUMO: list[tuple[str, str, str, str]] = []  # (parametro, valor, consumido_por, resultado)


def agora() -> float:
    return time.perf_counter() - T0


def titulo(txt: str) -> None:
    print("\n" + "=" * 78)
    print(txt)
    print("=" * 78)


def sub(txt: str) -> None:
    print(f"\n--- {txt}")


def marca(etapa: str, detalhe: str = "") -> None:
    LINHA_DO_TEMPO.append((agora(), etapa, detalhe))


def problema(txt: str) -> None:
    PROBLEMAS.append(txt)
    print(f"  !! PROBLEMA: {txt}")


def cortar(txt: object, n: int = 1500) -> str:
    s = str(txt)
    return s if len(s) <= n else s[:n] + f"... [+{len(s) - n} chars]"


def json_ok(txt: str) -> tuple[bool, str]:
    t = (txt or "").strip()
    if not t:
        return False, "resposta VAZIA"
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        return False, "nao ha objeto JSON na resposta"
    try:
        json.loads(t[a:b + 1])
        return True, "JSON valido"
    except Exception as exc:
        return False, f"JSON invalido: {exc}"


# ---------------------------------------------------------------- 0. AMBIENTE
titulo("0. AMBIENTE")
print(f"frase        : {FRASE!r}")
print(f"modo         : {'FAKE (roteirizado)' if FAKE else 'REAL (LLM configurado)'}"
      f" | acoes {'REAIS' if EXECUTAR else 'SIMULADAS (nada abre)'}"
      f" | confirmacao {'NEGADA' if NEGAR else 'aceita'}")
print(f"pasta        : {RAIZ}")
print(f".env         : {'encontrado' if _env.exists() else 'NAO encontrado em ' + str(_env)}")

from cromo_term.config import settings as _settings  # noqa: E402
from cromo_term.nlp import llm as _llm  # noqa: E402

provedor = _llm._provedor_ativo()
host = _llm._resolver_host()
timeout = getattr(_llm, "OLLAMA_TIMEOUT", None)
modelo = getattr(_llm, "MODELO_OLLAMA", "?")
print(f"LLM_PROVIDER : {provedor}  (env={os.getenv('LLM_PROVIDER')!r})")
print(f"OLLAMA_HOST  : {host}  (env={os.getenv('OLLAMA_HOST')!r}, settings={getattr(_llm, 'OLLAMA_HOST', None)!r})")
print(f"timeout      : {timeout}s  (env OLLAMA_TIMEOUT={os.getenv('OLLAMA_TIMEOUT')!r})")
print(f"modelo       : {modelo}")

ollama_ok = False
if provedor == "ollama":
    try:
        t = time.perf_counter()
        with urllib.request.urlopen(host.rstrip("/") + "/api/tags", timeout=3) as r:
            dados = json.loads(r.read().decode("utf-8"))
        nomes = [m.get("name") for m in dados.get("models", [])]
        ollama_ok = True
        print(f"Ollama       : ALCANCAVEL em {host} ({(time.perf_counter() - t) * 1000:.0f} ms)")
        print(f"modelos      : {nomes}")
        if modelo not in nomes and not any(str(n).split(':')[0] == str(modelo).split(':')[0] for n in nomes):
            problema(f"modelo {modelo!r} NAO esta instalado nesse Ollama (tem: {nomes})")
    except Exception as exc:
        print(f"Ollama       : INALCANCAVEL em {host} -> {type(exc).__name__}: {exc}")
        if not FAKE:
            problema(f"Ollama inalcancavel em {host}. Confira OLLAMA_HOST (o .env usa 11435; o padrao do "
                     f"Ollama e 11434) e se o 'ollama serve' esta rodando nessa porta.")
            if os.getenv("OLLAMA_HOST") is None:
                print("   dica: OLLAMA_HOST nao esta no ambiente deste CMD; usando o padrao das settings.")
else:
    print("Ollama       : (provider != ollama, teste de alcance ignorado)")

from cromo_term.nlp import chat as _chat  # noqa: E402
from cromo_term.nlp import estado as _estado  # noqa: E402
from cromo_term.nlp.runtime import mapa_acoes_db, obter_runtime  # noqa: E402

rt = None
acoes_mapa: dict = {}
if not FAKE:
    try:
        rt = obter_runtime(forcar_tentativa=True)
    except Exception as exc:
        rt = None
        print(f"runtime C++  : EXCECAO {type(exc).__name__}: {exc}")
if rt is not None:
    acoes_mapa = mapa_acoes_db(rt)
    print(f"runtime C++  : OK | acoes do banco: {len(acoes_mapa)}")
else:
    print("runtime C++  : INDISPONIVEL -> a interface mostra 'offline (fallback local)'.")
    print("               Isso e o NUCLEO C++/BANCO, NAO o Ollama. O Ollama e testado acima.")

if not acoes_mapa:
    def _a(g, kw, tipo, alvo):
        return SimpleNamespace(gatilho=g, palavras_chave=kw, tipo_acao=tipo, alvo=alvo,
                               requer_confirmacao=False, ativo=True, permitido_user=True)
    acoes_mapa = {
        "ABRIR YOUTUBE": _a("ABRIR YOUTUBE", ["abrir youtube", "youtube"], "abrir_url", "https://youtube.com"),
        "PESQUISAR NO YOUTUBE": _a("PESQUISAR NO YOUTUBE", ["pesquisar no youtube", "buscar no youtube"],
                                   "abrir_url", "https://www.youtube.com/results?search_query={termo}"),
        "VSCODE": _a("VSCODE", ["vscode", "visual studio code", "code"], "exec_app", "code"),
    }
    print(f"acoes        : usando MAPA LOCAL de demonstracao ({list(acoes_mapa)}) "
          f"porque o banco nao veio (runtime indisponivel).")
else:
    print(f"acoes        : {list(acoes_mapa)[:25]}")
marca("ambiente", f"provider={provedor} host={host} ollama_ok={ollama_ok} runtime={'ok' if rt else 'off'}")

# ---------------------------------------------------------------- instrumentacao
from cromo_term.agente import interpretador_entrada as _interp  # noqa: E402
from cromo_term.agente import laco as _laco  # noqa: E402
from cromo_term.agente import mensagens_agente as _msg  # noqa: E402
from cromo_term.agente.ferramentas import RegistroFerramentas  # noqa: E402

_ETAPA = {"atual": "?"}


def _classificar(system: str, user: str) -> str:
    if "[RESPOSTA_FINAL]" in system:
        return "RESPOSTA_FINAL"
    if system == getattr(_msg, "SYSTEM_SELETOR", None):
        return "SELETOR"
    if system == getattr(_msg, "SYSTEM_REPLANEJADOR", None):
        return "REPLANEJADOR"
    if system in (getattr(_msg, "SYSTEM_PLANEJADOR", None), getattr(_msg, "SYSTEM_PLANEJADOR_PASSOS", None)):
        return "PLANEJADOR"
    if "FATOS_CONHECIDOS" in user and "ASSISTENTE:" in user:
        return "MEMORIA(extrair_fatos)"
    return "LLM(outro)"


def _roteiro_fake(etapa: str, system: str, user: str) -> str:
    if etapa == "PLANEJADOR":
        return json.dumps({"intencoes": [
            {"tipo": "acao_externa", "texto": "abra o youtube", "passos": [{"descricao": "abrir o youtube"}]},
            {"tipo": "acao_externa", "texto": "pesquise sobre gatos engracados",
             "passos": [{"descricao": "pesquisar no youtube", "dados": {"termo": "gatos engracados"}}]},
            {"tipo": "acao_externa", "texto": "abra o vscode", "passos": [{"descricao": "abrir o vscode"}]},
        ]}, ensure_ascii=False)
    if etapa == "SELETOR":
        u = user.lower().split("ferramentas_candidatas")[0]  # so PEDIDO + PASSO_ATUAL
        if "pesquis" in u:
            return json.dumps({"ferramenta": "executar_acao", "gatilho": "PESQUISAR NO YOUTUBE",
                               "args": {"termo": "gatos engracados"}})
        if "vscode" in u or "code" in u:
            return json.dumps({"ferramenta": "executar_acao", "gatilho": "VSCODE", "args": {}})
        return json.dumps({"ferramenta": "executar_acao", "gatilho": "ABRIR YOUTUBE", "args": {}})
    return "Pronto, fiz o que voce pediu."


_base_gerar = None if FAKE else _llm.criar_gerador_texto(temperature=0.1)
CHAMADAS_LLM: list[dict] = []


def gerar_texto(system: str, user: str) -> str:
    etapa = _classificar(system, user)
    _ETAPA["atual"] = etapa
    sub(f"[LLM] chamada #{len(CHAMADAS_LLM) + 1} -> {etapa}  (t={agora():.1f}s)")
    print(f"  prompt: system={len(system)} chars | user={len(user)} chars")
    print("  user enviado ao modelo:\n    " + cortar(user, 900).replace("\n", "\n    "))
    t = time.perf_counter()
    erro = None
    bruto = ""
    try:
        bruto = _roteiro_fake(etapa, system, user) if FAKE else _base_gerar(system, user)
    except Exception as exc:
        erro = exc
    dt = time.perf_counter() - t
    reg = {"etapa": etapa, "segundos": dt, "erro": f"{type(erro).__name__}: {erro}" if erro else None, "bruto": bruto}
    CHAMADAS_LLM.append(reg)
    marca(f"LLM {etapa}", f"{dt:.1f}s" + (f" ERRO {reg['erro']}" if erro else ""))
    if erro is not None:
        print(f"  RESULTADO: EXCECAO apos {dt:.1f}s -> {reg['erro']}")
        nome = type(erro).__name__
        if "Timeout" in nome or "timeout" in str(erro).lower():
            problema(f"{etapa}: TIMEOUT apos {dt:.1f}s (OLLAMA_TIMEOUT={timeout}s). O modelo 3B em CPU precisa "
                     f"de um timeout maior, ex.: OLLAMA_TIMEOUT=180.")
        elif "Connect" in nome or "refused" in str(erro).lower():
            problema(f"{etapa}: sem conexao com o Ollama em {host}.")
        else:
            problema(f"{etapa}: {reg['erro']}")
        raise erro
    print(f"  saida bruta do modelo ({dt:.1f}s, {len(bruto)} chars):\n    " + cortar(bruto, 1500).replace("\n", "\n    "))
    if etapa.startswith("MEMORIA"):
        print("  (chamada EXTRA pos-resposta para extrair fatos: custa tempo no 3B e nao muda a resposta)")
    if etapa in ("PLANEJADOR", "SELETOR", "REPLANEJADOR"):
        ok, motivo = json_ok(bruto)
        print(f"  validacao: {motivo}")
        if not ok:
            problema(f"{etapa}: {motivo}")
    return bruto


# candidatas
_orig_buscar = RegistroFerramentas.buscar_candidatas


def _buscar(self, descricao, limite=8):
    cands = _orig_buscar(self, descricao, limite)
    sub(f"[REGISTRO] buscar_candidatas({descricao!r})")
    if not cands:
        print("  (nenhuma candidata)")
        problema(f"nenhuma ferramenta candidata para o passo {descricao!r}")
    for c in cands:
        print(f"  - {c.get('ferramenta')}/{c.get('gatilho') or '-'}  score={c.get('score', '?')}  "
              f"{cortar(c.get('descricao', ''), 80)}")
    marca("candidatas", f"{descricao!r} -> {[(c.get('ferramenta'), c.get('gatilho')) for c in cands]}")
    return cands


RegistroFerramentas.buscar_candidatas = _buscar

# selecao
_orig_sel = _laco._selecionar_ferramenta


def _sel(registro, passo_abstrato, entrada_usuario, gerar, contexto_recente=None, ferramentas_permitidas=None):
    sub(f"[LACO] selecionar ferramenta para passo abstrato: {cortar(json.dumps(passo_abstrato, ensure_ascii=False, default=str), 400)}")
    print(f"  ferramentas_permitidas (do tipo da intencao): {sorted(ferramentas_permitidas) if ferramentas_permitidas else 'todas'}")
    passo, cands = _orig_sel(registro, passo_abstrato, entrada_usuario, gerar, contexto_recente, ferramentas_permitidas)
    if passo is None:
        print("  ESCOLHA: nenhuma (seletor nao devolveu escolha valida entre as candidatas)")
        problema(f"seletor nao escolheu ferramenta para {passo_abstrato.get('descricao') or passo_abstrato}")
    else:
        extras = {k: v for k, v in passo.items() if k not in ("ferramenta", "gatilho")}
        print(f"  ESCOLHA: ferramenta={passo.get('ferramenta')} gatilho={passo.get('gatilho')} args(achatados)={extras}")
        print("  (o laco so mantem args que existem no catalogo da candidata; o resto e DESCARTADO)")
        CONSUMO.append(("descricao", str(passo_abstrato.get("descricao") or ""), "PLANEJADOR -> buscar_candidatas",
                        f"{len(cands)} candidatas"))
        CONSUMO.append(("gatilho", str(passo.get("gatilho") or passo.get("ferramenta")), "SELETOR (LLM)", "aceito pelo laco"))
        for k, v in extras.items():
            CONSUMO.append((f"args.{k}", str(v), "SELETOR (LLM) -> adaptador", "pendente"))
    marca("selecao", f"{passo_abstrato.get('descricao')!r} -> {None if passo is None else (passo.get('ferramenta'), passo.get('gatilho'))}")
    return passo, cands


_laco._selecionar_ferramenta = _sel

# execucao no laco
_orig_exec = _laco._executar_passo


def _exec(registro, passo, entrada_usuario, confirmar):
    sub(f"[LACO] executar passo: ferramenta={passo.get('ferramenta')} gatilho={passo.get('gatilho')} "
        f"args={ {k: v for k, v in passo.items() if k not in ('ferramenta', 'gatilho', '__meta_intencao')} }")
    t = time.perf_counter()
    r = _orig_exec(registro, passo, entrada_usuario, confirmar)
    dt = time.perf_counter() - t
    res = r[2] if isinstance(r, tuple) and len(r) >= 3 else r
    ok = bool(res.get("ok")) if isinstance(res, dict) else None
    print(f"  RESULTADO ({dt:.1f}s): ok={ok} texto={cortar(res.get('texto') if isinstance(res, dict) else res, 300)}")
    if ok is False:
        problema(f"execucao falhou: {passo.get('gatilho') or passo.get('ferramenta')} -> "
                 f"{cortar(res.get('texto') if isinstance(res, dict) else res, 200)}")
    for i, c in enumerate(CONSUMO):
        if c[3] == "pendente" and c[0].startswith("args."):
            CONSUMO[i] = (c[0], c[1], c[2], f"executado ok={ok}")
    marca("execucao", f"{passo.get('gatilho') or passo.get('ferramenta')} ok={ok} {dt:.1f}s")
    return r


_laco._executar_passo = _exec

# adaptador do gatilho (termo) e executor real/simulado
_orig_termo = _chat._extrair_termo_pesquisa


def _termo(entrada_usuario, args):
    r = _orig_termo(entrada_usuario, args)
    dos_args = any(str(args.get(k) or "").strip() for k in ("termo", "query", "busca", "texto_ia", "alvo"))
    origem = "args do SELETOR (chave termo/query/...)" if dos_args else "REGEX sobre a FRASE INTEIRA do usuario"
    print(f"  [ADAPTADOR] termo de pesquisa extraido: {r!r}  <- {origem}")
    CONSUMO.append(("termo", r, "adaptador chat._extrair_termo_pesquisa", origem))
    if not dos_args:
        print("  !! o seletor NAO passou 'termo'; o adaptador tentou achar na frase inteira.")
        if " e " in f" {r.lower()} " or "vscode" in r.lower():
            problema(f"termo de pesquisa contaminado com outro comando: {r!r} (regex pegou ate o fim da frase)")
    return r


_chat._extrair_termo_pesquisa = _termo

_orig_executor = _chat.executar_acao_tipada


def _executor(tipo_acao, alvo, texto_ia, entrada_usuario, gatilho="", ja_confirmado=False, **kw):
    print(f"  [EXECUTOR] tipo={tipo_acao} alvo={alvo!r} texto_ia={texto_ia!r} gatilho={gatilho} ja_confirmado={ja_confirmado}")
    CONSUMO.append(("alvo", str(alvo), f"executor ({'REAL' if EXECUTAR else 'SIMULADO'})", f"tipo={tipo_acao}"))
    marca("executor", f"{gatilho} {tipo_acao} {alvo}")
    if EXECUTAR and _orig_executor is not None:
        return _orig_executor(tipo_acao, alvo, texto_ia, entrada_usuario, gatilho=gatilho, ja_confirmado=ja_confirmado, **kw)
    return {"ok": True, "texto": f"[SIMULADO] {tipo_acao}: {alvo}"}


_chat.executar_acao_tipada = _executor


def _confirmar(gatilho, alvo, motivo=""):
    print(f"  [CONFIRMACAO] {gatilho} -> {alvo!r}: {'NEGADA' if NEGAR else 'aceita automaticamente'}")
    marca("confirmacao", f"{gatilho} {'negada' if NEGAR else 'aceita'}")
    return not NEGAR


_chat.confirmar_execucao_acao = _confirmar

# ---------------------------------------------------------------- 1/2. INTERPRETADOR + PLANEJADOR
titulo("1/2. INTERPRETADOR + PLANEJADOR")
_estado.historico_sessao = []
t = time.perf_counter()
plano = _interp.interpretar_entrada(FRASE, contexto_recente=[], gerar_texto=gerar_texto)
dt_plano = time.perf_counter() - t
marca("plano pronto", f"origem={plano.origem} {dt_plano:.1f}s")

sub(f"PLANO devolvido ({dt_plano:.1f}s)")
print(f"  origem        : {plano.origem}")
print(f"  resumo        : {plano.resumo!r}")
print(f"  deve_usar_agente: {plano.deve_usar_agente} | requer_resposta: {plano.requer_resposta}")
for it in plano.intencoes:
    print(f"  intencao #{it.indice} tipo={it.tipo} texto={it.texto!r} responder={it.responder} "
          f"depende_de={list(it.depende_de)}")
    print(f"     ferramentas_permitidas={list(it.ferramentas_permitidas)} politica_notas={it.politica_notas}")
    for p in it.passos:
        print(f"     passo: {json.dumps(dict(p), ensure_ascii=False, default=str)}")
        for k, v in dict(p).items():
            CONSUMO.append((f"passo.{k}", cortar(json.dumps(v, ensure_ascii=False, default=str), 80),
                            "PLANEJADOR -> laco/selecionar", "repassado ao seletor"))

if plano.origem != "planejador_llm":
    problema(f"o plano NAO veio do planejador LLM (origem={plano.origem!r}). Foi usado o fallback por "
             f"regras: o LLM falhou/timeout/JSON invalido (veja as chamadas [LLM] acima).")
n_passos = sum(len(i.passos) for i in plano.intencoes)
print(f"  total de passos: {n_passos} (frase tinha 3 comandos esperados: youtube, pesquisa, vscode)")
if n_passos < 3 and FRASE == FRASE_PADRAO:
    problema(f"o planejador devolveu {n_passos} passo(s) para 3 comandos: comandos perdidos/fundidos.")

# ---------------------------------------------------------------- 3. LACO
if not plano.deve_usar_agente:
    titulo("3. LACO")
    print("plano sem passos executaveis -> o chat iria responder direto (conversa), sem agente.")
    problema("nenhum passo executavel no plano; nada foi executado.")
    resposta = "(sem agente)"
else:
    titulo("3. LACO DO AGENTE (candidatas -> seletor -> executor)")
    t = time.perf_counter()
    try:
        resposta = _chat._processar_com_agente(
            FRASE, rt, None, acoes_mapa, gerar_texto=gerar_texto, plano_interpretado=plano,
            on_progresso=lambda ev: print(f"  [progresso] {cortar(ev, 200)}"),
        )
    except Exception as exc:
        import traceback
        traceback.print_exc()
        resposta = f"(EXCECAO no laco: {type(exc).__name__}: {exc})"
        problema(f"excecao no laco: {type(exc).__name__}: {exc}  -> o chat cairia em 'chat direto'")
    marca("laco terminou", f"{time.perf_counter() - t:.1f}s")

# ---------------------------------------------------------------- 4. CONSUMO
titulo("4. QUEM CONSUMIU CADA PARAMETRO")
if not CONSUMO:
    print("(nenhum parametro foi consumido)")
for par, val, quem, res in CONSUMO:
    print(f"  {par:<16} = {cortar(val, 60)!r:<64} consumido por: {quem}  [{res}]")

# ---------------------------------------------------------------- 5. RESPOSTA
titulo("5. RESPOSTA FINAL")
ultima = next((c for c in reversed(CHAMADAS_LLM) if c["etapa"] == "RESPOSTA_FINAL"), None)
print("rota: " + ("LLM ([RESPOSTA_FINAL])" if ultima else "deterministica (sem chamada de LLM)"))
print(resposta)

# ---------------------------------------------------------------- 6. RESUMO
titulo("6. LINHA DO TEMPO E ONDE TRAVOU")
ant = 0.0
for seg, etapa, det in LINHA_DO_TEMPO:
    print(f"  t={seg:7.1f}s  (+{seg - ant:5.1f}s)  {etapa:<16} {cortar(det, 110)}")
    ant = seg
tot_llm = sum(c["segundos"] for c in CHAMADAS_LLM)
print(f"\n  chamadas ao LLM: {len(CHAMADAS_LLM)} | tempo total no LLM: {tot_llm:.1f}s | total: {agora():.1f}s")
lento = max(CHAMADAS_LLM, key=lambda c: c["segundos"], default=None)
if lento:
    print(f"  etapa mais lenta: {lento['etapa']} ({lento['segundos']:.1f}s)")
print()
if PROBLEMAS:
    print(f"  ONDE TRAVOU / FALHOU ({len(PROBLEMAS)}):")
    for i, p in enumerate(PROBLEMAS, 1):
        print(f"   {i}. {p}")
else:
    print("  Nenhum problema detectado neste fluxo.")
sys.exit(1 if PROBLEMAS else 0)
