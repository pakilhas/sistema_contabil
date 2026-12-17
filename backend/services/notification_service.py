from email.message import EmailMessage
import smtplib
from typing import Any

from backend.core.config import get_settings


def enviar_email_notificacao(destinatario: str, assunto: str, corpo_texto: str) -> dict[str, Any]:
    """Envia e-mail via SMTP (pronto para Google Workspace quando habilitado no .env)."""
    settings = get_settings()
    if not settings.NOTIFICATIONS_ENABLED:
        return {
            "enviado": False,
            "motivo": "Notificações desabilitadas (aguardando configuração do Google Workspace no .env).",
        }

    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        return {
            "enviado": False,
            "motivo": "SMTP_USER ou SMTP_PASSWORD não configurados.",
        }

    msg = EmailMessage()
    msg["Subject"] = assunto
    msg["From"] = settings.SMTP_FROM
    msg["To"] = destinatario
    msg.set_content(corpo_texto)

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)

    return {"enviado": True, "destinatario": destinatario}


def enviar_guia_ao_cliente(
    destinatario: str,
    razao_social: str,
    contabilidade_nome: str | None,
    obrigacao_label: str,
    mes: int,
    ano: int,
    nome_arquivo: str,
    arquivo_bytes: bytes,
    mensagem_personalizada: str | None = None,
) -> dict[str, Any]:
    """Dispara a guia anexada ao cliente usando remetente genérico e assinatura da contabilidade."""
    settings = get_settings()
    if not settings.NOTIFICATIONS_ENABLED:
        return {
            "enviado": False,
            "motivo": "Disparo de guias aguardando configuração do Google Workspace no .env.",
        }
    if not destinatario:
        return {"enviado": False, "motivo": "Empresa sem e-mail cadastrado."}
    if not settings.SMTP_USER or not settings.SMTP_PASSWORD:
        return {"enviado": False, "motivo": "SMTP_USER ou SMTP_PASSWORD não configurados."}

    assinatura = contabilidade_nome or "Departamento Fiscal"
    corpo = mensagem_personalizada.strip() if mensagem_personalizada and mensagem_personalizada.strip() else (
        f"Prezado(a),\n\n"
        f"Segue em anexo o documento referente a {obrigacao_label} da empresa {razao_social} "
        f"(competência {mes:02d}/{ano}).\n\n"
        f"Atenciosamente,\n"
        f"{assinatura}\n"
    )
    msg = EmailMessage()
    msg["Subject"] = f"[{assinatura}] Guia {obrigacao_label} - {razao_social} ({mes:02d}/{ano})"
    msg["From"] = f"{assinatura} <{settings.SMTP_FROM}>"
    msg["To"] = destinatario
    msg.set_content(corpo)
    msg.add_attachment(
        arquivo_bytes,
        maintype="application",
        subtype="pdf",
        filename=nome_arquivo,
    )

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as server:
        server.starttls()
        server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        server.send_message(msg)

    return {"enviado": True, "destinatario": destinatario}
