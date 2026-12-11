# ADR-009: Tática de Auditabilidade e Suportabilidade — Logging Estruturado e Propagação de Correlation ID

- **Status:** Aceito
- **Contexto:** Em uma Arquitetura Baseada em Serviços (Service-Based), uma única captura de conteúdo passa pelo Core Service, pelo Capture Engine Service e pelo Evidence & Notification Service. Logs em texto livre isolados em cada serviço tornam impossível reconstruir a linha do tempo de uma sessão.
- **Decisão:** Adotar Logging Estruturado com propagação de Correlation ID em todos os serviços de domínio.
- **Consequências:**
  - **Positivas (+):** Alta auditabilidade da cadeia de custódia e drástica redução no tempo médio de resolução de problemas (MTTR).
  - **Negativas / Trade-offs (-):** Padronização obrigatória de middlewares de log e interceptadores em todos os serviços desenvolvidos pela equipe.

---

## Atualização (Novos Requisitos — Auditoria Organizacional e Multi-Tenant)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com a introdução de múltiplos usuários por organização, papéis distintos e compartilhamento de créditos e evidências, registrar apenas `correlationId` e `userId` não é suficiente para reconstruir responsabilidades em auditorias institucionais e investigações em ambientes multi-tenant ou on-premises.
- **Mudanças:**
  - Estender o esquema obrigatório dos logs estruturados e da trilha de auditoria para incluir `organization_id` (`tenant_id`), `actor_user_id` e `actor_role`, diferenciando explicitamente *quem executou a ação* da *organização proprietária dos dados/créditos*.
  - Registrar eventos de governança organizacional (adição/remoção de membros, alteração de papéis, consumo de créditos compartilhados e downloads de evidências por membros distintos do criador).
  - Garantir que em ambientes SaaS multi-tenant os logs de auditoria exibidos a administradores de uma organização sejam estritamente filtrados por `organization_id`.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Rastreabilidade completa de ações dentro de grandes escritórios e instituições públicas, atendendo exigências de governança e responsabilização (*accountability*).
  - **Negativas / Trade-offs (-):** Aumento moderado no volume de logs armazenados e necessidade de manter cuidado contínuo contra exposição de dados pessoais (LGPD) ou conteúdo sensível de evidências nos campos estruturados.
