# ADR-018: Modelo Organizacional, RBAC Hierárquico e Carteira Compartilhada

- **Status:** Proposto
- **Contexto:** O modelo original do Veridt vinculava diretamente cada usuário (`users`) aos seus registros (`records.user_id`) e ao seu saldo de créditos, diferenciando apenas o perfil profissional (`ADVOGADO` ou `USUARIO_COMUM`). Com a expansão para o segmento corporativo e institucional, grandes escritórios e instituições públicas precisam gerenciar múltiplos usuários sob uma mesma organização, atribuir diferentes papéis (como administrador da organização, membro responsável por realizar registros e membro com acesso apenas para consulta) e compartilhar créditos e evidências entre os membros, mantendo o atendimento contínuo aos usuários individuais.
- **Decisão:** Introduzir **`Organization` (Organização / Tenant)** como entidade de primeira classe no domínio e unificar o modelo de contas individuais e corporativas:
  1. **Unificação Individual e Organizacional:** toda conta pertence a pelo menos uma organização. Usuários individuais passam a possuir automaticamente uma *Organização Pessoal* (com 1 único membro e permissão total), evitando duplicação de regras condicionais (`if individual else organização`) nos serviços de domínio.
  2. **Vínculos e Papéis Organizacionais (`OrganizationMembership`):** separar o **perfil profissional** do usuário (`ADVOGADO` com OAB / `USUARIO_COMUM`) do seu **papel organizacional** dentro de cada organização:
     - `ORG_ADMIN`: gerencia membros, convites, papéis, compra/gestão de créditos, realiza capturas e consulta/baixa todas as evidências da organização;
     - `RECORDER` (Registrador): inicia e conclui capturas consumindo créditos da carteira compartilhada da organização e consulta/baixa evidências da organização;
     - `VIEWER` (Consulta): possui acesso somente leitura para listar registros, visualizar detalhes, relatórios e baixar pacotes ZIP da organização, sem permissão para consumir créditos ou gerenciar membros.
  3. **Propriedade Organizacional de Evidências e Créditos:**
     - Evidências (`records`) passam a pertencer a `organization_id`, mantendo `created_by_user_id` para fins de cadeia de custódia e auditoria;
     - Créditos passam a residir em uma **carteira organizacional (`credit_wallets`)** acompanhada de um livro-razão imutável de movimentações (`credit_ledger`), registrando quem comprou, quem consumiu e eventuais estornos compensatórios.
- **Consequências:**
  - **Positivas (+):** Unifica o código de negócio para usuários individuais, pequenos/grandes escritórios e instituições públicas; habilita compartilhamento seguro de evidências e créditos com segregação clara de funções (princípio do menor privilégio) e auditoria completa por ator.
  - **Negativas / Trade-offs (-):** Exige migração do esquema de banco de dados atual (`users`, `records` e estrutura de créditos), criação de fluxos administrativos de gestão de membros/convites, evolução das telas do Portal Web e controle de concorrência em transações sobre a carteira compartilhada.
