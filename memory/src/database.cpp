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

        CREATE TABLE IF NOT EXISTS sessoes (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            titulo TEXT,
            criado_em TIMESTAMPTZ DEFAULT NOW()
        );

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
            atualizado_em TIMESTAMPTZ DEFAULT NOW()
        );

        CREATE TABLE IF NOT EXISTS eventos_execucao (
            id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            entrada_usuario TEXT NOT NULL,
            resposta_ia TEXT,
            acao_disparada TEXT,
            sucesso BOOLEAN DEFAULT FALSE,
            feedback_usuario TEXT,
            criado_em TIMESTAMPTZ DEFAULT NOW()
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