# ADR-014: Adoção do Estilo Service-Based Architecture (Arquitetura Baseada em Serviços)

- **Status:** Aceito
- **Contexto:** O sistema precisa equilibrar a simplicidade de desenvolvimento e consistência de dados (créditos e usuários) com a necessidade de isolar fisicamente o motor de captura web e o empacotamento de evidências.
- **Decisão:** Adotar o estilo Service-Based Architecture.
- **Consequências:**
  - **Positivas (+):** Transações ACID preservadas no banco central, facilidade de manutenção para a equipe e isolamento completo do processamento pesado de vídeo.
  - **Negativas (-):** Exige disciplina para não acoplar código entre os 3 serviços e governança sobre o esquema do banco compartilhado.

### Detalhamento Original (Seção 5 do Documento Arquitetural)

- **Contexto e Direcionadores:** O projeto possui um escopo funcional bem delimitado (15 requisitos funcionais), exigindo forte consistência transacional (ACID) no controle de créditos financeiros e faturamento (REQ 05, REQ 06), mas apresentando um domínio com perfil computacional e de risco radicalmente distinto: a execução de navegadores headless sobre conteúdos externos para captura de vídeo e tela (REQ 08, REQ 09, REQ 11). As principais forças direcionadoras foram: simplicidade operacional, garantia ACID para compra e consumo de créditos, isolamento de falhas/segurança na captura web e escalabilidade elástica sob demanda.
- **Alternativas Consideradas e Rejeitadas:**
  - *Microsserviços (Microservices):* Rejeitado pelo alto custo e complexidade de sistemas distribuídos (transações distribuídas via Sagas, latência de rede, múltiplos bancos de dados e sobrecarga de DevOps). Não há justificativa para dezenas de microsserviços independentes em um escopo de 15 requisitos.
  - *Arquitetura em Camadas (Layered Architecture):* Rejeitada por ser puramente monolítica (um único quantum arquitetural). Caso o motor de captura de vídeo sofresse um pico de uso de CPU/Memória ou travamento, derrubaria o portal web, o login e o sistema de pagamentos.
  - *Arquitetura Orientada a Eventos Pura (Event-Driven Architecture):* Rejeitada porque o controle de saldo de créditos e faturamento exige consistência forte e imediata nas transações, e não a consistência eventual característica de topologias puramente reativas.
- **A Decisão e Justificativa:** Dividir o sistema em 3 serviços de domínio de granularidade grossa (*coarse-grained services*) que compartilham uma infraestrutura de persistência unificada (Banco Relacional ACID + Object Storage WORM):
  1. **Core & Billing Service (Serviço de Gestão e Faturamento):** Abriga os componentes de IAM e Billing & Payments (REQ 01 a REQ 06).
  2. **Capture Engine Service (Serviço de Captura):** Serviço fisicamente isolado que executa o motor de navegação e gravação (REQ 08, REQ 09, REQ 11).
  3. **Evidence & Notification Service (Serviço de Custódia e Notificação):** Abriga os componentes de Evidence Management e Notification Service (REQ 07, REQ 10, REQ 11, REQ 12 e REQ 15).
- **Garantia de Qualidade (Fitness Functions):**
  1. *Isolamento de Domínio no Código:* Testes automatizados de arquitetura (ex: ArchUnit ou pytest-archon) garantindo que as classes de um serviço não importem pacotes internos de outro serviço.
  2. *Restrição de Escrita no Banco:* O Capture Engine Service possui permissão de escrita restrita apenas às tabelas de sessão de captura e metadados de mídia, sendo proibido de alterar tabelas de usuários ou saldo de créditos diretamente.

---

## Atualização (Novos Requisitos — Multi-Tenancy Híbrido e Implantação On-Premises)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** O estilo *Service-Based Architecture* continua sendo a melhor escolha (especialmente para viabilizar implantações em infraestrutura própria, pois operar 3 serviços de granularidade grossa é muito mais viável para a TI de um cliente do que operar dezenas de microsserviços). Contudo, a exigência de bancos fisicamente isolados para instituições públicas sem elevar o custo operacional de usuários individuais e pequenos escritórios quebra a premissa original de **um único banco de dados relacional global compartilhado por todos os clientes**.
- **Mudanças:**
  - **Manter** a topologia dos 3 serviços de domínio (*Core & Billing*, *Capture Engine*, *Evidence & Notification*), mas substituir a premissa de banco único global por uma **camada de persistência particionada por estratégia de tenancy** (ADR-017):
    - Um **Catálogo de Tenants (Control Plane)** que mapeia cada organização ao seu banco de dados (pool compartilhado ou banco dedicado) e ao seu bucket/storage WORM;
    - Dentro de cada banco (seja o compartilhado ou cada banco dedicado de instituição pública/on-premises), os 3 serviços continuam compartilhando o mesmo banco relacional ACID daquele tenant, preservando a simplicidade transacional do estilo *Service-Based*.
  - **Expandir as Fitness Functions** para verificar automaticamente:
    1. Que nenhum repositório/consulta de dados de negócio acesse o banco diretamente sem passar pelo resolvedor de contexto de tenant;
    2. Que os serviços não importem SDKs proprietários de provedores de nuvem específicos no núcleo de domínio, preservando a portabilidade (*single codebase*, ADR-019).
- **Consequências / Trade-offs:**
  - **Positivas (+):** Mantém a baixa sobrecarga operacional do *Service-Based* (crucial para on-premises) e as transações ACID por organização, ao mesmo tempo em que atende à exigência de isolamento físico de banco de dados de instituições públicas.
  - **Negativas / Trade-offs (-):** Introduz governança adicional sobre pools de conexão dinâmicos e automação de migrações de schema distribuídas em múltiplos bancos (o compartilhado e cada banco dedicado), além de exigir extração de utilitários comuns (como validação de JWT e contexto de tenant) para um pacote interno compartilhado, reduzindo duplicação manual entre serviços.
