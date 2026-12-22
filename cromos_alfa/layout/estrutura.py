from typing import Any, Optional
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
import sys
from pathlib import Path

_raiz = Path(__file__).resolve().parents[2]
_modules = _raiz / "modules"
if _modules.is_dir() and str(_modules) not in sys.path:
    sys.path.insert(0, str(_modules))

from cromos_bridge import carregar_modulo_cromos  # noqa: E402

cromos_core = carregar_modulo_cromos(_raiz)
console = Console()

def _obter_status_nucleo(runtime: Optional[Any]) -> None:
    if runtime is None:
        try:
            from cromos_alfa.nlp.chat import obter_runtime
            runtime = obter_runtime()
        except Exception:
            runtime = None
    if runtime is None:
        return "offline (fallback local)"

    try:
        status_db = getattr(runtime, "status_db", None)
        if callable(status_db):
            status = status_db()
            if isinstance(status, dict):
                return ", ".join(f"{k}={v}" for k, v in status.items()) if status else "online"
            if status:
                return str(status)
        return "online"
    except Exception as exc:
        return f"indisponível ({exc})"

def render_layout_cromos(runtime: Optional[Any]) -> None:
    console.clear()
    status_cpp = _obter_status_nucleo(runtime)

    bloco_esq = (
        "[bold white]Olá! bem vindo.[/bold white]\n\n"
        "[bold #4cc2ff]  ▄▀▄  [/bold #4cc2ff]\n"
        "[bold #4cc2ff]  █▀█  [/bold #4cc2ff]\n\n"
        "[dim]CROMOS[/dim]\n"
    )

    bloco_dir = (
        "[bold #4cc2ff]Tipos de gettings para atualizar.[/bold #4cc2ff]\n"
        "Digite [bold white]/cromos[/bold white] para atualizar o painel\n\n"
        "[bold #4cc2ff]Core status[/bold #4cc2ff]\n"
        f"• Núcleo: {status_cpp}\n"
        "• Digite [bold white]/sair[/bold white] para encerrar"
    )

    topo = Panel(
        Columns([bloco_esq, bloco_dir], equal=True, expand=True),
        title="[bold #4cc2ff] CROMOS_ALFA [/bold #4cc2ff]",
        title_align="left",
        border_style="#4cc2ff",
        padding=(0, 1),
    )

    tabela = Table(
        title="Módulos e Estado",
        title_style="bold white",
        border_style="grey37",
        expand=True,
    )
    tabela.add_column("Módulo", style="bold white", no_wrap=True)
    tabela.add_column("Papel", style="white")

    tabela.add_row("/cromos", "Renderização do painel no terminal")

    console.print(topo)
    console.print()
    console.print(tabela)