import json

from app import change_report

ANTES_NO = {"existe": False, "interfaz": None}
DESPUES = {"existe": True, "interfaz": {"name": "Loopback5"}}


def test_result_is_created_when_interface_did_not_exist():
    assert change_report.summarize_result(ANTES_NO, DESPUES) == "creada"


def test_result_is_unchanged_when_state_is_equal():
    assert change_report.summarize_result(DESPUES, DESPUES) == "sin cambios"


def test_result_is_updated_when_state_differs():
    antes = {"existe": True, "interfaz": {"name": "Loopback5", "enabled": False}}
    assert change_report.summarize_result(antes, DESPUES) == "actualizada"


def test_write_report_creates_valid_json_without_credentials(tmp_path):
    params = {"loopback": 5, "ip": "10.5.5.5"}
    report = change_report.build_report("https://host:443", params,
                                        ANTES_NO, DESPUES, 201)
    path = change_report.write_report(report, tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["resultado"] == "creada"
    assert data["antes"]["existe"] is False
    assert "password" not in path.read_text(encoding="utf-8").lower()
