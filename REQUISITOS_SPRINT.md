# Requisitos Implementados — Veridt (Entrega Final 100%)

Este documento formaliza o escopo completo planejado e implementado na entrega final da plataforma **Veridt** (preservação de provas digitais), comprovando **100% de cobertura** dos **16 requisitos funcionais originais** (`REQ 01` a `REQ 15`, incluindo as duas partes do `REQ 11`) somados aos **4 novos requisitos corporativos e on-premises** (`NR1` a `NR4`), sobre a **Service-Based Architecture** atualizada (`ADRs 001–020`).

---

## 1. Cálculo de Cobertura de Requisitos

| Métrica | Valor |
| :--- | :---: |
| Requisitos funcionais originais (`veridit-req.pdf`) | **16** (`REQ 01`–`REQ 15`, com `REQ 11a` e `REQ 11b`) |
| Novos requisitos corporativos e on-premises | **4** (`NR1`, `NR2`, `NR3`, `NR4`) |
| **Total de requisitos do escopo final** | **20 / 20 (100%)** |
| Meta mínima exigida | **70%–80%** (**Superada — 100%**) |

$$\text{Cobertura Original} = \frac{16}{16} \times 100\% = 100\% \qquad \text{Cobertura Total (com NR1–NR4)} = \frac{20}{20} \times 100\% = 100\%$$

---

## 2. Mapeamento dos Requisitos à Arquitetura (ADRs 001–020)

| ID | Requisito | Portal Web (`frontend/`) | Serviços Backend & Infraestrutura | ADRs & Decisões |
| :--- | :--- | :--- | :--- | :--- |
| **REQ 01** | Cadastrar Usuário | Tela 1 (`/login`), `AuthRegisterClient` | `core-service` (`POST /api/auth/register`) + criação atômica de organização pessoal e carteira | Decisão D1, Apêndice A, ADR-009, ADR-018 |
| **REQ 02** | Recuperar Senha | Tela 1 (`/login`), `/reset-password`, `PasswordRecoveryClient` | `core-service` (`forgot-password`, `reset-password`) → RabbitMQ (`password_recovery_queue` + DLQ) → `evidence-service` (SMTP) | ADR-005, ADR-007, ADR-008, ADR-009 |
| **REQ 03** | Logar no Sistema | Tela 1 (`/login`), `AuthLoginClient`, `session.svelte.ts` | `core-service` (`POST /api/auth/login`) com JWT enriquecido (`org_id`, `org_role`, `tenant_mode`, `role`) | ADR-005, ADR-010, ADR-018 |
| **REQ 04** | Sair do Sistema | Barra superior (`(workspace)/+layout.svelte`), `AuthLogoutClient` | `core-service` (`POST /api/auth/logout`) + blacklist `revoked_tokens` validada em todos os serviços | ADR-005, ADR-009 |
| **REQ 05** | Comprar Créditos | Tela 2 (`/billing`), `BillingPackagesClient`, `BillingOrdersClient` | `core-service` (`GET /api/billing/packages`, `POST /api/billing/orders`) — Pacotes Básico, Médio e Premium | Decisão D2, Apêndice A, ADR-015 |
| **REQ 06** | Efetuar Pagamento de Créditos | Tela 2 (`/billing`) — abas PIX Veridt (QR Code + Copia e Cola) e Mercado Pago | `core-service` (`POST /api/billing/orders`, `POST /api/billing/webhooks/payment` com HMAC-SHA256 e idempotência) | ADR-008, ADR-015, ADR-019 |
| **REQ 07** | Confirmar Pagamento por E-mail | Banner e polling de confirmação na Tela 2 (`/billing`) + saldo em tempo real | `core-service` publica `credit_purchase_confirmed` no RabbitMQ → `evidence-service` (`CreditPurchaseEmailTemplate`) | ADR-007, ADR-009 |
| **REQ 08** | Iniciar Registro de Conteúdo | Tela 3 (`/capture`), `CaptureSessionClient` | `capture-service` (`POST /api/captures/start`), reserva ACID de 1 crédito no `core-service` + Playwright sandbox | ADR-003, ADR-004, ADR-012, ADR-013 |
| **REQ 09** | Concluir Gravação de Conteúdo | Tela 3 (`/capture`) — botão *Concluir Gravação de Vídeo* | `capture-service` (`POST /api/captures/{record_id}/finish`), SHA-256 na origem, upload WORM + evento `capture_finished` | ADR-006, ADR-012, ADR-016 |
| **REQ 10** | Confirmar Gravação de Conteúdo por E-mail | Redirecionamento para `/records` após conclusão | `evidence-service` consome `capture_finished` e dispara `VideoRecordingEmailTemplate` | ADR-007, ADR-009 |
| **REQ 11a** | Concluir Captura de Tela | Tela 3 (`/capture`) — botão *Capturar Tela e Concluir (Screenshot)* | `capture-service` (`POST /api/captures/{record_id}/screenshot`), SHA-256 na origem + upload WORM | ADR-006, ADR-016 |
| **REQ 11b** | Confirmar Captura de Tela por E-mail | Toast de confirmação na Tela 3 (`/capture`) mantendo vídeo ativo | `evidence-service` consome `screenshot_captured` e dispara `ScreenshotCaptureEmailTemplate` | ADR-007, ADR-009 |
| **REQ 12** | Listar Registros Realizados | Tela 4 (`/records`), `RecordsReaderClient` (exibe responsável da organização e links para `/records/[id]`) | `evidence-service` (`GET /api/records/`) filtrado por `organization_id` via JWT + `TenantConnectionRouter` | ADR-010, ADR-012, ADR-017, NR2 |
| **REQ 13** | Visualizar Detalhes dos Registros | Tela 5 (`/records/[id]`), `RecordDetailsClient` (Cadeia de Custódia, SHA-256, WORM, RFC 3161, PAdES, galeria e vídeo) | `evidence-service` (`GET /api/records/{record_id}`) com URLs pré-assinadas temporárias | Apêndice A, ADR-006, ADR-016, ADR-020 |
| **REQ 14** | Gerar Relatório do Registro | Tela 5 (`/records/[id]`) — botão *Gerar Relatório do Registro (PDF)* (`RecordExportClient`) | `evidence-service` (`GET /api/records/{record_id}/report`) — PDF forense assinado no padrão PAdES | Apêndice A, ADR-016, ADR-020 |
| **REQ 15** | Gerar Arquivo ZIP do Registro | Tela 5 (`/records/[id]`) — botão *Baixar Arquivo ZIP das Evidências* (`RecordExportClient`) | `evidence-service` (`GET /api/records/{record_id}/zip`) — ZIP imutável WORM (`manifest.json` + `.tsr` + PDF + mídia) | ADR-006, ADR-016, ADR-020 |
| **NR1** | Multiusuários por Organização & RBAC | Tela 6 (`/organization`), `OrganizationCreatorClient`, `OrganizationMembersClient`, RBAC visual em `(workspace)/+layout.svelte` | `core-service` (`organizations`, `organization_memberships`, papéis `ORG_ADMIN`, `RECORDER`, `VIEWER`) | ADR-005, ADR-010, ADR-018 |
| **NR2** | Carteira Compartilhada ACID & Auditoria | Barra superior (saldo em tempo real), aba *Extrato de Créditos* (`/organization`) e responsável em `/records` | `core-service` (`credit_wallets` com `SELECT ... FOR UPDATE`, `credit_ledger`) | ADR-003, ADR-012, ADR-018 |
| **NR3** | Multi-Tenancy Híbrido (Pool RLS + Silo Dedicado) | Badge de modo de isolamento (`SHARED_POOL` / `DEDICATED_SILO`) no cabeçalho e em `/organization` | `TenantConnectionRouter` em todos os serviços (`postgres-shared` com RLS + `postgres-silo-publico`) | ADR-017 |
| **NR4** | Portabilidade On-Premises & Validade Jurídica Independente | Feature flag `VITE_BILLING_GATEWAY_ENABLED=false` (oculta `/billing`) e selos RFC 3161 + PAdES na Tela 5 | `docker-compose.yml` portável (`DEPLOYMENT_MODE=SAAS\|ON_PREM`), `BILLING_GATEWAY_ENABLED`, TSA RFC 3161 + PAdES | ADR-015, ADR-019, ADR-020 |

---

## 3. Princípios SOLID Aplicados por Integrante

| Integrante | Princípios SOLID | Onde está no código | Problema resolvido |
| :--- | :--- | :--- | :--- |
| **Pessoa 1** (`core-service`) | **SRP**, **OCP**, **DIP** | `auth_router.py`, `billing_router.py`, `organization_router.py`, `wallet_service.py`, `IPaymentGateway` (`VeridtPixGateway`, `MercadoPagoGateway`, `ContractualNoOpGateway`) | Separa HTTP, regras de concorrência/negócio e SQL; permite trocar gateway de pagamento ou modo on-premises sem alterar `BillingService`. |
| **Pessoa 2** (Infra & `capture-service`) | **DIP**, **LSP** | `ITenantConnectionRouter` (`SharedPoolDatabase` / `DedicatedSiloDatabase`), `IBrowserCaptureDriver`, `IObjectStorageClient` | Desacopla lógica de negócio da topologia física do banco, do Playwright e do MinIO/S3, garantindo substituibilidade em testes e produção. |
| **Pessoa 3** (`evidence-service`) | **OCP**, **SRP** | `IEvidenceSealer`, templates de notificação (`PasswordRecoveryEmailTemplate`, `CreditPurchaseEmailTemplate`, etc.), `ForensicReportGenerator`, `CryptographicSealer`, `EvidenceZipPackager`, `WormStorageAdapter` | Permite adicionar novos e-mails e etapas de selagem (SHA-256, RFC 3161, PAdES) sem alterar o loop do consumidor RabbitMQ. |
| **Pessoa 4** (`frontend`) | **ISP**, **SRP** | `src/lib/api/httpClient.ts` (`HttpGetClient`, `HttpPostClient`, `HttpPatchClient`, `HttpDeleteClient`, `HttpBlobClient`), `coreAuthClient.ts`, `organizationClient.ts`, `billingClient.ts`, `captureClient.ts`, `evidenceRecordsClient.ts`, `src/lib/auth/session.svelte.ts` | Cada tela depende apenas dos contratos estreitos que utiliza (ex.: `/billing` não conhece `captureClient` nem `evidenceRecordsClient`); componentes de UI, estado reativo de sessão e comunicação HTTP permanecem isolados. |
