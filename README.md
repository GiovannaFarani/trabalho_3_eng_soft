# Veridt — Plataforma de Preservação de Provas Digitais

Implementação completa da plataforma **Veridt** cobrindo **16/16 requisitos funcionais** (`REQ 01`–`REQ 15`) + **4 requisitos corporativos/on-premises** (`NR1`–`NR4`) sobre uma **Service-Based Architecture (ADRs 001–020)**.

Para o mapeamento detalhado de requisitos, ADRs e princípios SOLID, consulte [`REQUISITOS_SPRINT.md`](REQUISITOS_SPRINT.md) e a pasta [`adrs/`](adrs/).

---

## Ambiente de Demonstração (Deploy Online)

- **Portal Web:** [https://veridt.vercel.app](https://veridt.vercel.app)

> [!WARNING]
> **Aviso de Performance:** O ambiente online ([veridt.vercel.app](https://veridt.vercel.app)) está hospedado em planos gratuitos/hobby de nuvem (Vercel, Render, Railway, Neon e Backblaze B2). Por conta de *cold starts* (30–60s após inatividade), limites reduzidos de CPU/RAM para o navegador headless Chromium e latência entre provedores, **o desempenho na versão hospedada é significativamente inferior à execução local**. Para a melhor experiência (especialmente no Estúdio de Captura ao vivo via WebSocket), recomenda-se rodar localmente com `docker compose up --build`.

---

## Arquitetura do Projeto

| Componente | Diretório | Porta | Responsabilidade |
| :--- | :--- | :---: | :--- |
| **Portal Web (Frontend)** | `frontend/` | `5173` | Interface SvelteKit 3 + TypeScript (Telas 1 a 6), RBAC visual, clientes HTTP segregados por domínio (ISP) com `X-Correlation-ID`, stream ao vivo em `<canvas>` via WebSocket e suporte a downloads pré-assinados |
| **Core & Billing Service** | `sevices/core-service/` | `3001` | IAM (`REQ 01`–`04`), Organizações & Membros (`NR1`), Carteira Compartilhada ACID (`NR2`), Compra de Créditos PIX (EMV/QR Code) e Mercado Pago (sandbox ou simulador local) + Webhooks HMAC-SHA256 (`REQ 05`–`07`), Alocação Contratual On-Premises (`NR4`) |
| **Evidence & Notification Service** | `sevices/evidence-service/` | `3002` | Listagem (`REQ 12`), Detalhes (`REQ 13`), Relatório PDF Forense PAdES (`REQ 14`), Verificação Pública de Integridade (`GET /api/records/verify/{sha256}`), Pacote ZIP WORM com Carimbo RFC 3161 (`REQ 15`), Worker RabbitMQ/SMTP com Retry/DLQ (`REQ 02`, `07`, `10`, `11b`) |
| **Capture Engine Service** | `sevices/capture-engine/` | `3003` | Navegador headless Chromium real (Playwright) com gravação nativa `.webm`, preview ao vivo via CDP + WebSocket bidirecional (`WS /api/capture/{id}/ws` com clique, rolagem, teclado e barra de endereço), proteção SSRF, SHA-256 na origem, upload direto para S3/MinIO e estorno compensatório (`REQ 08`, `09`, `11a`) |
| **PostgreSQL (Híbrido)** | `database/` | `5432` / `5433` | Banco compartilhado com RLS (`SHARED_POOL`, porta `5432`) e instância dedicada (`DEDICATED_SILO`, porta `5433` — `NR3` / ADR-017), inicializados automaticamente com `init*.sql` e `seed*.sql` |
| **RabbitMQ 3** | `docker-compose.yml` | `5672` / `15672` | Mensageria assíncrona (`veridt_events_queue` e `password_recovery_queue`) com Retry e Dead Letter Queue (ADR-007) |
| **MinIO (S3 WORM)** | `docker-compose.yml` | `9000` / `9001` | Object Storage compatível com S3 e Object Lock WORM (ADR-016), com bucket `veridt-evidences` criado automaticamente |

---

## Telas do Portal Web (`frontend/`)

| Tela | Rota | Requisitos | Controle de Acesso (RBAC) |
| :--- | :--- | :--- | :--- |
| **Tela 1** — Acesso, Cadastro e Recuperação de Senha | `/login` e `/reset-password` | `REQ 01`, `REQ 02`, `REQ 03` | Público |
| **Tela 2** — Comprar Créditos & Pagamento | `/billing` | `REQ 05`, `REQ 06`, `REQ 07` | Apenas `ORG_ADMIN` (oculto quando `VITE_BILLING_GATEWAY_ENABLED=false`) |
| **Tela 3** — Estúdio de Captura (WebSocket ao vivo) | `/capture` | `REQ 08`, `REQ 09`, `REQ 10`, `REQ 11a/b` | `ORG_ADMIN` e `RECORDER` (oculto para `VIEWER`) |
| **Tela 4** — Meus Registros & Logout | `/records` | `REQ 04`, `REQ 12`, `NR2` | Todos os papéis autenticados |
| **Tela 5** — Detalhes, Relatório PDF e ZIP | `/records/[id]` | `REQ 13`, `REQ 14`, `REQ 15`, `NR4` | Todos os papéis autenticados (isolado por organização; auto-atualiza enquanto `PROCESSANDO`) |
| **Tela 6** — Organização, Membros e Extrato | `/organization` | `NR1`, `NR2`, `NR3` | Apenas `ORG_ADMIN` |

---

## Executando o Ambiente Completo

### Opção A — Um único comando com Docker Compose (Recomendado)

O [`docker-compose.yml`](docker-compose.yml) sobe **toda a infraestrutura e todas as aplicações** (PostgreSQL compartilhado + dedicado com seeds, RabbitMQ, MinIO com bucket WORM, `core-service`, `evidence-service`, `capture-engine` com Playwright/Chromium e `frontend`):

```bash
docker compose up --build
```

Após subir, acesse:
- **Portal Web (Frontend):** `http://localhost:5173`
- **Core Service (Swagger):** `http://localhost:3001/docs`
- **Evidence Service (Swagger):** `http://localhost:3002/docs`
- **Capture Engine (Swagger):** `http://localhost:3003/docs`
- **MinIO Console (S3):** `http://localhost:9001` (`veridt_minio` / `veridt_minio_password`)
- **RabbitMQ Management:** `http://localhost:15672` (`veridt` / `veridt_password`)

#### Testando Modo SaaS vs. On-Premises (NR4 / ADR-019)

- **Modo SaaS (padrão):**
  ```bash
  DEPLOYMENT_MODE=SAAS BILLING_GATEWAY_ENABLED=true docker compose up --build
  ```
- **Modo On-Premises (sem gateway PIX/Mercado Pago):**
  ```bash
  DEPLOYMENT_MODE=ON_PREM BILLING_GATEWAY_ENABLED=false docker compose up --build
  ```
  Nesse modo, o portal oculta automaticamente `/billing` e o `core-service` libera a alocação contratual via `POST /api/billing/allocations`.

#### Simulando Confirmação de Pagamento (PIX ou Mercado Pago)

Com `MERCADO_PAGO_ACCESS_TOKEN` vazio (padrão), o `core-service` usa o simulador local integrado. Para confirmar um pedido `PENDING` e creditar a carteira via webhook assinado:

```bash
BODY='{"order_id":"<ORDER_ID>","external_payment_id":"sim-001","status":"PAID"}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "<PAYMENT_WEBHOOK_SECRET>" | awk '{print $2}')

curl -X POST "http://localhost:3001/api/billing/webhooks/payment" \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Signature: sha256=$SIG" \
  -d "$BODY"
```

---

### Opção B — Execução Local para Desenvolvimento

#### 1. Apenas Infraestrutura (`PostgreSQL` + `Dedicated` + `RabbitMQ` + `MinIO`)

```bash
docker compose up -d postgres postgres_dedicated rabbitmq minio minio_init
```

#### 2. Serviços Backend (terminais separados)

Copie o `.env.example` para `.env` em cada serviço antes de iniciar.

```bash
# Terminal 1 — Core & Billing Service (porta 3001)
cd sevices/core-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 3001 --reload

# Terminal 2 — Evidence & Notification Service (porta 3002)
cd sevices/evidence-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 3002 --reload

# Terminal 3 — Capture Engine Service (porta 3003)
cd sevices/capture-engine
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium   # opcional se usar CAPTURE_ENGINE_MODE=mock
uvicorn app.main:app --host 0.0.0.0 --port 3003 --reload
```

#### 3. Portal Web / Frontend (porta `5173`)

```bash
cd frontend
bun install   # ou: npm install
bun run dev   # ou: npm run dev
```

Acesse em `http://localhost:5173`. O [`frontend/vite.config.ts`](frontend/vite.config.ts) faz proxy automático de:
- `/api/auth`, `/api/organizations`, `/api/billing` → `http://localhost:3001` (`VITE_CORE_SERVICE_URL`)
- `/api/records` → `http://localhost:3002` (`VITE_EVIDENCE_SERVICE_URL`)
- `/api/capture` → `http://localhost:3003` (`VITE_CAPTURE_SERVICE_URL`)

---

## Executando as Suítes de Testes

### Frontend (`vitest`, `svelte-check`, `eslint`)

```bash
cd frontend
bun --bun run check
bunx --bun eslint .
bunx --bun vitest --run --project server
bun --bun run build
```

### Backend (`pytest`)

```bash
# Core Service
cd sevices/core-service && .venv/bin/pytest

# Evidence Service
cd sevices/evidence-service && .venv/bin/pytest

# Capture Engine (SSRF guard + Playwright/Mock lifecycle)
cd sevices/capture-engine && PYTHONPATH=. python3 -m pytest -v
```
