"""Interface web (Streamlit). Inicie com `investment-assistant-binance-web`."""

from __future__ import annotations

import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
DEFAULT_PORT = "8501"

# Tema visual (idêntico ao .streamlit/config.toml): garante o visual mesmo quando
# a aplicação é iniciada de fora da pasta do projeto. Argumentos vêm antes dos
# extras do usuário, que podem sobrescrever qualquer valor.
THEME_ARGS = [
    "--theme.base", "light",
    "--theme.primaryColor", "#030213",
    "--theme.backgroundColor", "#FFFFFF",
    "--theme.secondaryBackgroundColor", "#F5F5F7",
    "--theme.textColor", "#0A0A0B",
    "--theme.font", "Inter, sans-serif",
    "--theme.headingFont", "Inter, sans-serif",
    "--theme.baseRadius", "0.75rem",
    "--theme.buttonRadius", "0.5rem",
    "--theme.borderColor", "#E7E7EA",
    "--theme.linkColor", "#16A34A",
    "--theme.showWidgetBorder", "true",
]


def _arg_value(args: list[str], name: str) -> str | None:
    for i, arg in enumerate(args):
        if arg == name and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith(name + "="):
            return arg.split("=", 1)[1]
    return None


def _open_browser_when_ready(url: str, timeout: float = 60) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=2):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.5)


def main() -> None:
    """Sobe a interface em http://127.0.0.1:8501 e abre o navegador.

    Só aceita conexões locais (a página permite enviar e apagar documentos) e desliga a
    telemetria do Streamlit. Roda em modo headless para pular a pergunta de e-mail que o
    Streamlit faz na primeira execução; o navegador é aberto por este lançador. Argumentos
    extras são repassados ao `streamlit run` (ex.: `--server.port 8600`). Use `--no-browser`
    para não abrir o navegador.
    """
    try:
        from streamlit.web import cli as stcli
    except ImportError:
        sys.exit('A interface web requer o Streamlit. Instale com: pip install -e ".[web]"')

    extra = sys.argv[1:]
    open_browser = "--no-browser" not in extra
    extra = [a for a in extra if a != "--no-browser"]
    port = _arg_value(extra, "--server.port")
    if port is None:
        port = DEFAULT_PORT
        extra = ["--server.port", port, *extra]
    url = f"http://{HOST}:{port}"
    if open_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    print(f"Interface web: {url}  (Ctrl+C para encerrar)", flush=True)

    app = Path(__file__).with_name("app.py")
    sys.argv = [
        "streamlit", "run", str(app),
        "--server.address", HOST,
        "--server.headless", "true",
        "--server.maxUploadSize", "50",
        "--browser.gatherUsageStats", "false",
        *THEME_ARGS,
        *extra,
    ]
    sys.exit(stcli.main())
