# ADR-002: Compliance Legal

- **Status:** Aceito
- **Contexto:** Diferente de ferramentas comuns de captura de tela, o produto final do Veridt (relatório detalhado e pacote ZIP com vídeos e imagens) tem como finalidade exclusiva servir como meio de prova de conteúdo da internet.
- **Decisão:** Eleger Legal / Compliance como uma das 4 características arquiteturais prioritárias do sistema.
- **Consequências:**
  - **Positivas (+):** Aceitação jurídica dos relatórios (REQ 14) e arquivos ZIP (REQ 15) gerados pela plataforma.
  - **Negativas / Trade-offs (-):** Rigidez operacional (caso o usuário grave a página errada, não poderá editar o arquivo, precisando realizar um novo registro) e custo permanente de retenção de arquivos.

---

## Atualização (Novos Requisitos — Implantação em Infraestrutura Própria)

- **Status da Atualização:** Proposto / Adendo
- **Motivação:** Com a expansão para instituições que exigirão a execução do Veridt em sua própria infraestrutura, sob responsabilidade de sua equipe de TI, surge a necessidade de garantir que as evidências geradas tenham a mesma validade jurídica das geradas no ambiente hospedado pelo Veridt. Nesse cenário, o Veridt deixa de ser o operador exclusivo da infraestrutura, o que poderia gerar contestação judicial caso a integridade dependesse apenas do controle operacional local.
- **Mudanças:**
  - Estender o escopo de Compliance Legal para garantir **validade probatória independente da infraestrutura de execução** (SaaS ou on-premises).
  - Determinar que a cadeia de custódia seja verificável externamente por meios criptográficos padronizados (como carimbo do tempo confiável e assinatura digital, detalhados na ADR-020), eliminando a dependência de confiança exclusiva na equipe de TI que hospeda o ambiente.
- **Consequências / Trade-offs:**
  - **Positivas (+):** Garante equivalência jurídica entre provas geradas no ambiente do Veridt e provas geradas em instalações próprias de instituições públicas ou grandes escritórios, fortalecendo a aceitação pericial e judicial.
  - **Negativas / Trade-offs (-):** Introduz custos adicionais com serviços de certificação/carimbo do tempo e requisitos operacionais de gestão de certificados digitais e conectividade controlada com autoridades certificadoras/TSA.
