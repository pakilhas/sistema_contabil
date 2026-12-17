import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    Competencia,
    Contabilidade,
    Empresa,
    Municipio,
    RegimeCampo,
    ResponsavelOperacional,
    StatusEmpresaEnum,
)

ANTECEDENCIA_OPCOES = [2, 3, 4, 5, 10, 15]


@dataclass
class ItemObrigacaoStatus:
    empresa_id: uuid.UUID
    razao_social: str
    cnpj: str
    regime_label: str
    contabilidade_nome: str
    responsavel_nome: str
    grupo: str
    chave: str
    label: str
    valor: Any
    concluido: bool
    data_vencimento_legal: date | None
    data_prazo_interno: date | None
    antecedencia_dias: int
    prazo_status: str  # 'concluido' | 'no_prazo' | 'atencao' | 'atrasado' | 'sem_prazo'


def _calcular_pascoa(ano: int) -> date:
    """Algoritmo de Meeus/Jones/Butcher para a Páscoa gregoriana."""
    a = ano % 19
    b = ano // 100
    c = ano % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = ((h + l - 7 * m + 114) % 31) + 1
    return date(ano, mes, dia)


@lru_cache(maxsize=32)
def feriados_nacionais(ano: int) -> set[date]:
    pascoa = _calcular_pascoa(ano)
    return {
        date(ano, 1, 1),   # Confraternização Universal
        pascoa - timedelta(days=47),  # Carnaval (terça)
        pascoa - timedelta(days=2),   # Sexta-Feira Santa
        pascoa + timedelta(days=60),  # Corpus Christi
        date(ano, 4, 21),  # Tiradentes
        date(ano, 5, 1),   # Dia do Trabalho
        date(ano, 9, 7),   # Independência
        date(ano, 10, 12), # Nossa Sra. Aparecida
        date(ano, 11, 2),  # Finados
        date(ano, 11, 15), # Proclamação da República
        date(ano, 11, 20), # Consciência Negra
        date(ano, 12, 25), # Natal
    }


def is_dia_util(d: date) -> bool:
    return d.weekday() < 5 and d not in feriados_nacionais(d.year)


def ajustar_dia_util(d: date, regra_feriado: str) -> date:
    if regra_feriado == "nenhuma" or is_dia_util(d):
        return d
    delta = timedelta(days=-1 if regra_feriado == "antecipa" else 1)
    atual = d
    while not is_dia_util(atual):
        atual += delta
    return atual


def ultimo_dia_util_mes(ano: int, mes: int) -> date:
    ultimo = date(ano, mes, calendar.monthrange(ano, mes)[1])
    return ajustar_dia_util(ultimo, "antecipa")


def nesimo_dia_util_mes(ano: int, mes: int, n: int) -> date:
    ultimo = calendar.monthrange(ano, mes)[1]
    contagem = 0
    for dia in range(1, ultimo + 1):
        atual = date(ano, mes, dia)
        if is_dia_util(atual):
            contagem += 1
            if contagem == n:
                return atual
    return ultimo_dia_util_mes(ano, mes)


def _add_months(ano: int, mes: int, offset: int) -> tuple[int, int]:
    total = (ano * 12 + (mes - 1)) + offset
    return total // 12, (total % 12) + 1


def calcular_datas_prazo(
    mes: int,
    ano: int,
    dia_vencimento_legal: int | None,
    antecedencia_dias: int = 5,
    mes_offset: int = 1,
    tipo_vencimento: str = "dia_fixo",
    dia_util_n: int | None = None,
    mes_anual: int | None = None,
    regra_feriado: str = "posterga",
    municipio: Municipio | None = None,
) -> tuple[date | None, date | None]:
    """Calcula vencimento legal (considerando feriados, dias úteis e município) e prazo interno."""
    if tipo_vencimento == "a_preencher":
        return None, None

    venc_legal: date | None = None

    if tipo_vencimento == "municipio_iss":
        dia_iss = municipio.dia_vencimento_iss if municipio else (dia_vencimento_legal or 15)
        regra_iss = municipio.regra_feriado_iss if municipio else regra_feriado
        ref_ano, ref_mes = _add_months(ano, mes, 1)
        ultimo = calendar.monthrange(ref_ano, ref_mes)[1]
        venc_legal = ajustar_dia_util(date(ref_ano, ref_mes, min(max(1, dia_iss), ultimo)), regra_iss)
    elif tipo_vencimento == "ultimo_dia_util":
        if mes_anual:
            ref_ano, ref_mes = ano + 1, mes_anual
        else:
            ref_ano, ref_mes = _add_months(ano, mes, mes_offset)
        venc_legal = ultimo_dia_util_mes(ref_ano, ref_mes)
    elif tipo_vencimento == "nesimo_dia_util":
        ref_ano, ref_mes = _add_months(ano, mes, mes_offset)
        venc_legal = nesimo_dia_util_mes(ref_ano, ref_mes, dia_util_n or 10)
    elif tipo_vencimento == "anual_fixo" and mes_anual and dia_vencimento_legal:
        ref_ano = ano + 1
        ultimo = calendar.monthrange(ref_ano, mes_anual)[1]
        venc_legal = ajustar_dia_util(
            date(ref_ano, mes_anual, min(max(1, dia_vencimento_legal), ultimo)),
            regra_feriado,
        )
    elif dia_vencimento_legal:
        ref_ano, ref_mes = _add_months(ano, mes, mes_offset)
        ultimo = calendar.monthrange(ref_ano, ref_mes)[1]
        venc_legal = ajustar_dia_util(
            date(ref_ano, ref_mes, min(max(1, dia_vencimento_legal), ultimo)),
            regra_feriado,
        )

    if venc_legal is None:
        return None, None

    prazo_interno = venc_legal - timedelta(days=antecedencia_dias)
    return venc_legal, prazo_interno


def is_obrigacao_concluida(valor: Any) -> bool:
    if valor is None:
        return False
    if isinstance(valor, bool):
        return valor
    txt = str(valor).strip().upper()
    return txt not in ("", "PENDENTE", "ABERTO", "NAO", "NÃO", "ATRASADO", "-")


def gerar_relatorio_gerencial(
    db: Session,
    mes: int,
    ano: int,
    contabilidade_id: uuid.UUID | None = None,
    responsavel_id: uuid.UUID | None = None,
    hoje: date | None = None,
) -> tuple[list[ItemObrigacaoStatus], dict[str, int]]:
    hoje = hoje or date.today()

    stmt = select(Empresa).where(Empresa.status == StatusEmpresaEnum.ATIVA)
    if contabilidade_id:
        stmt = stmt.where(Empresa.contabilidade_id == contabilidade_id)
    if responsavel_id:
        stmt = stmt.where(Empresa.responsavel_id == responsavel_id)
    empresas = list(db.scalars(stmt.order_by(Empresa.razao_social)).all())

    cont_map = {c.id: c.nome for c in db.scalars(select(Contabilidade)).all()}
    resp_map = {r.id: r.nome for r in db.scalars(select(ResponsavelOperacional)).all()}
    mun_map = {m.id: m for m in db.scalars(select(Municipio)).all()}

    campos_by_regime: dict[Any, list[RegimeCampo]] = {}
    for campo in db.scalars(
        select(RegimeCampo)
        .where(RegimeCampo.ativo.is_(True))
        .order_by(RegimeCampo.grupo, RegimeCampo.ordem, RegimeCampo.label)
    ).all():
        campos_by_regime.setdefault(campo.regime, []).append(campo)

    comp_map = {
        c.empresa_id: c
        for c in db.scalars(
            select(Competencia).where(Competencia.mes == mes, Competencia.ano == ano)
        ).all()
    }

    itens: list[ItemObrigacaoStatus] = []
    resumo = {
        "total": 0,
        "concluido": 0,
        "no_prazo": 0,
        "atencao": 0,
        "atrasado": 0,
        "sem_prazo": 0,
    }

    for emp in empresas:
        desativadas = set(emp.obrigacoes_desativadas or [])
        comp = comp_map.get(emp.id)
        dados = (comp.dados_especificos or {}) if comp else {}
        prazos_custom = dados.get("_prazos_internos", {}) if isinstance(dados, dict) else {}

        cont_nome = cont_map.get(emp.contabilidade_id, "-") if emp.contabilidade_id else "-"
        resp_nome = (
            resp_map.get(emp.responsavel_id, emp.responsavel or "-")
            if emp.responsavel_id
            else (emp.responsavel or "-")
        )
        mun_obj = mun_map.get(emp.municipio_id) if emp.municipio_id else None

        for campo in campos_by_regime.get(emp.regime, []):
            if campo.chave in desativadas:
                continue

            val = dados.get(campo.chave)
            concluido = is_obrigacao_concluida(val)
            ant_dias = int(prazos_custom.get(campo.chave, campo.antecedencia_dias or 5))
            venc_legal, prazo_int = calcular_datas_prazo(
                mes=mes,
                ano=ano,
                dia_vencimento_legal=campo.dia_vencimento_legal,
                antecedencia_dias=ant_dias,
                mes_offset=campo.mes_offset,
                tipo_vencimento=campo.tipo_vencimento,
                dia_util_n=campo.dia_util_n,
                mes_anual=campo.mes_anual,
                regra_feriado=campo.regra_feriado,
                municipio=mun_obj,
            )

            if concluido:
                p_status = "concluido"
            elif venc_legal is None:
                p_status = "sem_prazo"
            elif hoje > venc_legal:
                p_status = "atrasado"
            elif prazo_int and hoje >= prazo_int:
                p_status = "atencao"
            else:
                p_status = "no_prazo"

            resumo["total"] += 1
            resumo[p_status] += 1

            itens.append(
                ItemObrigacaoStatus(
                    empresa_id=emp.id,
                    razao_social=emp.razao_social,
                    cnpj=emp.cnpj,
                    regime_label=emp.regime.label,
                    contabilidade_nome=cont_nome,
                    responsavel_nome=resp_nome,
                    grupo=campo.grupo,
                    chave=campo.chave,
                    label=campo.label,
                    valor=val,
                    concluido=concluido,
                    data_vencimento_legal=venc_legal,
                    data_prazo_interno=prazo_int,
                    antecedencia_dias=ant_dias,
                    prazo_status=p_status,
                )
            )

    return itens, resumo
