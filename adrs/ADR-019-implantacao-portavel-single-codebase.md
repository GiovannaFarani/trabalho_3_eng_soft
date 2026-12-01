# ADR-019: Estratégia de Distribuição e Implantação Portável (Single Codebase — SaaS e On-Premises)

- **Status:** Proposto
- **Contexto:** Algumas instituições exigirão executar o Veridt em sua própria infraestrutura, sob responsabilidade de sua equipe de TI, **sem que o Veridt precise manter versões distintas (forks) do software**. A implementação atual possui configuração por variáveis de ambiente nos serviços Python, mas ainda não padroniza o empacotamento completo de todos os serviços nem abstrai formalmente diferenças operacionais entre o ambiente SaaS e um ambiente auto-hospedado.
- **Decisão:** Adotar uma estratégia de **Base de Código Única (*Single Codebase*) e Distribuição Portável** aderente aos princípios *12-Factor App*:
  1. **Zero Forks — Variação Exclusivamente por Configuração e Adaptadores:** todas as diferenças entre SaaS e infraestrutura própria são controladas por variáveis de ambiente, *feature flags* e interfaces de infraestrutura (DIP), tais como:
     - `DEPLOYMENT_MODE=SAAS|ON_PREM` (desabilitando recursos exclusivos de multi-tenancy público quando em modo dedicado on-premises);
     - Storage via interface **S3-compatible API com Object Lock** (AWS S3 na nuvem ou MinIO on-premises);
     - Mensageria via RabbitMQ padrão (AMQP) e banco via PostgreSQL padrão;
     - Provedor de e-mail SMTP configurável para o relay corporativo do cliente;
     - Módulo de billing/gateway PIX configurável/desabilitável em favor de controle contratual/licença em instalações próprias.
  2. **Empacotamento Padronizado em Contêineres:** distribuir `frontend`, `core-service`, `capture-engine` e `evidence-service` como **imagens OCI/Docker imutáveis e versionadas** (com versionamento semântico e assinatura de imagem), acompanhadas de:
     - **Helm Charts** para implantação em clusters Kubernetes corporativos;
     - **Docker Compose** homologado para instalações on-premises de menor porte;
     - **Jobs automatizados de migração de banco de dados** (versionados e idempotentes) executados na atualização de versão.
  3. **Restrição de Dependências de Nuvem (Anti-Lock-in):** proibir dependências diretas de APIs proprietárias de um único provedor de nuvem nas camadas de domínio e aplicação, garantindo execução idêntica em nuvens públicas, nuvens privadas ou data centers locais.
- **Consequências:**
  - **Positivas (+):** Elimina o custo e o risco de manter múltiplos forks do produto; reduz drasticamente o esforço de implantação e atualização pelas equipes de TI dos clientes; aproveita diretamente a simplicidade operacional do estilo *Service-Based Architecture* (ADR-014).
  - **Negativas / Trade-offs (-):** Exige maior disciplina de engenharia em compatibilidade retroativa de APIs e migrações de banco, manutenção de documentação operacional/runbooks para terceiros, testes em matriz de ambientes (SaaS e on-premises) e planejamento de estratégia de distribuição de releases para redes corporativas restritas (*air-gapped* ou com proxy estrito).
