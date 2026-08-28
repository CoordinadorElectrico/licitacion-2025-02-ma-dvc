"""Bootstrap UTF-8 estricto y diagnóstico portable del runtime."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import asdict, dataclass
from typing import Any, TextIO

from ..domain.errors import RuntimeEncodingError

UTF8 = "utf-8"
REPLACEMENT_CHARACTER = "\ufffd"


@dataclass(frozen=True, slots=True)
class RuntimeEncodingReport:
    """Estado observable de la política UTF-8 del proceso actual."""

    utf8_mode: int
    stdin_encoding: str | None
    stdin_errors: str | None
    stdout_encoding: str | None
    stdout_errors: str | None
    stderr_encoding: str | None
    stderr_errors: str | None
    console_input_code_page: int | None
    console_output_code_page: int | None

    @property
    def passed(self) -> bool:
        output_encodings = (self.stdout_encoding, self.stderr_encoding)
        output_errors = (self.stdout_errors, self.stderr_errors)
        return all(_is_utf8(value) for value in output_encodings if value is not None) and all(
            value in {None, "strict"} for value in output_errors
        )

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["status"] = "PASS" if self.passed else "FAIL"
        return payload


def _is_utf8(value: str | None) -> bool:
    if value is None:
        return False
    return value.casefold().replace("_", "-") in {"utf-8", "utf8"}


def _stream_value(stream: TextIO | None, attribute: str) -> str | None:
    if stream is None:
        return None
    value = getattr(stream, attribute, None)
    return str(value) if value is not None else None


def _reconfigure_stream(stream: TextIO | None, *, input_stream: bool) -> None:
    if stream is None:
        return
    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return
    options: dict[str, Any] = {
        "encoding": UTF8,
        "errors": "strict",
    }
    if not input_stream:
        options.update({"line_buffering": True, "write_through": True})
    try:
        reconfigure(**options)
    except (AttributeError, ValueError, OSError) as exc:
        raise RuntimeEncodingError(
            "No fue posible configurar UTF-8 estricto en la consola actual.",
            observed=f"{type(exc).__name__}: {exc}",
            expected="stdin/stdout/stderr UTF-8 con errors=strict",
            action=(
                "Ejecute la aplicación desde CMD o desde el launcher oficial y evite "
                "redirecciones hacia consolas que no admitan UTF-8."
            ),
        ) from exc


def _windows_console_code_pages() -> tuple[int | None, int | None]:
    if os.name != "nt":
        return None, None
    windll: Any | None = vars(ctypes).get("windll")
    if windll is None:
        return None, None
    kernel32 = windll.kernel32
    input_cp = int(kernel32.GetConsoleCP())
    output_cp = int(kernel32.GetConsoleOutputCP())
    return input_cp or None, output_cp or None


def runtime_encoding_report() -> RuntimeEncodingReport:
    """Obtiene el diagnóstico sin modificar el proceso."""

    input_cp, output_cp = _windows_console_code_pages()
    return RuntimeEncodingReport(
        utf8_mode=int(getattr(sys.flags, "utf8_mode", 0)),
        stdin_encoding=_stream_value(sys.stdin, "encoding"),
        stdin_errors=_stream_value(sys.stdin, "errors"),
        stdout_encoding=_stream_value(sys.stdout, "encoding"),
        stdout_errors=_stream_value(sys.stdout, "errors"),
        stderr_encoding=_stream_value(sys.stderr, "encoding"),
        stderr_errors=_stream_value(sys.stderr, "errors"),
        console_input_code_page=input_cp,
        console_output_code_page=output_cp,
    )


def bootstrap_runtime_encoding() -> RuntimeEncodingReport:
    """Inicializa UTF-8 estricto para el proceso y todos sus hijos.

    Es idempotente y no depende de ``chcp`` ni de variables definidas por el
    operador. Las variables se establecen para los procesos hijos; los streams
    del proceso actual se reconfiguran explícitamente.
    """

    os.environ["PYTHONUTF8"] = "1"
    os.environ["PYTHONIOENCODING"] = "utf-8:strict"
    _reconfigure_stream(sys.stdin, input_stream=True)
    _reconfigure_stream(sys.stdout, input_stream=False)
    _reconfigure_stream(sys.stderr, input_stream=False)
    report = runtime_encoding_report()
    if not report.passed:
        raise RuntimeEncodingError(
            "El runtime no quedó configurado en UTF-8 estricto.",
            observed=str(report.to_dict()),
            expected="stdout/stderr UTF-8 con errors=strict",
            action="Inicie la aplicación mediante el entry point ma-dvc o el launcher oficial.",
        )
    return report


def utf8_child_environment(base: dict[str, str] | None = None) -> dict[str, str]:
    """Construye un entorno completo y seguro para procesos hijos."""

    environment = dict(os.environ if base is None else base)
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8:strict"
    environment.setdefault("LC_ALL", "C.UTF-8")
    environment.setdefault("LANG", "C.UTF-8")
    if os.name == "nt":
        for key in ("SystemRoot", "WINDIR", "COMSPEC"):
            inherited = os.environ.get(key)
            if inherited and key not in environment:
                environment[key] = inherited
    return environment


def ensure_text_integrity(value: object, *, source: str) -> str:
    """Rechaza el carácter de reemplazo Unicode en texto productivo."""

    text = str(value)
    if REPLACEMENT_CHARACTER in text:
        raise RuntimeEncodingError(
            "Se detectó un carácter de reemplazo Unicode en datos productivos.",
            observed=f"source={source!r}; value={text!r}",
            expected="texto decodificado sin U+FFFD",
            action=(
                "Revise el encoding declarado del archivo fuente y regenere el artefacto; "
                "no continúe con datos ya reemplazados."
            ),
        )
    return text


def decode_utf8_strict(data: bytes, *, source: str) -> str:
    """Decodifica bytes UTF-8 sin reemplazo y entrega diagnóstico accionable."""

    try:
        text = data.decode(UTF8, errors="strict")
    except UnicodeDecodeError as exc:
        fragment = data[max(0, exc.start - 8) : exc.end + 8].hex(" ")
        raise RuntimeEncodingError(
            "Un proceso o archivo produjo bytes que no son UTF-8 válido.",
            observed=(f"source={source!r}; offset={exc.start}; bytes={fragment or '<vacío>'}"),
            expected="salida UTF-8 estricta",
            action=(
                "Corrija el emisor o su encoding declarado. Consulte el log raw preservado "
                "si la falla proviene de un proceso hijo."
            ),
        ) from exc
    return ensure_text_integrity(text, source=source)


__all__ = [
    "REPLACEMENT_CHARACTER",
    "UTF8",
    "RuntimeEncodingReport",
    "bootstrap_runtime_encoding",
    "decode_utf8_strict",
    "ensure_text_integrity",
    "runtime_encoding_report",
    "utf8_child_environment",
]
