# ADR-005: Tática de Segurança — Autenticação Stateless (JWT), RBAC e Isolamento de Tenant

- **Status:** Aceito
- **Contexto:** Como o Veridt é distribuído em 3 serviços de domínio (Service-Based), validar sessões em memória em cada serviço criaria gargalos. Além disso, há perfis distintos (Advogado com OAB e Usuário Comum) que compartilham a mesma infraestrutura de banco de dados.
- **Decisão:** Adotar autenticação stateless via tokens JWT e autorização via RBAC com isolamento lógico de tenant.
- **Consequências:**
  - **Positivas (+):** Desacoplamento de autenticação entre os serviços de domínio e bloqueio estrito contra acesso não autorizado a provas de terceiros.
  - **Negativas / Trade-offs (-):** Necessidade de gerenciar listas de revogação (blacklist) ou tempos curtos de expiração de token no logout (REQ 04) e recuperação de senha (REQ 02).

---

## Atualização (Novos Requisitos — RBAC Organizacional e Isolamento Híbrido de Tenant)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Os novos requisitos corporativos e institucionais exigem múltiplos usuários por organização com papéis distintos (administrador, registrador, consulta), compartilhamento de dados dentro da organização e isolamento físico de banco de dados para instituições públicas, mantendo o modelo lógico compartilhado para usuários individuais e pequenos escritórios. O modelo anterior (JWT com apenas `sub` e `role = tipo_perfil`, e isolamento lógico apenas por `user_id`) não atende a esses cenários.
- **Mudanças:**
  - Separar no domínio e no token JWT o **perfil profissional** (`ADVOGADO`, `USUARIO_COMUM`) do **papel organizacional** (`ORG_ADMIN`, `RECORDER`, `VIEWER`).
  - Incluir nos claims do JWT o identificador da organização ativa (`org_id` / `tenant_id`), o papel organizacional (`org_role`) e, se necessário, versão de permissão/vínculo para invalidação rápida.
  - Evoluir o isolamento de tenant para o modelo **híbrido** (ADR-017): isolamento lógico por `organization_id` (reforçado por Row-Level Security) no banco compartilhado e isolamento físico via roteamento para banco dedicado em instituições públicas.
  - Estender a estratégia de revogação de tokens/sessões para cobrir também eventos administrativos (remoção de membro da organização ou rebaixamento de papel).
- **Consequências / Trade-offs:**
  - **Positivas (+):** Mantém a autenticação stateless entre os serviços de domínio enquanto suporta autorização granular por organização, compartilhamento controlado de evidências/créditos e roteamento seguro para bancos dedicados.
  - **Negativas / Trade-offs (-):** Aumenta a complexidade da validação de autorização (checar não apenas identidade, mas vínculo ativo e papel na organização) e exige atenção à sincronização do código compartilhado de verificação de JWT entre os serviços (idealmente extraído para pacote interno compartilhado).
