from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re
import unicodedata
import uuid

from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.models import (
    Anexo,
    Competencia,
    Contabilidade,
    Empresa,
    RegimeCampo,
    Usuario,
)
from backend.services.competencia_service import upsert_competencia
from backend.services.notification_service import enviar_guia_ao_cliente
from backend.services.validators import format_cnpj, only_digits


@dataclass
class ResultadoUploadGuia:
    anexo_id: uuid.UUID
    reconhecido_auto: bool
    conferencia_manual: bool
    empresa_id: uuid.UUID | None
    empresa_nome: str | None
    chave_obrigacao: str | None
    obrigacao_label: str | None
    baixa_realizada: bool
    email_disparado: bool
    mensagem: str


def _norm_text(txt: str) -> str:
    return unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").decode("ascii").upper()


def extrair_texto_pdf(pdf_bytes: bytes) -> str:
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        partes = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(partes)
    except Exception:
        return ""


def identificar_cnpjs_no_texto(texto: str) -> list[str]:
    encontrados: list[str] = []
    for match in re.findall(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}", texto):
        digits = only_digits(match)
        if len(digits) == 14:
            fmt = format_cnpj(digits)
            if fmt not in encontrados:
                encontrados.append(fmt)
    return encontrados


def processar_upload_guia(
    db: Session,
    nome_arquivo: str,
    file_bytes: bytes,
    mes: int,
    ano: int,
    usuario: Usuario | None,
    empresa_id_forcado: uuid.UUID | None = None,
    chave_obrigacao_forcada: str | None = None,
) -> ResultadoUploadGuia:
    settings = get_settings()
    texto_pdf = extrair_texto_pdf(file_bytes)
    texto_norm = _norm_text(f"{nome_arquivo} {texto_pdf}")

    # 1. Identificar Empresa
    empresa: Empresa | None = db.get(Empresa, empresa_id_forcado) if empresa_id_forcado else None
    if empresa is None:
        for cnpj_fmt in identificar_cnpjs_no_texto(texto_pdf):
            emp = db.scalar(select(Empresa).where(Empresa.cnpj == cnpj_fmt))
            if emp:
                empresa = emp
                break

    # 2. Identificar Obrigação/Guia dentro do regime da empresa
    campo: RegimeCampo | None = None
    if empresa is not None:
        campos = list(
            db.scalars(
                select(RegimeCampo).where(
                    RegimeCampo.regime == empresa.regime,
                    RegimeCampo.ativo.is_(True),
                )
            ).all()
        )
        if chave_obrigacao_forcada:
            campo = next((c for c in campos if c.chave == chave_obrigacao_forcada), None)
        else:
            for c in campos:
                kws = c.palavras_chave_pdf or [c.label]
                if any(_norm_text(kw) in texto_norm for kw in kws if kw):
                    campo = c
                    break

    # 3. Salvar arquivo em disco
    storage_base = Path(settings.STORAGE_DIR)
    sub_dir = (
        storage_base / str(empresa.id) / f"{ano}_{mes:02d}"
        if empresa
        else storage_base / "pendentes"
    )
    sub_dir.mkdir(parents=True, exist_ok=True)
    safe_filename = f"{uuid.uuid4().hex[:8]}_{Path(nome_arquivo).name}"
    dest_path = sub_dir / safe_filename
    dest_path.write_bytes(file_bytes)

    reconhecido = empresa is not None and campo is not None
    comp: Competencia | None = None
    baixa_ok = False
    email_enviado = False

    if reconhecido and empresa and campo:
        comp = upsert_competencia(
            db=db,
            empresa=empresa,
            mes=mes,
            ano=ano,
            dados_especificos={campo.chave: "OK"},
            usuario=usuario,
            validar_obrigatorios=False,
            validar_anexos=False,
        )
        baixa_ok = True

        if campo.dispara_email_cliente and empresa.email:
            cont_nome = None
            msg_padrao = None
            if empresa.contabilidade_id:
                cont = db.get(Contabilidade, empresa.contabilidade_id)
                if cont:
                    cont_nome = cont.nome
                    msg_padrao = cont.mensagem_padrao
            res_email = enviar_guia_ao_cliente(
                destinatario=empresa.email,
                razao_social=empresa.razao_social,
                contabilidade_nome=cont_nome,
                obrigacao_label=campo.label,
                mes=mes,
                ano=ano,
                nome_arquivo=nome_arquivo,
                arquivo_bytes=file_bytes,
                mensagem_personalizada=msg_padrao,
            )
            email_enviado = bool(res_email.get("enviado"))

    anexo = Anexo(
        empresa_id=empresa.id if empresa else None,
        competencia_id=comp.id if comp else None,
        chave_obrigacao=campo.chave if campo else None,
        nome_arquivo=nome_arquivo,
        caminho=str(dest_path),
        tipo_mime="application/pdf",
        reconhecido_auto=reconhecido and empresa_id_forcado is None,
        conferencia_manual=not reconhecido,
        email_disparado=email_enviado,
        enviado_por=usuario.id if usuario else None,
    )
    db.add(anexo)
    db.commit()
    db.refresh(anexo)

    if reconhecido and empresa and campo:
        msg = f"Guia '{campo.label}' reconhecida para {empresa.razao_social} e baixada automaticamente."
        if email_enviado:
            msg += " E-mail disparado ao cliente."
    else:
        msg = "Arquivo salvo na fila de Conferência Manual (cliente ou obrigação não identificados automaticamente)."

    return ResultadoUploadGuia(
        anexo_id=anexo.id,
        reconhecido_auto=anexo.reconhecido_auto,
        conferencia_manual=anexo.conferencia_manual,
        empresa_id=empresa.id if empresa else None,
        empresa_nome=empresa.razao_social if empresa else None,
        chave_obrigacao=campo.chave if campo else None,
        obrigacao_label=campo.label if campo else None,
        baixa_realizada=baixa_ok,
        email_disparado=email_enviado,
        mensagem=msg,
    )
