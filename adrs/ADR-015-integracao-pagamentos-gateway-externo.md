# ADR-015: Integração de Pagamentos via Gateway Externo

- **Status:** Aceito
- **Contexto:** O sistema deve permitir a compra dos pacotes de créditos (básico, médio e premium) via gateway externo ou gerando QR Code / Copia e Cola do PIX diretamente na plataforma, confirmando por e-mail.
- **Decisão:** Utilizar a API externa com recepção assíncrona de confirmação via Webhooks no Core & Billing Service.
- **Consequências:**
  - **Positivas (+):** Geração nativa de QR Code PIX e baixa complexidade de implementação.
  - **Negativas / Trade-offs (-):** Dependência de disponibilidade da API externa e necessidade de validar a assinatura dos Webhooks para evitar fraudes de crédito.

---

## Atualização (Novos Requisitos — Faturamento Organizacional e Modo On-Premises)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com o atendimento a grandes escritórios de advocacia, instituições públicas e implantações em infraestrutura própria, os créditos passam a pertencer à organização (e não apenas a um CPF individual), e instituições públicas ou clientes on-premises frequentemente operam sob contratos/empenhos ou licenciamento corporativo, sem utilizar checkout PIX de varejo via gateway público.
- **Mudanças:**
  - Vincular pedidos, faturamento (suportando CPF e CNPJ) e saldo de créditos à **Organização** (ADR-018), restringindo a compra de créditos a papéis autorizados (ex.: `ORG_ADMIN` ou usuário em sua organização pessoal).
  - Tornar a integração com o gateway de pagamento externo **plugável e opcional por configuração** (via interface/adaptador e *feature flag* de implantação, conforme ADR-019), permitindo:
    - No SaaS: checkout PIX/gateway externo para usuários individuais e escritórios;
    - Em contratos públicos ou instalações on-premises: concessão/controle de créditos ou cotas via contrato/licença assinada, sem exigir conectividade com gateway de pagamento público.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Evita bifurcação de código (*forks*) entre a versão SaaS e a versão on-premises e adequa o faturamento à realidade jurídica/orçamentária de grandes escritórios e órgãos públicos.
  - **Negativas / Trade-offs (-):** Introduz mais um mecanismo de provisionamento de créditos (além do webhook do gateway) que precisa ser auditado e protegido contra adulteração em ambientes geridos pelo cliente.
