"""Envía un archivo (reporte) como adjunto a una sala de Webex.

Uso:
    python3 -m app.webex_attach reports/inventory.json
    python3 -m app.webex_attach reports/inventory.json --text "Mi mensaje"

Variables de entorno: WEBEX_TOKEN, WEBEX_ROOM_ID.
"""
import argparse
import mimetypes
import sys
from pathlib import Path

import requests

from app.webex_notify import API_URL, TIMEOUT, WebexError, load_config

MAX_BYTES = 100 * 1024 * 1024  # límite de Webex por archivo

ERRORS = {
    401: "HTTP 401: token inválido o vencido.",
    404: "HTTP 404: la sala no existe o el bot no es miembro.",
    429: "HTTP 429: demasiadas peticiones, esperar Retry-After.",
}


def send_file(config, path, text):
    """Sube el archivo a la sala y devuelve el id del mensaje."""
    path = Path(path)
    if not path.is_file():
        raise WebexError("No existe el archivo: {}".format(path))
    if path.stat().st_size > MAX_BYTES:
        raise WebexError("El archivo supera el límite de 100 MB.")
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    try:
        with path.open("rb") as handle:
            response = requests.post(
                API_URL,
                headers={"Authorization": "Bearer " + config["token"]},
                data={"roomId": config["room_id"], "markdown": text},
                files={"files": (path.name, handle, mime)},
                timeout=TIMEOUT,
            )
    except requests.exceptions.RequestException as exc:
        raise WebexError("No se pudo conectar con Webex: "
                         + exc.__class__.__name__)
    if response.status_code >= 400:
        raise WebexError(ERRORS.get(
            response.status_code,
            "HTTP {}: archivo rechazado.".format(response.status_code)))
    return response.json().get("id")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Adjuntar reporte a Webex")
    parser.add_argument("file", help="ruta del archivo a enviar")
    parser.add_argument("--text", default=None, help="mensaje que acompaña")
    args = parser.parse_args(argv)
    text = args.text or "**Reporte adjunto:** {}".format(Path(args.file).name)
    try:
        config = load_config()
        send_file(config, args.file, text)
    except (WebexError, OSError) as error:
        print("Error:", error)
        return 1
    print("Archivo enviado a Webex:", Path(args.file).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
