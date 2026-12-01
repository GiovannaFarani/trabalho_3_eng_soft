# ADR-017: Estratégia de Multi-Tenancy Híbrido (Pool Compartilhado + Silo Dedicado)

- **Status:** Proposto
- **Contexto:** Com a expansão do Veridt para atender grandes escritórios de advocacia e instituições públicas sem abandonar usuários individuais e pequenos escritórios, surgem forças conflitantes de isolamento e custo operacional:
  - Todos os dados de uma organização devem permanecer estritamente isolados dos dados das demais;
  - Instituições públicas exigem que seus dados não fiquem armazenados no mesmo banco de dados de outras organizações (isolamento físico / modelo *Silo*);
  - Para usuários individuais e pequenos escritórios, provisionar um banco dedicado por cliente tornaria o custo operacional inviável, sendo exigido que o custo por cliente permaneça próximo ao atual (modelo *Pool* compartilhado).
- **Decisão:** Adotar uma arquitetura de **Multi-Tenancy Híbrido** suportada por um **Catálogo de Tenants (Control Plane)** e um **Tenant Connection Router** nos serviços de domínio:
  1. **Tier Compartilhado (`SHARED_POOL`)** — destinado a usuários individuais e pequenos escritórios: utiliza um banco PostgreSQL compartilhado com coluna obrigatória `organization_id` em todas as tabelas de domínio, reforçada por políticas de **Row-Level Security (RLS)** no PostgreSQL para defesa em profundidade, além de isolamento por prefixo no Object Storage WORM compartilhado.
  2. **Tier Dedicado (`DEDICATED_SILO`)** — destinado a instituições públicas (e clientes enterprise que contratem isolamento físico): provisiona um banco de dados PostgreSQL dedicado (com credenciais e pool isolados) e um bucket WORM dedicado para a organização.
  3. **Roteamento Dinâmico (Tenant Router):** o Control Plane mantém o metadado de roteamento de cada `organization_id` (modo de tenancy, referência segura de conexão/segredo e bucket WORM). Os serviços `core-service`, `evidence-service` e `capture-engine` resolvem a conexão dinamicamente a partir do `tenant_id` autenticado no JWT ou propagado via mensageria (RabbitMQ), mantendo o mesmo código de negócio para ambos os modelos.
  4. Em implantações on-premises (ADR-019), a mesma abstração opera de forma simplificada apontando para o banco único local da instituição, sem necessidade de alteração de código.
- **Consequências:**
  - **Positivas (+):** Atende integralmente à exigência regulatória de isolamento físico de banco de dados das instituições públicas enquanto mantém o custo marginal por usuário individual e pequeno escritório próximo ao atual; preserva o mesmo código de negócio e as garantias ACID por organização.
  - **Negativas / Trade-offs (-):** Aumenta a complexidade operacional nas migrações de schema (que passam a ser executadas de forma automatizada e versionada sobre o banco compartilhado e sobre todos os bancos dedicados), exige gerenciamento cuidadoso de pools de conexão dinâmicos e acrescenta o Control Plane como componente crítico que requer alta disponibilidade e cache seguro.
