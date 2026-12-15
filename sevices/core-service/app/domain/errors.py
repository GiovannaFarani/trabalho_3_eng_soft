"""Erros de domínio do core-service (independentes de HTTP)."""


class WeakPasswordError(ValueError):
    """A nova senha não atende à política (8+ chars, letras, números, símbolos)."""


class InvalidResetTokenError(ValueError):
    """Token de recuperação inexistente, expirado ou já utilizado."""


class MessagePublishError(RuntimeError):
    """Falha ao publicar uma mensagem no broker."""


# ---------------------------------------------------------------- REQ 01/03/04
class TermsNotAcceptedError(ValueError):
    """Cadastro sem aceite dos Termos de Uso e Política de Privacidade (LGPD)."""


class MissingOabError(ValueError):
    """Perfil ADVOGADO sem número da OAB (Decisão D1)."""


class InvalidCpfError(ValueError):
    """CPF não tem 11 dígitos."""


class EmailAlreadyRegisteredError(ValueError):
    """Já existe usuário com este e-mail."""


class CpfAlreadyRegisteredError(ValueError):
    """Já existe usuário com este CPF."""


class InvalidCredentialsError(ValueError):
    """E-mail ou senha incorretos no login."""


# ------------------------------------------------------- NR1 (Organizações)
class OrganizationNotFoundError(ValueError):
    """Organização não encontrada."""


class UserNotFoundError(ValueError):
    """Usuário não encontrado para o e-mail/ID informado."""


class MemberAlreadyExistsError(ValueError):
    """Usuário já pertence à organização."""


class MemberNotFoundError(ValueError):
    """Membro não encontrado na organização."""


class LastOrgAdminError(ValueError):
    """Não é possível rebaixar ou remover o último ORG_ADMIN da organização."""


class InvalidOrgRoleError(ValueError):
    """Papel organizacional inválido (use ORG_ADMIN, RECORDER ou VIEWER)."""


class InvalidTenantModeError(ValueError):
    """Modo de isolamento inválido (use SHARED_POOL ou DEDICATED_SILO)."""


# -------------------------------------------- NR2 / ADR-003 / ADR-012 (Carteira)
class InsufficientCreditsError(ValueError):
    """Saldo insuficiente na carteira compartilhada da organização."""


class WalletNotFoundError(ValueError):
    """Carteira organizacional não encontrada."""


class InvalidCreditAmountError(ValueError):
    """Quantidade de créditos deve ser um número inteiro positivo."""


# --------------------------------------- REQ 05/06/07 / ADR-008/015 (Billing)
class PackageNotFoundError(ValueError):
    """Pacote de créditos não encontrado."""


class OrderNotFoundError(ValueError):
    """Pedido de pagamento não encontrado."""


class InvalidBillingDataError(ValueError):
    """Dados obrigatórios de faturamento (Apêndice A) ausentes ou inválidos."""


class UnsupportedPaymentMethodError(ValueError):
    """Método de pagamento não suportado."""


class BillingGatewayDisabledError(ValueError):
    """Checkout externo desabilitado no modo On-Premises (BILLING_GATEWAY_ENABLED=false)."""


class InvalidWebhookSignatureError(ValueError):
    """Assinatura HMAC-SHA256 do webhook ausente ou inválida (ADR-008)."""


class PaymentGatewayError(RuntimeError):
    """Falha de comunicação com o gateway de pagamento externo."""
