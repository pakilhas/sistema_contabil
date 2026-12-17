from datetime import date
from pathlib import Path
import uuid
import openpyxl

from backend.core.security import hash_password
from backend.models import PerfilUsuarioEnum, Usuario
from backend.services.excel_service import parse_sheet_columns
from backend.services.notification_service import enviar_email_notificacao
from backend.services.prazo_service import calcular_datas_prazo
from tests.conftest import auth_headers


def test_cadastros_base_e_carteira_operacional(client, db_session, admin_user):
    admin_h = auth_headers(admin_user)

    # 1. Criar Contabilidade e dois Responsáveis Operacionais
    c1 = client.post(
        "/api/v1/contabilidades",
        json={"nome": "2C Contabilidade", "cnpj": "11.111.111/0001-11", "responsavel": "Carlos"},
        headers=admin_h,
    )
    assert c1.status_code == 201
    cont_id = c1.json()["id"]

    r1 = client.post("/api/v1/responsaveis", json={"nome": "Maria Operacional"}, headers=admin_h)
    r2 = client.post("/api/v1/responsaveis", json={"nome": "João Operacional"}, headers=admin_h)
    assert r1.status_code == 201 and r2.status_code == 201
    resp_maria_id = r1.json()["id"]
    resp_joao_id = r2.json()["id"]

    # 2. Criar usuário operacional vinculado à Maria
    op_maria = Usuario(
        nome="Maria",
        email="maria@terceirize.com",
        senha_hash=hash_password("123456"),
        perfil=PerfilUsuarioEnum.OPERADOR,
        responsavel_id=uuid.UUID(resp_maria_id),
        ativo=True,
    )
    db_session.add(op_maria)
    db_session.commit()
    db_session.refresh(op_maria)
    # Recarrega com UUID real
    from sqlalchemy import select
    op_maria = db_session.scalar(select(Usuario).where(Usuario.email == "maria@terceirize.com"))
    maria_h = auth_headers(op_maria)

    # 3. Cadastrar 2 empresas (1 para Maria, 1 para João), com IE e obrigação desativada
    e_maria = client.post(
        "/api/v1/empresas",
        json={
            "razao_social": "Cliente Maria Ltda",
            "cnpj": "10.000.000/0001-10",
            "regime": "simples_nacional",
            "contabilidade_id": cont_id,
            "responsavel_id": resp_maria_id,
            "possui_ie": "Sim",
            "inscricao_estadual": "255.123.456",
            "obrigacoes_desativadas": ["funrural"],
        },
        headers=admin_h,
    )
    assert e_maria.status_code == 201
    assert e_maria.json()["inscricao_estadual"] == "255.123.456"

    e_joao = client.post(
        "/api/v1/empresas",
        json={
            "razao_social": "Cliente João Ltda",
            "cnpj": "20.000.000/0001-20",
            "regime": "simples_nacional",
            "contabilidade_id": cont_id,
            "responsavel_id": resp_joao_id,
        },
        headers=admin_h,
    )
    assert e_joao.status_code == 201

    # Maria vê apenas a sua empresa; Admin vê as 2
    list_maria = client.get("/api/v1/empresas", headers=maria_h).json()
    assert list_maria["total"] == 1
    assert list_maria["items"][0]["razao_social"] == "Cliente Maria Ltda"

    list_admin = client.get("/api/v1/empresas", headers=admin_h).json()
    assert list_admin["total"] == 2

    # 4. Criar obrigação com vencimento dia 20 e 5 dias de antecedência + testar relatório gerencial
    campo = client.post(
        "/api/v1/regimes-campos",
        json={
            "regime": "simples_nacional",
            "grupo": "IMPOSTOS",
            "chave": "das",
            "label": "DAS",
            "dia_vencimento_legal": 20,
            "antecedencia_dias": 5,
        },
        headers=admin_h,
    )
    assert campo.status_code == 201

    rel = client.get(
        f"/api/v1/relatorios/gerencial?mes=12&ano=2026&contabilidade_id={cont_id}",
        headers=admin_h,
    )
    assert rel.status_code == 200
    assert rel.json()["resumo"]["total"] == 2


def test_reorganizacao_grupos_planilha_real():
    planilha = Path(__file__).resolve().parent.parent / "CONTROLE EMPRESAS.xlsx"
    if not planilha.exists():
        return
    wb = openpyxl.load_workbook(planilha, data_only=True)
    cols = parse_sheet_columns(wb["SIMPLES NACINAL"])
    grupos_por_chave = {c.chave: c.grupo for c in cols}

    assert grupos_por_chave["alq_icms"] == "ALÍQUOTAS ESTADUAIS/MUNICIPAIS"
    assert grupos_por_chave["alq_iss"] == "ALÍQUOTAS ESTADUAIS/MUNICIPAIS"
    assert grupos_por_chave["cnd"] == "CERTIDÕES / CONTÁBIL"
    assert grupos_por_chave["regerar_contabil"] == "CERTIDÕES / CONTÁBIL"
    assert grupos_por_chave["ecac"] == "PARCELAMENTOS"
    assert grupos_por_chave["pgfn"] == "PARCELAMENTOS"
    assert grupos_por_chave["sat"] == "PARCELAMENTOS"


def test_calculo_prazos_e_notificacao_desabilitada():
    venc, interno = calcular_datas_prazo(mes=12, ano=2026, dia_vencimento_legal=20, antecedencia_dias=5)
    assert venc == date(2027, 1, 20)
    assert interno == date(2027, 1, 15)

    res = enviar_email_notificacao("teste@terceirize.com.br", "Alerta", "Corpo")
    assert res["enviado"] is False
