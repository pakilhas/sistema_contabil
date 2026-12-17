from datetime import date
from io import BytesIO

from reportlab.pdfgen import canvas

from backend.models import Municipio
from backend.services.prazo_service import calcular_datas_prazo, is_dia_util
from tests.conftest import auth_headers


def _make_pdf_bytes(text_lines: list[str]) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf)
    y = 750
    for line in text_lines:
        c.drawString(72, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def test_regras_oficiais_vencimentos_e_feriados():
    # 1. EFD Contribuições: 10º dia útil do 2º mês seguinte (comp. 12/2025 -> fev/2026)
    venc_efd, _ = calcular_datas_prazo(
        mes=12,
        ano=2025,
        dia_vencimento_legal=None,
        mes_offset=2,
        tipo_vencimento="nesimo_dia_util",
        dia_util_n=10,
    )
    assert venc_efd is not None
    assert venc_efd.year == 2026 and venc_efd.month == 2
    assert is_dia_util(venc_efd)

    # 2. IRPJ/CSLL: último dia útil de janeiro/2026 (31/01/2026 é sábado -> 30/01/2026 sexta)
    venc_irpj, _ = calcular_datas_prazo(
        mes=12,
        ano=2025,
        dia_vencimento_legal=None,
        mes_offset=1,
        tipo_vencimento="ultimo_dia_util",
    )
    assert venc_irpj == date(2026, 1, 30)

    # 3. DEFIS: 31 de março (comp. 12/2025 -> 31/03/2026)
    venc_defis, _ = calcular_datas_prazo(
        mes=12,
        ano=2025,
        dia_vencimento_legal=31,
        mes_offset=0,
        tipo_vencimento="anual_fixo",
        mes_anual=3,
        regra_feriado="posterga",
    )
    assert venc_defis == date(2026, 3, 31)

    # 4. ISS parametrizado por município (dia 15/02/2026 é domingo -> posterga considerando Carnaval!)
    mun = Municipio(nome="Florianópolis", uf="SC", dia_vencimento_iss=15, regra_feriado_iss="posterga")
    venc_iss, _ = calcular_datas_prazo(
        mes=1,
        ano=2026,
        dia_vencimento_legal=None,
        tipo_vencimento="municipio_iss",
        municipio=mun,
    )
    assert venc_iss is not None
    assert is_dia_util(venc_iss)
    assert venc_iss >= date(2026, 2, 16)


def test_exportacao_relatorio_pdf_e_excel(client, admin_user):
    headers = auth_headers(admin_user)
    mun = client.post(
        "/api/v1/municipios",
        json={"nome": "São José", "uf": "SC", "dia_vencimento_iss": 15, "regra_feriado_iss": "posterga"},
        headers=headers,
    ).json()

    client.post(
        "/api/v1/empresas",
        json={
            "razao_social": "Empresa Relatório PDF",
            "cnpj": "33.444.555/0001-66",
            "regime": "simples_nacional",
            "municipio_id": mun["id"],
        },
        headers=headers,
    )
    client.post(
        "/api/v1/regimes-campos",
        json={
            "regime": "simples_nacional",
            "grupo": "IMPOSTOS",
            "chave": "das",
            "label": "DAS",
            "dia_vencimento_legal": 20,
            "regra_feriado": "posterga",
        },
        headers=headers,
    )

    r_pdf = client.get("/api/v1/relatorios/gerencial/exportar?formato=pdf&mes=12&ano=2026", headers=headers)
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content.startswith(b"%PDF")

    r_xlsx = client.get("/api/v1/relatorios/gerencial/exportar?formato=xlsx&mes=12&ano=2026", headers=headers)
    assert r_xlsx.status_code == 200


def test_baixa_automatica_pdf_e_anexo_obrigatorio(client, admin_user):
    headers = auth_headers(admin_user)
    emp = client.post(
        "/api/v1/empresas",
        json={
            "razao_social": "Padaria Central Ltda",
            "cnpj": "44.555.666/0001-77",
            "regime": "simples_nacional",
            "email": "cliente@padaria.com",
        },
        headers=headers,
    ).json()

    client.post(
        "/api/v1/regimes-campos",
        json={
            "regime": "simples_nacional",
            "grupo": "IMPOSTOS",
            "chave": "das",
            "label": "DAS",
            "exige_anexo_baixa": True,
            "dispara_email_cliente": True,
            "palavras_chave_pdf": ["SIMPLES NACIONAL", "DAS"],
        },
        headers=headers,
    )

    # Tentar dar baixa manual sem anexo deve ser bloqueado (422)
    r_sem_anexo = client.put(
        f"/api/v1/empresas/{emp['id']}/competencias",
        json={"mes": 12, "ano": 2026, "dados_especificos": {"das": "OK"}},
        headers=headers,
    )
    assert r_sem_anexo.status_code == 422

    # Upload do PDF com CNPJ e palavra-chave DAS faz reconhecimento + baixa automática!
    pdf_ok = _make_pdf_bytes(
        [
            "DOCUMENTO DE ARRECADACAO DO SIMPLES NACIONAL - DAS",
            "CNPJ: 44.555.666/0001-77",
            "Valor Total: R$ 1.250,00",
        ]
    )
    r_up = client.post(
        "/api/v1/anexos/upload-guia?mes=12&ano=2026",
        files={"arquivo": ("guia_das.pdf", pdf_ok, "application/pdf")},
        headers=headers,
    )
    assert r_up.status_code == 200
    body = r_up.json()
    assert body["reconhecido_auto"] is True
    assert body["baixa_realizada"] is True
    assert body["chave_obrigacao"] == "das"

    # PDF desconhecido deve cair em conferência manual
    pdf_desc = _make_pdf_bytes(["Documento sem CNPJ reconhecivel"])
    r_pend = client.post(
        "/api/v1/anexos/upload-guia?mes=12&ano=2026",
        files={"arquivo": ("desconhecido.pdf", pdf_desc, "application/pdf")},
        headers=headers,
    )
    assert r_pend.status_code == 200
    assert r_pend.json()["conferencia_manual"] is True


def test_configuracao_envio_por_contabilidade(client, admin_user):
    headers = auth_headers(admin_user)
    r = client.post(
        "/api/v1/contabilidades",
        json={
            "nome": "Bel Contabilidade",
            "email_contato": "fiscal@bel.com.br",
            "envio_automatico": True,
            "dias_antecedencia_envio": 3,
            "mensagem_padrao": "Segue guia mensal.",
        },
        headers=headers,
    )
    assert r.status_code == 201
    data = r.json()
    assert data["envio_automatico"] is True
    assert data["dias_antecedencia_envio"] == 3

    r_upd = client.patch(
        f"/api/v1/contabilidades/{data['id']}",
        json={"envio_automatico": False, "dias_antecedencia_envio": 5},
        headers=headers,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["envio_automatico"] is False
    assert r_upd.json()["dias_antecedencia_envio"] == 5


def test_sync_usuario_responsavel_e_restricao_operador(client, admin_user, operador_user):
    admin_h = auth_headers(admin_user)
    op_h = auth_headers(operador_user)

    # Criar usuário operacional deve criar ResponsavelOperacional automaticamente
    r_u = client.post(
        "/api/v1/auth/usuarios",
        json={
            "nome": "Fernanda Fiscal",
            "email": "fernanda@terceirize.com",
            "password": "password123",
            "perfil": "operador",
        },
        headers=admin_h,
    )
    assert r_u.status_code == 201
    assert r_u.json()["responsavel_id"] is not None

    resps = client.get("/api/v1/responsaveis", headers=admin_h).json()
    assert any(r["nome"] == "Fernanda Fiscal" for r in resps)

    # Operador NÃO pode cadastrar empresa nem contabilidade
    r_emp = client.post(
        "/api/v1/empresas",
        json={"razao_social": "Proibida", "cnpj": "55.666.777/0001-88", "regime": "mei"},
        headers=op_h,
    )
    assert r_emp.status_code == 403

    r_cont = client.post(
        "/api/v1/contabilidades",
        json={"nome": "Contabilidade Proibida"},
        headers=op_h,
    )
    assert r_cont.status_code == 403

    # Admin também aparece nos responsáveis ao ser criado
    r_adm_u = client.post(
        "/api/v1/auth/usuarios",
        json={
            "nome": "Carlos Gestor",
            "email": "carlos.gestor@terceirize.com",
            "password": "password123",
            "perfil": "admin",
        },
        headers=admin_h,
    )
    assert r_adm_u.status_code == 201
    assert r_adm_u.json()["responsavel_id"] is not None

    # Exclusão de empresa e contabilidade: operador bloqueado (403), admin permitido (204)
    c_del = client.post("/api/v1/contabilidades", json={"nome": "Contabilidade Temporaria"}, headers=admin_h).json()
    e_del = client.post(
        "/api/v1/empresas",
        json={"razao_social": "Empresa Temporaria", "cnpj": "77.888.999/0001-11", "regime": "mei"},
        headers=admin_h,
    ).json()

    assert client.delete(f"/api/v1/contabilidades/{c_del['id']}", headers=op_h).status_code == 403
    assert client.delete(f"/api/v1/empresas/{e_del['id']}", headers=op_h).status_code == 403
    assert client.delete(f"/api/v1/empresas/{e_del['id']}", headers=admin_h).status_code == 204
    assert client.delete(f"/api/v1/contabilidades/{c_del['id']}", headers=admin_h).status_code == 204
