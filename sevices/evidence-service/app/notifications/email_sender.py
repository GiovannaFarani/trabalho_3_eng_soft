import smtplib
import ssl
from email.message import EmailMessage
from html import escape


class EmailSender:
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender

    def send_html_email(
        self,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self._sender
        message["To"] = to_email
        message.set_content(text_body)
        message.add_alternative(html_body, subtype="html")

        with smtplib.SMTP(self._host, self._port, timeout=15) as servidor:
            servidor.ehlo()
            if servidor.has_extn("STARTTLS"):
                contexto = ssl.create_default_context()
                servidor.starttls(context=contexto)
                servidor.ehlo()
            if self._username and self._password:
                servidor.login(self._username, self._password)
            servidor.send_message(message)

    def send_password_recovery(
        self,
        to_email: str,
        nome: str,
        reset_url: str,
    ) -> None:
        nome_seguro = escape(nome or "Usuário")
        url_segura = escape(reset_url, quote=True)
        text_body = (
            f"Olá, {nome or 'Usuário'}!\n\n"
            "Recebemos uma solicitação para redefinir sua senha.\n"
            f"Acesse: {reset_url}\n\n"
            "Se você não solicitou essa alteração, ignore este e-mail."
        )
        html_body = f"""<html>
  <body>
    <p>Olá, {nome_seguro}!</p>
    <p>Recebemos uma solicitação para redefinir sua senha.</p>
    <p><a href="{url_segura}">Redefinir minha senha</a></p>
    <p>Se você não solicitou essa alteração, ignore este e-mail.</p>
    <p>Equipe Veridt</p>
  </body>
</html>"""
        self.send_html_email(
            to_email=to_email,
            subject="Recuperação de senha - Veridt",
            text_body=text_body,
            html_body=html_body,
        )