"""Genera un reporte JSON del cambio de una Loopback (estado antes y después).

Uso:
    python3 -m app.change_report --loopback 2611 --ip 10.26.11.1

Usa las mismas variables de entorno que app.restconf_config.
El reporte se guarda en reports/ y no contiene credenciales.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app import restconf_config as rc

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"


def snapshot(config, number):
    """Estado actual de la loopback: {'existe': bool, 'interfaz': dict|None}."""
    try:
        data = rc.request(config, "GET", rc.loopback_path(number)).json()
    except rc.RestconfError as error:
        if error.status == 404:
            return {"existe": False, "interfaz": None}
        raise
    itf = data.get("ietf-interfaces:interface")
    if isinstance(itf, list):
        itf = itf[0] if itf else None
    return {"existe": itf is not None, "interfaz": itf}


def summarize_result(antes, despues):
    if not antes["existe"]:
        return "creada"
    if antes["interfaz"] == despues["interfaz"]:
        return "sin cambios"
    return "actualizada"


def build_report(base_url, params, antes, despues, status):
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "generado_en": ahora,
        "dispositivo": base_url,
        "protocolo": "RESTCONF",
        "parametros": params,
        "http_status": status,
        "antes": antes,
        "despues": despues,
        "resultado": summarize_result(antes, despues),
    }


def write_report(report, directory=REPORTS_DIR):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    marca = report["generado_en"].replace("-", "").replace(":", "")
    nombre = "cambio_loopback{}_{}.json".format(
        report["parametros"]["loopback"], marca)
    path = directory / nombre
    texto = json.dumps(report, indent=2, ensure_ascii=False)
    path.write_text(texto + "\n", encoding="utf-8")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Reporte de cambio RESTCONF")
    parser.add_argument("--loopback", type=int, default=2611)
    parser.add_argument("--ip", default="10.26.11.1")
    parser.add_argument("--mask", default="255.255.255.0")
    parser.add_argument("--description", default="Configurado por RESTCONF")
    args = parser.parse_args(argv)
    try:
        config = rc.load_config()
        if not config["verify"]:
            print("AVISO: verificación SSL desactivada (solo laboratorio).")
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        rc.validate_params(args.loopback, args.ip, args.mask)
        antes = snapshot(config, args.loopback)
        status = rc.set_loopback(config, args.loopback, args.ip,
                                 args.mask, args.description)
        despues = snapshot(config, args.loopback)
        params = {"loopback": args.loopback, "ip": args.ip,
                  "mask": args.mask, "description": args.description}
        report = build_report(config["base_url"], params, antes, despues,
                              status)
        path = write_report(report)
    except (rc.RestconfError, OSError) as error:
        print("Error:", error)
        return 1
    print("Reporte generado: reports/" + path.name)
    print("Resultado:", report["resultado"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
