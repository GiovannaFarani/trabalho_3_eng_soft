"""Templates de e-mail transacionais desacoplados do consumidor RabbitMQ (OCP)."""
from abc import ABC, abstractmethod
from html import escape
import logging
from typing import Any, Dict

from app.logging_config import log_event
from app.notifications.email_sender import EmailSender


class BaseEmailTemplateHandler(ABC):
    def __init__(self, email_sender: EmailSender) -> None:
        self._email_sender = email_sender

    @abstractmethod
    def render(self, payload: Dict[str, Any]) -> tuple[str, str, str]:
        """Retorna (subject, text_body, html_body)."""

    def handle(self, payload: Dict[str, Any]) -> None:
        email = payload.get("email")
        if not isinstance(email, str) or not email.strip():
            raise ValueError("Campo obrigatório 'email' ausente ou inválido.")

        subject, text_body, html_body = self.render(payload)
        self._email_sender.send_html_email(
            to_email=email.strip(),
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )
        log_event(
            logging.INFO,
            "transactional_email_sent",
            template=self.__class__.__name__,
            organization_id=payload.get("organizationId") or payload.get("organization_id"),
            recipient=email.strip(),
        )


class CreditPurchaseEmailTemplate(BaseEmailTemplateHandler):
    """REQ 07: Confirmação de pagamento e liberação de créditos na carteira da organização."""

    def render(self, payload: Dict[str, Any]) -> tuple[str, str, str]:
        nome = payload.get("nome") or "Cliente"
        org_nome = payload.get("organizationName") or "Sua Organização"
        pacote = payload.get("packageName") or "Pacote de Créditos"
        creditos = payload.get("creditsAdded", 0)
        novo_saldo = payload.get("newBalance", creditos)
        valor = payload.get("amountPaid", "0,00")

        subject = f"Pagamento confirmado (+{creditos} créditos) - Veridt"
        text_body = (
            f"Olá, {nome}!\n\n"
            f"O pagamento referente ao {pacote} (R$ {valor}) foi confirmado para {org_nome}.\n"
            f"Créditos adicionados: {creditos} | Novo saldo compartilhado: {novo_saldo} créditos.\n"
        )
        html_body = f"""<html><body>
            <h2>Pagamento Confirmado — Veridt</h2>
            <p>Olá, <strong>{escape(str(nome))}</strong>!</p>
            <p>Confirmamos o pagamento do <strong>{escape(str(pacote))}</strong> no valor de <strong>R$ {escape(str(valor))}</strong>.</p>
            <ul>
                <li><strong>Organização:</strong> {escape(str(org_nome))}</li>
                <li><strong>Créditos adicionados:</strong> +{escape(str(creditos))}</li>
                <li><strong>Saldo atual disponível:</strong> {escape(str(novo_saldo))} créditos</li>
            </ul>
        </body></html>"""
        return subject, text_body, html_body


class VideoRecordingEmailTemplate(BaseEmailTemplateHandler):
    """REQ 10: Confirmação de conclusão de gravação de vídeo e selagem das evidências."""

    def render(self, payload: Dict[str, Any]) -> tuple[str, str, str]:
        nome = payload.get("nome") or "Usuário"
        record_id = payload.get("recordId", "")
        titulo = payload.get("titulo", "")
        url_alvo = payload.get("urlAlvo", "")
        sha256 = payload.get("sha256", "")
        details_url = payload.get("detailsUrl", "")

        subject = f"Evidência concluída e selada ({record_id}) - Veridt"
        text_body = (
            f"Olá, {nome}!\n\n"
            f"O registro '{titulo}' ({record_id}) foi concluído, selado com Carimbo do Tempo RFC 3161 "
            f"e armazenado com retenção imutável WORM.\n"
            f"URL: {url_alvo}\nSHA-256 do Pacote: {sha256}\nAcesse: {details_url}\n"
        )
        html_body = f"""<html><body>
            <h2>Registro de Evidência Concluído — Veridt</h2>
            <p>Olá, <strong>{escape(str(nome))}</strong>!</p>
            <p>Sua gravação foi finalizada e preservada com validade jurídica (WORM + SHA-256 + RFC 3161 + PAdES).</p>
            <ul>
                <li><strong>ID do Registro:</strong> {escape(str(record_id))}</li>
                <li><strong>Título:</strong> {escape(str(titulo))}</li>
                <li><strong>URL Alvo:</strong> {escape(str(url_alvo))}</li>
                <li><strong>SHA-256 do Pacote ZIP:</strong> <code>{escape(str(sha256))}</code></li>
            </ul>
            <p><a href="{escape(str(details_url), quote=True)}">Visualizar detalhes, PDF forense e ZIP</a></p>
        </body></html>"""
        return subject, text_body, html_body


class ScreenshotCaptureEmailTemplate(BaseEmailTemplateHandler):
    """REQ 11b: Confirmação de captura de tela registrada na sessão."""

    def render(self, payload: Dict[str, Any]) -> tuple[str, str, str]:
        nome = payload.get("nome") or "Usuário"
        record_id = payload.get("recordId", "")
        file_name = payload.get("fileName", "captura.png")
        sha256 = payload.get("sha256", "")
        url_alvo = payload.get("urlAlvo", "")

        subject = f"Captura de tela preservada ({record_id}) - Veridt"
        text_body = (
            f"Olá, {nome}!\n\n"
            f"A captura de tela '{file_name}' vinculada ao registro {record_id} foi salva no cofre WORM.\n"
            f"URL: {url_alvo}\nSHA-256 na origem: {sha256}\n"
        )
        html_body = f"""<html><body>
            <h2>Captura de Tela Registrada — Veridt</h2>
            <p>Olá, <strong>{escape(str(nome))}</strong>!</p>
            <p>Uma captura de tela foi registrada com hash SHA-256 calculado na origem:</p>
            <ul>
                <li><strong>Registro:</strong> {escape(str(record_id))}</li>
                <li><strong>Arquivo:</strong> {escape(str(file_name))}</li>
                <li><strong>URL:</strong> {escape(str(url_alvo))}</li>
                <li><strong>SHA-256:</strong> <code>{escape(str(sha256))}</code></li>
            </ul>
        </body></html>"""
        return subject, text_body, html_body


class OrganizationInviteEmailTemplate(BaseEmailTemplateHandler):
    """NR1: Convite / vinculação de membro a uma organização no Veridt."""

    def render(self, payload: Dict[str, Any]) -> tuple[str, str, str]:
        nome = payload.get("nome") or "Colaborador"
        org_nome = payload.get("organizationName", "Organização Veridt")
        org_role = payload.get("orgRole", "VIEWER")
        login_url = payload.get("loginUrl", "http://localhost:5173/login")

        subject = f"Você foi adicionado à organização {org_nome} - Veridt"
        text_body = (
            f"Olá, {nome}!\n\n"
            f"Você agora faz parte da organização '{org_nome}' no Veridt com o papel '{org_role}'.\n"
            f"Acesse a plataforma: {login_url}\n"
        )
        html_body = f"""<html><body>
            <h2>Acesso Organizacional — Veridt</h2>
            <p>Olá, <strong>{escape(str(nome))}</strong>!</p>
            <p>Você foi vinculado à organização <strong>{escape(str(org_nome))}</strong> com o perfil <strong>{escape(str(org_role))}</strong>.</p>
            <p><a href="{escape(str(login_url), quote=True)}">Acessar Plataforma Veridt</a></p>
        </body></html>"""
        return subject, text_body, html_body