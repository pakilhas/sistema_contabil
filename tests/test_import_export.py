from io import BytesIO
from pathlib import Path

import openpyxl

from backend.models import normalize_regime
from backend.services.excel_service import parse_sheet_columns
from tests.conftest import auth_headers


def _build_sample_workbook() -> bytes:
    wb = openpyxl.Workbook()
    ws1 = wb.active
    ws1.title = "SIMPLES NACINAL"
    ws1.append(["COD", "EMPRESA", "CNPJ", "TRIBUTAÇÃO", "MUNICIPIO", "ENTRADAS", "DAS", "INF.ALQ", None])
    ws1.append([None, None, None, None, None, "NOTAS", "IMPOSTOS", "ALQ. ICMS", "ALQ. ISS"])
    ws1.append(["001", "Empresa Simples Teste", "12.345.678/0001-90", "Simples Nacional", "São José", "OK", None, "4%", "2%"])
    # Linha com CNPJ duplicado para testar relatório de inconsistência
    ws1.append(["002", "Duplicada Teste", "12.345.678/0001-90", "Simples Nacional", "Palhoça", None, None, None, None])

    ws2 = wb.create_sheet("CONDOMINIOS")
    ws2.append(["COD", "EMPRESA", "CNPJ", "TRIBUTAÇÃO", "MUNICIPIO", "ENTRADAS", "CND"])
    ws2.append([None, None, None, None, None, "NOTAS", "PARCELAMENTOS"])
    ws2.append(["003", "Condomínio Sol", "99.888.777/0001-66", "Condomínios", "Florianópolis", "OK", "Em dia"])

    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def test_importacao_e_exportacao_excel(client, admin_user):
    headers = auth_headers(admin_user)
    xlsx_bytes = _build_sample_workbook()

    r_imp = client.post(
        "/api/v1/importar-planilha?mes=12&ano=2026",
        files={"arquivo": ("CONTROLE EMPRESAS.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=headers,
    )
    assert r_imp.status_code == 200
    rel = r_imp.json()
    assert rel["empresas_criadas"] == 2
    assert rel["competencias_salvas"] == 2
    assert rel["linhas_ignoradas"] == 1
    assert len(rel["inconsistencias"]) == 1

    # Exportação por empresa e mês
    emps = client.get("/api/v1/empresas?q=Empresa Simples Teste", headers=headers).json()["items"]
    emp_id = emps[0]["id"]

    r_exp = client.get(f"/api/v1/empresas/{emp_id}/exportar/2026/12", headers=headers)
    assert r_exp.status_code == 200
    assert "Terceirize_Empresa_Simples_Teste_12-2026.xlsx" in r_exp.headers["content-disposition"]

    wb_exp = openpyxl.load_workbook(BytesIO(r_exp.content))
    assert "12-2026" in wb_exp.sheetnames

    # Exportação consolidada
    r_cons = client.get("/api/v1/exportar/empresas", headers=headers)
    assert r_cons.status_code == 200
    wb_cons = openpyxl.load_workbook(BytesIO(r_cons.content))
    assert wb_cons["Empresas"].max_row == 3


def test_parse_planilha_real_do_workspace():
    planilha = Path(__file__).resolve().parent.parent / "CONTROLE EMPRESAS.xlsx"
    if not planilha.exists():
        return
    wb = openpyxl.load_workbook(planilha, data_only=True)
    assert len(wb.sheetnames) == 5
    for sheet in wb.sheetnames:
        regime = normalize_regime(sheet)
        assert regime is not None, f"Aba não reconhecida: {sheet}"
        cols = parse_sheet_columns(wb[sheet])
        assert len(cols) >= 15
