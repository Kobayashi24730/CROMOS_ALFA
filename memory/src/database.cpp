#include "database.hpp"
#include <memory>
#include <stdexcept>

Database::Database(const std::string& connString) {
    conn = std::make_unique<pqxx::connection>(connString);

    if (!conn->is_open()) {
        throw std::runtime_error("Não foi possível conectar ao banco de dados.");
    }
}

pqxx::connection& Database::getConnection() {
    return *conn;
}

bool Database::isConnected() const {
    return conn && conn->is_open();
}

void criarTabelas(Database& db) {
    pqxx::work txn(db.getConnection());
    txn.exec(R"SQL(

        CREATE EXTENSION IF NOT EXISTS pgcrypto;

        CREATE TABLE IF NOT EXISTS sessoes (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            usuario_id UUID,
            titulo TEXT,
            criado_em TIMESTAMPTZ DEFAULT NOW(),
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

        ALTER TABLE sessoes
            ADD COLUMN IF NOT EXISTS usuario_id UUID,
            ADD COLUMN IF NOT EXISTS atualizado_em TIMESTAMPTZ DEFAULT NOW();

        CREATE TABLE IF NOT EXISTS mensagens (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            sessao_id UUID NOT NULL REFERENCES sessoes(id)
                ON DELETE CASCADE,
            role TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            origem TEXT DEFAULT 'texto',
            criado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS memorias_aprendizado (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tipo TEXT NOT NULL,
            chave_ou_resumo TEXT NOT NULL,
            conteudo TEXT NOT NULL,
            importancia INTEGER DEFAULT 3,
            ativo BOOLEAN DEFAULT TRUE,
            atualizado_em TIMESTAMPTZ DEFAULT NOW(),
            CONSTRAINT uq_memorias_tipo_chave UNIQUE (tipo, chave_ou_resumo)
        );

        CREATE UNIQUE INDEX IF NOT EXISTS uq_memorias_aprendizado_tipo_chave
            ON memorias_aprendizado (tipo, chave_ou_resumo);

        CREATE TABLE IF NOT EXISTS eventos_execucao (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            entrada_usuario TEXT NOT NULL,
            resposta_ia TEXT,
            acao_disparada TEXT,
            sucesso BOOLEAN DEFAULT FALSE,
            feedback_usuario TEXT,
            criado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS acoes (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            nome TEXT NOT NULL UNIQUE,
            descricao TEXT,
            comando TEXT NOT NULL,
            ativo BOOLEAN DEFAULT TRUE,
            criado_em TIMESTAMPTZ DEFAULT NOW(),
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS palavras_aprendidas (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            palavra TEXT NOT NULL UNIQUE,
            contexto TEXT,
            peso INTEGER DEFAULT 1,
            criado_em TIMESTAMPTZ DEFAULT NOW(),
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS config_usuario (
            usuario_id UUID PRIMARY KEY,
            tema_tui TEXT DEFAULT 'default',
            aprender_automatico BOOLEAN DEFAULT TRUE,
            confirmar_acoes BOOLEAN DEFAULT FALSE,
            sessao_padrao_id UUID REFERENCES sessoes(id) ON DELETE SET NULL,
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS config_sistema (
            chave TEXT PRIMARY KEY,
            valor TEXT NOT NULL,
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

    )SQL");

    txn.commit();
}

std::string Database::criarSessao() {
    pqxx::work txn(getConnection());
    pqxx::row row = txn.exec(
        "INSERT INTO sessoes DEFAULT VALUES RETURNING id::text"
    ).one_row();
    txn.commit();
    return row[0].as<std::string>();
}