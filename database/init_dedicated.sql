CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Tabelas de domínio no banco físico dedicado (DEDICATED_SILO - ADR-017)
CREATE TABLE IF NOT EXISTS credit_wallets (
    organization_id UUID PRIMARY KEY,
    saldo INTEGER NOT NULL DEFAULT 0 CHECK (saldo >= 0),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS credit_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL,
    actor_user_id UUID NOT NULL,
    delta INTEGER NOT NULL,
    tipo VARCHAR(20) NOT NULL CHECK (tipo IN ('COMPRA', 'CONSUMO', 'ESTORNO', 'CONTRATO')),
    reference_id VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS records (
    id VARCHAR(20) PRIMARY KEY,
    organization_id UUID NOT NULL,
    created_by_user_id UUID NOT NULL,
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

CREATE INDEX IF NOT EXISTS idx_dedicated_records_org_started_at
    ON records (organization_id, data_hora_inicio DESC);

CREATE INDEX IF NOT EXISTS idx_dedicated_record_artifacts_record_id
    ON record_artifacts (record_id);

CREATE INDEX IF NOT EXISTS idx_dedicated_credit_ledger_org_created_at
    ON credit_ledger (organization_id, created_at DESC);
