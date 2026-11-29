"""Consulta de sitios y dispositivos en Catalyst Center.

Variables de entorno: DNAC_URL, DNAC_USERNAME, DNAC_PASSWORD, DNAC_VERIFY_SSL
"""
import os
import sys

import requests
import urllib3

TIMEOUT = 15


def config():
    faltan = [v for v in ("DNAC_URL", "DNAC_USERNAME", "DNAC_PASSWORD")
              if not os.environ.get(v)]
    if faltan:
        raise RuntimeError("Faltan variables de entorno: " + ", ".join(faltan))
    verificar = os.environ.get("DNAC_VERIFY_SSL", "true").lower() == "true"
    if not verificar:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print("AVISO: verificacion SSL desactivada (solo laboratorio).")
    return os.environ["DNAC_URL"].rstrip("/"), verificar


def token(base, verificar):
    r = requests.post(base + "/dna/system/api/v1/auth/token",
                      auth=(os.environ["DNAC_USERNAME"], os.environ["DNAC_PASSWORD"]),
                      verify=verificar, timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError("Autenticacion fallida (HTTP %s)" % r.status_code)
    return r.json()["Token"]


def get(base, verificar, tk, ruta):
    r = requests.get(base + ruta, headers={"X-Auth-Token": tk},
                     verify=verificar, timeout=TIMEOUT)
    if r.status_code != 200:
        raise RuntimeError("%s respondio HTTP %s" % (ruta, r.status_code))
    return r.json().get("response", [])


def main():
    try:
        base, verificar = config()
        tk = token(base, verificar)
        sitios = get(base, verificar, tk, "/dna/intent/api/v1/site")
        dispositivos = get(base, verificar, tk, "/dna/intent/api/v1/network-device")
        print("Sitios encontrados:", len(sitios))
        for s in sitios[:8]:
            print("  -", s.get("siteNameHierarchy") or s.get("name"))
        print("Dispositivos de red:", len(dispositivos))
        for d in dispositivos[:8]:
            datos = (d.get("hostname"), d.get("platformId"),
                     d.get("softwareVersion"))
            print("  - %s | %s | %s" % datos)
    except (RuntimeError, requests.RequestException) as err:
        print("Error:", err)
        sys.exit(1)


if __name__ == "__main__":
    main()
