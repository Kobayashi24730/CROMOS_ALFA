from __future__ import annotations

import ctypes
import os
import re
import unicodedata
from ctypes import wintypes
from typing import Any, Optional


#? API DO WINDOWS
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

EnumWindows = user32.EnumWindows
EnumWindows.argtypes = [
    ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
    wintypes.LPARAM,
]
EnumWindows.restype = wintypes.BOOL

IsWindowVisible = user32.IsWindowVisible
IsWindowVisible.argtypes = [wintypes.HWND]
IsWindowVisible.restype = wintypes.BOOL

IsIconic = user32.IsIconic
IsIconic.argtypes = [wintypes.HWND]
IsIconic.restype = wintypes.BOOL

GetWindowTextLengthW = user32.GetWindowTextLengthW
GetWindowTextLengthW.argtypes = [wintypes.HWND]
GetWindowTextLengthW.restype = ctypes.c_int

GetWindowTextW = user32.GetWindowTextW
GetWindowTextW.argtypes = [
    wintypes.HWND,
    wintypes.LPWSTR,
    ctypes.c_int,
]
GetWindowTextW.restype = ctypes.c_int

GetWindowThreadProcessId = user32.GetWindowThreadProcessId
GetWindowThreadProcessId.argtypes = [
    wintypes.HWND,
    ctypes.POINTER(wintypes.DWORD),
]
GetWindowThreadProcessId.restype = wintypes.DWORD

GetForegroundWindow = user32.GetForegroundWindow
GetForegroundWindow.restype = wintypes.HWND

ShowWindow = user32.ShowWindow
ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
ShowWindow.restype = wintypes.BOOL

BringWindowToTop = user32.BringWindowToTop
BringWindowToTop.argtypes = [wintypes.HWND]
BringWindowToTop.restype = wintypes.BOOL

SetForegroundWindow = user32.SetForegroundWindow
SetForegroundWindow.argtypes = [wintypes.HWND]
SetForegroundWindow.restype = wintypes.BOOL

OpenProcess = kernel32.OpenProcess
OpenProcess.argtypes = [
    wintypes.DWORD,
    wintypes.BOOL,
    wintypes.DWORD,
]
OpenProcess.restype = wintypes.HANDLE

QueryFullProcessImageNameW = kernel32.QueryFullProcessImageNameW
QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
QueryFullProcessImageNameW.restype = wintypes.BOOL

CloseHandle = kernel32.CloseHandle
CloseHandle.argtypes = [wintypes.HANDLE]
CloseHandle.restype = wintypes.BOOL


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_RESTORE = 9
_ALIASES_APLICATIVOS = {
    "vscode": "code.exe",
    "code": "code.exe",
    "visualstudiocode": "code.exe",
    "opera": "opera.exe",
    "operagx": "opera.exe",
}


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(
        caractere
        for caractere in texto
        if not unicodedata.combining(caractere)
    )
    texto = texto.lower()
    return re.sub(r"\s+", " ", texto).strip()


def _obter_executavel(pid: int) -> Optional[str]:
    processo = OpenProcess(
        PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        pid,
    )

    if not processo:
        return None

    try:
        buffer = ctypes.create_unicode_buffer(32768)
        tamanho = wintypes.DWORD(len(buffer))

        sucesso = QueryFullProcessImageNameW(
            processo,
            0,
            buffer,
            ctypes.byref(tamanho),
        )

        return buffer.value if sucesso else None

    finally:
        CloseHandle(processo)

def listar_janelas() -> list[dict[str, Any]]:
    #? Lista as janelas visíveis com título, PID e executável.

    janelas: list[dict[str, Any]] = []
    janela_ativa = GetForegroundWindow()

    CALLBACK = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HWND,
        wintypes.LPARAM,
    )

    def callback(hwnd: int, _: int) -> bool:
        if not IsWindowVisible(hwnd):
            return True

        tamanho = GetWindowTextLengthW(hwnd)

        if tamanho <= 0:
            return True

        titulo_buffer = ctypes.create_unicode_buffer(tamanho + 1)

        GetWindowTextW(
            hwnd,
            titulo_buffer,
            tamanho + 1,
        )

        titulo = titulo_buffer.value.strip()

        if not titulo:
            return True

        pid = wintypes.DWORD()

        GetWindowThreadProcessId(
            hwnd,
            ctypes.byref(pid),
        )

        executavel = _obter_executavel(pid.value)

        janelas.append({
            "hwnd": int(hwnd),
            "pid": int(pid.value),
            "titulo": titulo,
            "executavel": executavel,
            "nome_executavel": (
                os.path.basename(executavel).lower()
                if executavel else None
            ),
            "minimizada": bool(IsIconic(hwnd)),
            "ativa": int(hwnd) == int(janela_ativa or 0),
        })

        return True

    callback_ref = CALLBACK(callback)
    sucesso = EnumWindows(callback_ref, 0)

    if not sucesso:
        erro = ctypes.get_last_error()
        if erro:
            raise ctypes.WinError(erro)

    return janelas

def localizar_janela(
    aplicativo: Optional[str] = None,
    contexto: Optional[str] = None,
    janelas: Optional[list[dict[str, Any]]] = None,
) -> Optional[dict[str, Any]]:
    """
    Procura uma janela por aplicativo e contexto.

    Com contexto, exige correspond?ncia no t?tulo.
    Sem contexto, prioriza a janela ativa.
    """

    if janelas is None:
        janelas = listar_janelas()

    app_normalizado = _normalizar(aplicativo or "")
    contexto_normalizado = _normalizar(contexto or "")

    executavel_esperado = _ALIASES_APLICATIVOS.get(
        re.sub(r"[\s_-]+", "", app_normalizado)
    )

    if aplicativo and not executavel_esperado:
        nome = os.path.basename(aplicativo).lower()
        executavel_esperado = (
            nome if nome.endswith(".exe") else f"{nome}.exe"
        )

    candidatas = []

    for janela in janelas:
        if executavel_esperado:
            if janela.get("nome_executavel") != executavel_esperado:
                continue

        titulo = _normalizar(janela.get("titulo", ""))

        if contexto_normalizado and contexto_normalizado not in titulo:
            continue

        candidatas.append(janela)

    if not candidatas:
        return None

    candidatas.sort(
        key=lambda janela: bool(janela.get("ativa")),
        reverse=True,
    )

    return candidatas[0]


def ativar_janela(hwnd: int) -> bool:
    #? Restaura uma janela minimizada e solicita sua ativação.

    if not hwnd:
        return False

    handle = wintypes.HWND(hwnd)

    ctypes.set_last_error(0)

    if IsIconic(handle):
        ShowWindow(handle, SW_RESTORE)

    BringWindowToTop(handle)
    sucesso = bool(SetForegroundWindow(handle))

    return sucesso


def localizar_e_ativar(
    aplicativo: Optional[str] = None,
    contexto: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    #? Localiza uma janela e solicita sua ativação e retorna os dados da janela e o resultado da ativação.

    janela = localizar_janela(
        aplicativo=aplicativo,
        contexto=contexto,
    )

    if janela is None:
        return None

    resultado = dict(janela)
    resultado["ativada"] = ativar_janela(janela["hwnd"])

    return resultado