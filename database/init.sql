CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- =========================================================================
-- 1. IDENTIDADE E ACESSO (REQ 01-04, Apêndice A, Decisão D1, ADR-005)
-- =========================================================================
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_completo VARCHAR(150) NOT NULL,
    email VARCHAR(150) UNIQUE NOT NULL,
    senha_hash VARCHAR(255) NOT NULL,
    cpf VARCHAR(14) UNIQUE NOT NULL,
    tipo_perfil VARCHAR(20) NOT NULL CHECK (tipo_perfil IN ('ADVOGADO', 'USUARIO_COMUM')),
    numero_oab VARCHAR(30),
    termos_aceitos BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    token TEXT PRIMARY KEY,
    expires_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS password_resets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    reset_token VARCHAR(100) UNIQUE NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    used BOOLEAN DEFAULT FALSE
);

-- =========================================================================
-- 2. ORGANIZAÇÕES E MULTI-TENANCY HÍBRIDO (ADR-017 e ADR-018)
-- =========================================================================
CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nome VARCHAR(150) NOT NULL,
    tipo VARCHAR(30) NOT NULL CHECK (tipo IN ('PESSOAL', 'ESCRITORIO', 'INSTITUICAO_PUBLICA')),
    tenancy_mode VARCHAR(20) NOT NULL DEFAULT 'SHARED_POOL' CHECK (tenancy_mode IN ('SHARED_POOL', 'DEDICATED_SILO')),
    db_connection_key VARCHAR(50) NOT NULL DEFAULT 'PRIMARY',
    storage_bucket VARCHAR(100) NOT NULL DEFAULT 'veridt-evidences',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS organization_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_role VARCHAR(20) NOT NULL CHECK (org_role IN ('ORG_ADMIN', 'RECORDER', 'VIEWER')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (organization_id, user_id)
);

-- =========================================================================
-- 3. CRÉDITOS, PACOTES E FATURAMENTO (REQ 05-07, D2, ADR-012/015/018)
-- =========================================================================
CREATE TABLE IF NOT EXISTS credit_packages (
    id VARCHAR(30) PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    quantidade_creditos INTEGER NOT NULL CHECK (quantidade_creditos > 0),
    valor_unitario NUMERIC(10, 2) NOT NULL,
    valor_total NUMERIC(10, 2) NOT NULL,
    descricao_beneficios TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credit_wallets (
    organization_id UUID PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    saldo INTEGER NOT NULL DEFAULT 0 CHECK (saldo >= 0),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS credit_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor_user_id UUID NOT NULL REFERENCES users(id),
    delta INTEGER NOT NULL,
    tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('COMPRA', 'CONSUMO', 'ESTORNO', 'CONTRATO')),
    reference_id VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    actor_user_id UUID NOT NULL REFERENCES users(id),
    package_id VARCHAR(30) NOT NULL REFERENCES credit_packages(id),
    valor_total NUMERIC(10, 2) NOT NULL,
    metodo_pagamento VARCHAR(20) NOT NULL CHECK (metodo_pagamento IN ('PIX_VERIDT', 'MERCADO_PAGO', 'CONTRATO')),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDENTE' CHECK (status IN ('PENDENTE', 'PAGO', 'CANCELADO')),
    idempotency_key VARCHAR(100) UNIQUE NOT NULL,
    -- Dados de faturamento (Apêndice A)
    nome_completo VARCHAR(150) NOT NULL,
    email VARCHAR(150) NOT NULL,
    telefone VARCHAR(30) NOT NULL,
    cpf_cnpj VARCHAR(20) NOT NULL,
    cep VARCHAR(15) NOT NULL,
    endereco VARCHAR(200) NOT NULL,
    numero VARCHAR(20) NOT NULL,
    complemento VARCHAR(100),
    bairro VARCHAR(100) NOT NULL,
    cidade VARCHAR(100) NOT NULL,
    estado VARCHAR(50) NOT NULL,
    -- Dados PIX
    pix_qr_code TEXT,
    pix_copia_cola TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- =========================================================================
-- 4. REGISTROS, ARTEFATOS E VALIDADE JURÍDICA (REQ 08-15, ADR-006/012/020)
-- =========================================================================
CREATE TABLE IF NOT EXISTS records (
    id VARCHAR(20) PRIMARY KEY,
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    titulo VARCHAR(200) NOT NULL,
    url_alvo VARCHAR(300) NOT NULL,
    data_hora_inicio TIMESTAMP NOT NULL,
    data_hora_fim TIMESTAMP,
    duracao_segundos INTEGER DEFAULT 0,
    num_imagens INTEGER DEFAULT 0,
    num_videos INTEGER DEFAULT 0,
    detalhes_resumo VARCHAR(200) NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('INICIADO', 'PROCESSANDO', 'CONCLUIDO', 'FALHA')),
    arquivo_zip_nome VARCHAR(200),
    arquivo_zip_tamanho_bytes BIGINT,
    sha256_hash VARCHAR(64),
    tsa_timestamp_token TEXT,
    storage_key VARCHAR(300),
    correlation_id VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS record_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    record_id VARCHAR(20) NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('SCREENSHOT', 'VIDEO', 'RELATORIO_PDF', 'PACOTE_ZIP')),
    nome_arquivo VARCHAR(200) NOT NULL,
    tamanho_bytes BIGINT NOT NULL,
    sha256_hash VARCHAR(64) NOT NULL,
    storage_key VARCHAR(300) NOT NULL,
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- =========================================================================
-- 5. ÍNDICES DE CONSULTA MULTI-TENANT
-- =========================================================================
CREATE INDEX IF NOT EXISTS idx_memberships_user_id
    ON organization_memberships (user_id);

CREATE INDEX IF NOT EXISTS idx_records_org_started_at
    ON records (organization_id, data_hora_inicio DESC);

CREATE INDEX IF NOT EXISTS idx_record_artifacts_record_id
    ON record_artifacts (record_id);

CREATE INDEX IF NOT EXISTS idx_credit_ledger_org_created_at
    ON credit_ledger (organization_id, created_at DESC);

-- =========================================================================
-- 6. ROW-LEVEL SECURITY (RLS) PARA DEFESA EM PROFUNDIDADE (ADR-017)
-- =========================================================================
ALTER TABLE records ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_wallets ENABLE ROW LEVEL SECURITY;
ALTER TABLE credit_ledger ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tenant_isolation_records ON records;
CREATE POLICY tenant_isolation_records ON records
    USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);

DROP POLICY IF EXISTS tenant_isolation_wallets ON credit_wallets;
CREATE POLICY tenant_isolation_wallets ON credit_wallets
    USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);

DROP POLICY IF EXISTS tenant_isolation_ledger ON credit_ledger;
CREATE POLICY tenant_isolation_ledger ON credit_ledger
    USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid);
