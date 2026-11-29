"""Consulta y cambia la configuración de un IOS-XE por NETCONF (SSH, 830).

Uso:
    python3 -m app.netconf_config get [--loopback 2611]
    python3 -m app.netconf_config set --loopback 2611 --ip 10.26.11.1
    python3 -m app.netconf_config delete --loopback 2611

Variables de entorno: IOSXE_HOST, IOSXE_USERNAME, IOSXE_PASSWORD,
IOSXE_NETCONF_PORT (830 por defecto), IOSXE_HOSTKEY_VERIFY (false en lab).
"""
import argparse
import ipaddress
import os
import sys
import xml.etree.ElementTree as ET
from xml.dom import minidom
from xml.sax.saxutils import escape

from ncclient import manager
from ncclient.operations import RPCError
from ncclient.transport.errors import AuthenticationError, TransportError

NS_IF = "urn:ietf:params:xml:ns:yang:ietf-interfaces"
NS_IP = "urn:ietf:params:xml:ns:yang:ietf-ip"
NS_TYPE = "urn:ietf:params:xml:ns:yang:iana-if-type"
NS_NC = "urn:ietf:params:xml:ns:netconf:base:1.0"
NS = {"if": NS_IF, "ip": NS_IP}


class NetconfError(Exception):
    """Error al usar NETCONF."""


def load_config():
    host = os.environ.get("IOSXE_HOST", "")
    username = os.environ.get("IOSXE_USERNAME", "")
    password = os.environ.get("IOSXE_PASSWORD", "")
    missing = [n for n, v in (("IOSXE_HOST", host),
                              ("IOSXE_USERNAME", username),
                              ("IOSXE_PASSWORD", password)) if not v]
    if missing:
        raise NetconfError("Faltan variables de entorno: "
                           + ", ".join(missing))
    verify = os.environ.get("IOSXE_HOSTKEY_VERIFY", "false").lower() == "true"
    return {
        "host": host,
        "port": int(os.environ.get("IOSXE_NETCONF_PORT", "830")),
        "username": username,
        "password": password,
        "hostkey_verify": verify,
    }


def validate_params(number, ip, mask):
    """Valida los datos antes de enviarlos al dispositivo."""
    if not 0 <= number <= 2147483647:
        raise NetconfError("Número de loopback fuera de rango.")
    try:
        ipaddress.IPv4Address(ip)
    except ValueError:
        raise NetconfError("IP inválida: {}".format(ip))
    try:
        ipaddress.IPv4Network("0.0.0.0/" + mask)
    except ValueError:
        raise NetconfError("Máscara inválida: {}".format(mask))


def connect(config):
    return manager.connect(
        host=config["host"],
        port=config["port"],
        username=config["username"],
        password=config["password"],
        hostkey_verify=config["hostkey_verify"],
        allow_agent=False,
        look_for_keys=False,
        timeout=30,
        device_params={"name": "iosxe"},
    )


def filter_xml(number=None):
    """Filtro subtree: una loopback por nombre, o todas las interfaces."""
    if number is None:
        inner = "<interface/>"
    else:
        inner = "<interface><name>Loopback{}</name></interface>".format(
            number)
    return '<interfaces xmlns="{}">{}</interfaces>'.format(NS_IF, inner)


def build_loopback(number, ip, mask, description):
    return (
        '<config xmlns="{nc}"><interfaces xmlns="{itf}">'
        '<interface xmlns:nc="{nc}" nc:operation="replace">'
        "<name>Loopback{n}</name>"
        "<description>{d}</description>"
        '<type xmlns:ianaift="{t}">ianaift:softwareLoopback</type>'
        "<enabled>true</enabled>"
        '<ipv4 xmlns="{ipns}"><address><ip>{ip}</ip>'
        "<netmask>{m}</netmask></address></ipv4>"
        "</interface></interfaces></config>"
    ).format(nc=NS_NC, itf=NS_IF, t=NS_TYPE, ipns=NS_IP, n=number,
             d=escape(description), ip=ip, m=mask)


def build_delete(number):
    return (
        '<config xmlns="{nc}"><interfaces xmlns="{itf}">'
        '<interface xmlns:nc="{nc}" nc:operation="remove">'
        "<name>Loopback{n}</name></interface></interfaces></config>"
    ).format(nc=NS_NC, itf=NS_IF, n=number)


def pretty(xml_text):
    texto = minidom.parseString(xml_text).toprettyxml(indent="  ")
    return "\n".join(linea for linea in texto.splitlines() if linea.strip())


def parse_interfaces(xml_text):
    """Extrae nombre, descripción, estado e IP de la respuesta XML."""
    if isinstance(xml_text, str):
        xml_text = xml_text.encode("utf-8")
    root = ET.fromstring(xml_text)
    result = []
    for itf in root.iter("{%s}interface" % NS["if"]):
        ip_node = itf.find("ip:ipv4/ip:address/ip:ip", NS)
        result.append({
            "name": itf.findtext("if:name", "-", NS),
            "description": itf.findtext("if:description", "-", NS),
            "enabled": itf.findtext("if:enabled", "-", NS),
            "ip": ip_node.text if ip_node is not None else "-",
        })
    return result


def print_interfaces(interfaces):
    print("{:<22} {:<8} {:<18} {}".format(
        "Interfaz", "Activa", "IPv4", "Descripción"))
    print("-" * 75)
    for itf in interfaces:
        print("{:<22} {:<8} {:<18} {}".format(
            itf["name"], itf["enabled"], itf["ip"], itf["description"]))


def get_interfaces_xml(session, number=None):
    """Devuelve el XML filtrado, o None si la loopback no existe."""
    reply = session.get_config(source="running",
                               filter=("subtree", filter_xml(number)))
    data = reply.data_xml
    if number is not None:
        if "<name>Loopback{}</name>".format(number) not in data:
            return None
    return pretty(data)


def show_loopback(session, number, table=False):
    xml_text = get_interfaces_xml(session, number)
    if xml_text is None:
        print("Loopback{} no existe en el dispositivo.".format(number))
    elif table:
        print_interfaces(parse_interfaces(xml_text))
    else:
        print(xml_text)


def edit(session, config_xml):
    """edit-config sobre running con bloqueo y validación previa."""
    with session.locked("running"):
        print("lock running: OK")
        reply = session.edit_config(target="running", config=config_xml,
                                    test_option="test-then-set")
    print("unlock running: OK")
    return reply


def main(argv=None):
    parser = argparse.ArgumentParser(description="NETCONF sobre IOS-XE")
    sub = parser.add_subparsers(dest="action", required=True)
    getp = sub.add_parser("get", help="get-config con filtro subtree")
    getp.add_argument("--loopback", type=int, default=None)
    getp.add_argument("--tabla", action="store_true",
                      help="mostrar tabla en vez de XML")
    setp = sub.add_parser("set", help="crear o actualizar una loopback")
    setp.add_argument("--loopback", type=int, default=2611)
    setp.add_argument("--ip", default="10.26.11.1")
    setp.add_argument("--mask", default="255.255.255.0")
    setp.add_argument("--description", default="Configurado por NETCONF")
    delp = sub.add_parser("delete", help="eliminar una loopback")
    delp.add_argument("--loopback", type=int, default=2611)
    args = parser.parse_args(argv)

    try:
        config = load_config()
        if not config["hostkey_verify"]:
            print("AVISO: verificación de host key desactivada "
                  "(solo laboratorio).")
        if args.action == "set":
            validate_params(args.loopback, args.ip, args.mask)
        with connect(config) as session:
            if args.action == "get":
                if args.loopback is None:
                    xml_text = get_interfaces_xml(session)
                    if args.tabla:
                        print_interfaces(parse_interfaces(xml_text))
                    else:
                        print(xml_text)
                else:
                    show_loopback(session, args.loopback, args.tabla)
            elif args.action == "set":
                print("--- Antes ---")
                show_loopback(session, args.loopback)
                reply = edit(session, build_loopback(
                    args.loopback, args.ip, args.mask, args.description))
                print("Respuesta del dispositivo:")
                print(pretty(reply.xml))
                print("Loopback{} aplicada.".format(args.loopback))
                print("--- Después ---")
                show_loopback(session, args.loopback)
            elif args.action == "delete":
                if get_interfaces_xml(session, args.loopback) is None:
                    print("Loopback{} no existía: nada que eliminar."
                          .format(args.loopback))
                else:
                    edit(session, build_delete(args.loopback))
                    print("Loopback{} eliminada.".format(args.loopback))
    except NetconfError as error:
        print("Error:", error)
        return 1
    except AuthenticationError:
        print("Error: credenciales incorrectas "
              "(revisar IOSXE_USERNAME/IOSXE_PASSWORD).")
        return 1
    except RPCError as error:
        print("Error: el dispositivo rechazó la operación:", error)
        return 1
    except (TransportError, OSError):
        print("Error: no hay conexión NETCONF (revisar host, puerto 830 "
              "y que netconf-yang esté habilitado).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
