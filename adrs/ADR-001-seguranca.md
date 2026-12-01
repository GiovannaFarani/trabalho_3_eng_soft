# ADR-001: Segurança

- **Status:** Aceito
- **Contexto:** O sistema Veridt atende advogados e usuários comuns (D1), coletando dados pessoais críticos (CPF, número da OAB, endereço completo de faturamento) e armazenando registros de provas digitais que frequentemente envolvem litígios sigilosos.
- **Decisão:** Eleger Security como uma das 4 características arquiteturais prioritárias do sistema.
- **Consequências:**
  - **Positivas (+):** Confiança jurídica por parte de escritórios de advocacia e conformidade com a proteção de dados pessoais.
  - **Negativas / Trade-offs (-):** Maior atrito na experiência do usuário (exigência constante de autenticação) e proibição de compartilhamento aberto de relatórios sem validação de credenciais.

---

## Atualização (Novos Requisitos — Organizações e Multi-Tenancy)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com a expansão do Veridt para atender grandes escritórios de advocacia e instituições públicas mantendo usuários individuais, o modelo de segurança não pode mais se limitar a contas individuais isoladas. É necessário permitir compartilhamento controlado de evidências e créditos dentro de uma mesma organização, ao mesmo tempo em que se assegura isolamento rígido (lógico ou físico, conforme o perfil do cliente) entre organizações distintas.
- **Mudanças:**
  - Evoluir a fronteira de segurança de **isolamento por usuário** para **isolamento por organização (tenant)**, preservando usuários individuais como organizações pessoais de um único membro.
  - Incorporar o controle de acesso baseado em papéis organizacionais (ex.: administrador da organização, membro registrador e membro apenas consulta) como pilar da característica de Segurança.
  - Exigir isolamento físico de banco de dados para instituições públicas, mantendo o isolamento lógico para clientes individuais e pequenos escritórios.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Viabiliza o atendimento a grandes escritórios e órgãos públicos com governança de acesso granular, compartilhamento seguro intra-organização e mitigação de vazamento cruzado entre tenants.
  - **Negativas / Trade-offs (-):** Aumento da complexidade das políticas de autorização, gestão de ciclo de vida de membros/papéis e maior rigor operacional na administração de múltiplos níveis de isolamento.
