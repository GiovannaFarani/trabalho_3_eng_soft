# Veridt — Plataforma de Preservação de Provas Digitais (100%)

Implementação completa da plataforma **Veridt** cobrindo **100% do escopo** (**16/16 requisitos funcionais originais** `REQ 01`–`REQ 15` + **4 requisitos corporativos/on-premises** `NR1`–`NR4`) sobre uma **Service-Based Architecture (ADRs 001–020)**.

Para o mapeamento detalhado de requisitos, ADRs e princípios SOLID, consulte [`REQUISITOS_SPRINT.md`](REQUISITOS_SPRINT.md) e a pasta [`adrs/`](adrs/).

---

## Arquitetura do Projeto

| Componente | Diretório | Porta | Responsabilidade |
| :--- | :--- | :---: | :--- |
| **Portal Web (Frontend)** | `frontend/` | `5173` | Interface SvelteKit + TypeScript (Telas 1 a 6), RBAC visual, clientes HTTP segregados por domínio (ISP) com `X-Correlation-ID` e `Authorization` |
| **Core & Billing Service** | `sevices/core-service/` | `3001` | IAM (`REQ 01`–`04`), Organizações & Membros (`NR1`), Carteira Compartilhada ACID (`NR2`), Compra de Créditos PIX/Mercado Pago + Webhooks (`REQ 05`–`07`) |
| **Evidence & Notification Service** | `sevices/evidence-service/` | `3002` | Listagem (`REQ 12`), Detalhes (`REQ 13`), Relatório PDF Forense PAdES (`REQ 14`), Pacote ZIP WORM com Carimbo RFC 3161 (`REQ 15`), Worker RabbitMQ/SMTP com Retry/DLQ (`REQ 02`, `07`, `10`, `11b`) |
| **Capture Engine Service** | `sevices/capture-service/` | `3003` | Sessões isoladas de navegador headless (Playwright), captura de tela e vídeo com SHA-256 na origem e estorno compensatório (`REQ 08`, `09`, `11a`) |
| **PostgreSQL (Híbrido)** | `database/` | `5432` | Banco compartilhado com RLS (`SHARED_POOL`) e instância dedicada (`DEDICATED_SILO` — `NR3` / ADR-017) |
| **RabbitMQ 3** | `docker-compose.yml` | `5672` / `15672` | Mensageria assíncrona com Retry e Dead Letter Queue (ADR-007) |
| **MinIO (S3 WORM)** | `docker-compose.yml` | `9000` / `9001` | Object Storage compatível com S3 e Object Lock WORM (ADR-016) |
| **MailHog / Mailtrap** | `docker-compose.yml` | `1025` / `8025` | Servidor SMTP para inspeção de e-mails transacionais |

---

## Telas do Portal Web (`frontend/`)

| Tela | Rota | Requisitos | Controle de Acesso (RBAC) |
| :--- | :--- | :--- | :--- |
| **Tela 1** — Acesso, Cadastro e Recuperação de Senha | `/login` e `/reset-password` | `REQ 01`, `REQ 02`, `REQ 03` | Público |
| **Tela 2** — Comprar Créditos & Pagamento | `/billing` | `REQ 05`, `REQ 06`, `REQ 07` | Apenas `ORG_ADMIN` (oculto quando `VITE_BILLING_GATEWAY_ENABLED=false`) |
| **Tela 3** — Estúdio de Captura | `/capture` | `REQ 08`, `REQ 09`, `REQ 10`, `REQ 11a/b` | `ORG_ADMIN` e `RECORDER` (oculto para `VIEWER`) |
| **Tela 4** — Meus Registros & Logout | `/records` | `REQ 04`, `REQ 12`, `NR2` | Todos os papéis autenticados |
| **Tela 5** — Detalhes, Relatório PDF e ZIP | `/records/[id]` | `REQ 13`, `REQ 14`, `REQ 15`, `NR4` | Todos os papéis autenticados (isolado por organização) |
| **Tela 6** — Organização, Membros e Extrato | `/organization` | `NR1`, `NR2`, `NR3` | Apenas `ORG_ADMIN` |

---

## Executando o Ambiente Completo

### Opção A — Docker Compose (SaaS ou On-Premises)

1. Configure as variáveis de ambiente a partir dos exemplos (`.env.example` na raiz e em cada serviço).
2. Suba todos os serviços com um único comando:

```bash
docker compose up --build
```

#### Testando Modo SaaS vs. On-Premises (NR4 / ADR-019)

- **Modo SaaS (padrão):**
  ```env
  DEPLOYMENT_MODE=SAAS
  BILLING_GATEWAY_ENABLED=true
  VITE_BILLING_GATEWAY_ENABLED=true
  ```
- **Modo On-Premises (sem gateway PIX externo):**
  ```env
  DEPLOYMENT_MODE=ON_PREM
  BILLING_GATEWAY_ENABLED=false
  VITE_BILLING_GATEWAY_ENABLED=false
  ```
  Nesse modo, o portal web oculta automaticamente a aba/rota **Comprar Créditos** (`/billing`) e o `core-service` utiliza alocação contratual de créditos.

---

### Opção B — Execução Local para Desenvolvimento

#### 1. Infraestrutura (`PostgreSQL` + `RabbitMQ`)

```bash
docker compose up -d
```

#### 2. Serviços Backend (terminais separados)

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

# Terminal 3 — Capture Engine Service (porta 3003, quando disponível)
cd sevices/capture-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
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
- `/api/captures` → `http://localhost:3003` (`VITE_CAPTURE_SERVICE_URL`)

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
# Core Service (inclui test_architecture.py e test_shared_copies_in_sync.py)
cd sevices/core-service && .venv/bin/pytest

# Evidence Service
cd sevices/evidence-service && .venv/bin/pytest
```
