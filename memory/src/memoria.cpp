#include "include/memoria.hpp"

#include <memory>
MemoriaRepository::MemoriaRepository(Database& database) : db(database) {}

void MemoriaRepository::salvar(
    const std::string& tipo,
    const std::string& chave,
    const std::string& conteudo,
    int importancia
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO memorias_aprendizado "
        "(tipo, chave_ou_resumo, conteudo, importancia, ativo, atualizado_em) "
        "VALUES ($1, $2, $3, $4, TRUE, NOW()) "
        "ON CONFLICT (tipo, chave_ou_resumo) DO UPDATE SET "
        "  conteudo = EXCLUDED.conteudo, "
        "  importancia = GREATEST(memorias_aprendizado.importancia, EXCLUDED.importancia), "
        "  ativo = TRUE, "
        "  atualizado_em = NOW()",
        pqxx::params{tipo, chave, conteudo, importancia}
    );
    txn.commit();
}

std::vector<Memoria> MemoriaRepository::listarAtivas() {
    pqxx::work txn(db.getConnection());
    pqxx::result result = txn.exec(
        "SELECT id, tipo, chave_ou_resumo, conteudo, "
        "importancia, ativo "
        "FROM memorias_aprendizado "
        "WHERE ativo = TRUE "
        "ORDER BY importancia DESC, atualizado_em DESC"
    );

    std::vector<Memoria> memorias;
    for (const auto& row : result) {
        memorias.push_back({
            row["id"].as<long long>(),
            row["tipo"].as<std::string>(),
            row["chave_ou_resumo"].as<std::string>(),
            row["conteudo"].as<std::string>(),
            row["importancia"].as<int>(),
            row["ativo"].as<bool>()
        });
    }

    txn.commit();
    return memorias;
}

void MemoriaRepository::desativar(long long id) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "UPDATE memorias_aprendizado "
        "SET ativo = FALSE, atualizado_em = NOW() "
        "WHERE id = $1",
        pqxx::params{id}
    );
    txn.commit();
}