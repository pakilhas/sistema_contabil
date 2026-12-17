from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Auditoria, RegimeCampo, RegimeEnum
from tests.conftest import auth_headers


def test_healthcheck(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_cnpj_unico_e_busca_empresa(client, admin_user):
    headers = auth_headers(admin_user)
    payload = {
        "codigo": "001",
        "razao_social": "Alpha Comércio Ltda",
        "cnpj": "12345678000190",
        "regime": "simples_nacional",
        "municipio": "Florianópolis",
    }
    r1 = client.post("/api/v1/empresas", json=payload, headers=headers)
    assert r1.status_code == 201
    assert r1.json()["cnpj"] == "12.345.678/0001-90"

    # CNPJ duplicado deve retornar 409
    r2 = client.post("/api/v1/empresas", json=payload, headers=headers)
    assert r2.status_code == 409

    # Busca e filtro por regime
    r3 = client.get("/api/v1/empresas?q=Alpha&regime=simples_nacional", headers=headers)
    assert r3.status_code == 200
    data = r3.json()
    assert data["total"] == 1
    assert data["counts_by_regime"]["simples_nacional"] == 1


def test_competencia_fechamento_e_reabertura_somente_admin(
    client, db_session: Session, admin_user, operador_user
):
    admin_h = auth_headers(admin_user)
    op_h = auth_headers(operador_user)

    emp = client.post(
        "/api/v1/empresas",
        json={
            "razao_social": "Beta Serviços Ltda",
            "cnpj": "98765432000110",
            "regime": "lucro_presumido",
        },
        headers=admin_h,
    ).json()
    emp_id = emp["id"]

    # Operador salva competência 12/2026
    r_save = client.put(
        f"/api/v1/empresas/{emp_id}/competencias",
        json={"mes": 12, "ano": 2026, "dados_especificos": {"das": "OK", "irrf": None}},
        headers=op_h,
    )
    assert r_save.status_code == 200
    assert r_save.json()["status"] == "aberta"

    # Operador fecha competência
    r_close = client.post(f"/api/v1/empresas/{emp_id}/competencias/2026/12/fechar", headers=op_h)
    assert r_close.status_code == 200
    assert r_close.json()["status"] == "fechada"

    # Edição bloqueada quando fechada
    r_edit = client.put(
        f"/api/v1/empresas/{emp_id}/competencias",
        json={"mes": 12, "ano": 2026, "dados_especificos": {"das": "ALTERADO"}},
        headers=admin_h,
    )
    assert r_edit.status_code == 409

    # Operador não pode reabrir
    r_reopen_op = client.post(f"/api/v1/empresas/{emp_id}/competencias/2026/12/reabrir", headers=op_h)
    assert r_reopen_op.status_code == 403

    # Admin pode reabrir
    r_reopen_adm = client.post(
        f"/api/v1/empresas/{emp_id}/competencias/2026/12/reabrir", headers=admin_h
    )
    assert r_reopen_adm.status_code == 200
    assert r_reopen_adm.json()["status"] == "aberta"

    # Auditoria deve registrar ações
    auds = db_session.scalars(select(Auditoria)).all()
    assert len(auds) >= 4


def test_campo_customizado_dinamico_e_obrigatorio(client, db_session: Session, admin_user):
    headers = auth_headers(admin_user)
    r_campo = client.post(
        "/api/v1/regimes-campos",
        json={
            "regime": "mei",
            "grupo": "IMPOSTOS",
            "chave": "faturamento_anual",
            "label": "Faturamento Anual",
            "tipo": "moeda",
            "obrigatorio": True,
            "ordem": 1,
        },
        headers=headers,
    )
    assert r_campo.status_code == 201
    assert db_session.scalar(select(RegimeCampo).where(RegimeCampo.regime == RegimeEnum.MEI)) is not None

    emp = client.post(
        "/api/v1/empresas",
        json={"razao_social": "João MEI", "cnpj": "11222333000144", "regime": "mei"},
        headers=headers,
    ).json()

    # Sem campo obrigatório deve falhar com 422
    r_fail = client.put(
        f"/api/v1/empresas/{emp['id']}/competencias",
        json={"mes": 11, "ano": 2026, "dados_especificos": {}},
        headers=headers,
    )
    assert r_fail.status_code == 422

    # Com campo obrigatório preenchido deve funcionar
    r_ok = client.put(
        f"/api/v1/empresas/{emp['id']}/competencias",
        json={"mes": 11, "ano": 2026, "dados_especificos": {"faturamento_anual": "50000"}},
        headers=headers,
    )
    assert r_ok.status_code == 200
