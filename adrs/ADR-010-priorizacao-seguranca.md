# ADR-010: Priorização da Segurança (Security) como Característica Arquitetural

- **Status:** Aceito
- **Contexto:** O sistema manipula dados pessoais sensíveis (CPF, registro da OAB, dados de faturamento) e provas judiciais sigilosas que não podem vazar entre diferentes usuários.
- **Decisão:** Adotar Segurança em profundidade com RBAC e isolamento estrito de dados por usuário no banco de dados.
- **Consequências:**
  - **Positivas (+):** Impede acesso cruzado a evidências de terceiros e protege credenciais.
  - **Negativas / Trade-offs (-):** Aumenta a complexidade das consultas ao banco e exige validação de token em todos os serviços.

---

## Atualização (Novos Requisitos — Isolamento por Organização e Papéis Organizacionais)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** A decisão original define *"isolamento estrito de dados por usuário no banco de dados"*, o que conflita diretamente com o compartilhamento de evidências e créditos entre membros de uma mesma organização e não cobre a exigência de isolamento físico de banco de dados para instituições públicas.
- **Mudanças:**
  - Substituir a regra de isolamento estrito por usuário por **isolamento estrito por organização (tenant)**, permitindo acesso compartilhado apenas entre membros autorizados da mesma organização, conforme seus papéis (`ORG_ADMIN`, `RECORDER`, `VIEWER`).
  - Adotar defesa em profundidade no banco de dados: no tier compartilhado, combinar filtro obrigatório por `organization_id` na aplicação com **Row-Level Security (RLS)** no PostgreSQL; para instituições públicas, aplicar **isolamento físico em banco dedicado** (ADR-017).
- **Consequências / Trade-offs:**
  - **Positivas (+):** Habilita colaboração segura dentro de escritórios e órgãos públicos enquanto eleva a garantia de não-vazamento entre clientes (especialmente no setor público).
  - **Negativas / Trade-offs (-):** Exige política rigorosa de gerenciamento de contexto de tenant em todas as camadas (API, banco, mensageria e storage) e testes automatizados específicos contra vazamento cross-tenant.
