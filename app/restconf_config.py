"""Consulta y cambia la configuración de un IOS-XE por RESTCONF (HTTPS).

Uso:
    python3 -m app.restconf_config get [--loopback 2611]
    python3 -m app.restconf_config set --loopback 2611 --ip 10.26.11.1
    python3 -m app.restconf_config delete --loopback 2611

Variables de entorno: IOSXE_HOST, IOSXE_USERNAME, IOSXE_PASSWORD,
IOSXE_PORT (443 por defecto), IOSXE_VERIFY_SSL.
"""
import argparse
import ipaddress
import json
import os
import sys

import requests

TIMEOUT = 15
HEADERS = {
    "Accept": "application/yang-data+json",
    "Content-Type": "application/yang-data+json",
}
INTERFACES_PATH = "/restconf/data/ietf-interfaces:interfaces"

# Explicación de errores frecuentes, usada para el troubleshooting.
HTTP_HINTS = {
    400: "Petición mal formada: revisar el JSON y el modelo YANG.",
    401: "Credenciales incorrectas: revisar IOSXE_USERNAME/IOSXE_PASSWORD.",
    403: "Usuario sin privilegios suficientes (se necesita privilege 15).",
    404: "Recurso inexistente: revisar la ruta YANG o el nombre de interfaz.",
    405: "Método no permitido en ese recurso.",
    409: "Conflicto: el recurso ya existe o está bloqueado.",
    415: "Content-Type incorrecto: usar application/yang-data+json.",
}


class RestconfError(Exception):
    """Error al usar RESTCONF (guarda el código HTTP si lo hubo)."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def load_config():
    host = os.environ.get("IOSXE_HOST", "")
    username = os.environ.get("IOSXE_USERNAME", "")
    password = os.environ.get("IOSXE_PASSWORD", "")
    missing = [n for n, v in (("IOSXE_HOST", host),
                              ("IOSXE_USERNAME", username),
                              ("IOSXE_PASSWORD", password)) if not v]
    if missing:
        raise RestconfError("Faltan variables de entorno: " + ", ".join(missing))
    port = os.environ.get("IOSXE_PORT", "443")
    return {
        "base_url": "https://{}:{}".format(host, port),
        "auth": (username, password),
        "verify": os.environ.get("IOSXE_VERIFY_SSL", "true").lower() != "false",
    }


def explain_http_error(status):
    hint = HTTP_HINTS.get(status)
    if hint is None and status >= 500:
        hint = "Error interno del dispositivo: reintentar o revisar logs."
    return "HTTP {}: {}".format(status, hint or "respuesta inesperada.")


def validate_params(number, ip, mask):
    """Valida los datos antes de enviarlos al dispositivo."""
    if not 0 <= number <= 2147483647:
        raise RestconfError("Número de loopback fuera de rango.")
    try:
        ipaddress.IPv4Address(ip)
    except ValueError:
        raise RestconfError("IP inválida: {}".format(ip))
    try:
        ipaddress.IPv4Network("0.0.0.0/" + mask)
    except ValueError:
        raise RestconfError("Máscara inválida: {}".format(mask))


def request(config, method, path, payload=None):
    """Hace la petición y traduce los errores a mensajes claros."""
    try:
        response = requests.request(
            method,
            config["base_url"] + path,
            auth=config["auth"],
            headers=HEADERS,
            data=json.dumps(payload) if payload is not None else None,
            verify=config["verify"],
            timeout=TIMEOUT,
        )
    except requests.exceptions.SSLError:
        raise RestconfError("Certificado no válido (usar IOSXE_VERIFY_SSL=false "
                            "solo en laboratorio).")
    except requests.exceptions.Timeout:
        raise RestconfError("Tiempo de espera agotado: revisar VPN e IP.")
    except requests.exceptions.ConnectionError:
        raise RestconfError("No hay conexión: revisar VPN, IP, puerto y "
                            "que 'restconf' esté habilitado.")
    if response.status_code >= 400:
        raise RestconfError(explain_http_error(response.status_code),
                            response.status_code)
    return response


def get_interfaces(config):
    response = request(config, "GET", INTERFACES_PATH)
    return response.json()["ietf-interfaces:interfaces"]["interface"]


def loopback_path(number):
    return INTERFACES_PATH + "/interface=Loopback{}".format(number)


def get_interface(config, number):
    """Devuelve la loopback como diccionario, o None si no existe."""
    try:
        data = request(config, "GET", loopback_path(number)).json()
    except RestconfError as error:
        if error.status == 404:
            return None
        raise
    itf = data.get("ietf-interfaces:interface")
    if isinstance(itf, list):
        itf = itf[0] if itf else None
    return itf


def build_loopback(number, ip, mask, description):
    return {
        "ietf-interfaces:interface": {
            "name": "Loopback{}".format(number),
            "description": description,
            "type": "iana-if-type:softwareLoopback",
            "enabled": True,
            "ietf-ip:ipv4": {"address": [{"ip": ip, "netmask": mask}]},
        }
    }


def set_loopback(config, number, ip, mask, description):
    payload = build_loopback(number, ip, mask, description)
    return request(config, "PUT", loopback_path(number), payload).status_code


def delete_loopback(config, number):
    """Elimina solo una loopback existente. Devuelve False si no existía."""
    itf = get_interface(config, number)
    if itf is None:
        return False
    if "softwareLoopback" not in str(itf.get("type", "")):
        raise RestconfError("Loopback{} no es una loopback: no se elimina."
                            .format(number))
    request(config, "DELETE", loopback_path(number))
    return True


def print_interfaces(interfaces):
    print("{:<22} {:<8} {:<18} {}".format("Interfaz", "Activa", "IPv4", "Descripción"))
    print("-" * 75)
    for itf in interfaces:
        addresses = itf.get("ietf-ip:ipv4", {}).get("address", [])
        ip = addresses[0]["ip"] if addresses else "-"
        print("{:<22} {:<8} {:<18} {}".format(
            itf.get("name", "-"), str(itf.get("enabled", "-")), ip,
            itf.get("description", "-")))


def show_loopback(config, number):
    itf = get_interface(config, number)
    if itf is None:
        print("Loopback{} no existe en el dispositivo.".format(number))
    else:
        print_interfaces([itf])


def main(argv=None):
    parser = argparse.ArgumentParser(description="RESTCONF sobre IOS-XE")
    sub = parser.add_subparsers(dest="action", required=True)
    getp = sub.add_parser("get", help="listar interfaces (o una loopback)")
    getp.add_argument("--loopback", type=int, default=None)
    setp = sub.add_parser("set", help="crear o actualizar una loopback")
    setp.add_argument("--loopback", type=int, default=2611)
    setp.add_argument("--ip", default="10.26.11.1")
    setp.add_argument("--mask", default="255.255.255.0")
    setp.add_argument("--description", default="Configurado por RESTCONF")
    delp = sub.add_parser("delete", help="eliminar una loopback")
    delp.add_argument("--loopback", type=int, default=2611)
    args = parser.parse_args(argv)

    try:
        config = load_config()
        if not config["verify"]:
            print("AVISO: verificación SSL desactivada (solo laboratorio).")
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        if args.action == "get":
            if args.loopback is None:
                print_interfaces(get_interfaces(config))
            else:
                show_loopback(config, args.loopback)
        elif args.action == "set":
            validate_params(args.loopback, args.ip, args.mask)
            print("--- Antes ---")
            show_loopback(config, args.loopback)
            status = set_loopback(config, args.loopback, args.ip,
                                  args.mask, args.description)
            print("Loopback{} aplicada (HTTP {}).".format(args.loopback, status))
            print("--- Después ---")
            show_loopback(config, args.loopback)
        elif args.action == "delete":
            if delete_loopback(config, args.loopback):
                print("Loopback{} eliminada.".format(args.loopback))
            else:
                print("Loopback{} no existía: nada que eliminar."
                      .format(args.loopback))
    except RestconfError as error:
        print("Error:", error)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
