#include "sessoes_config.hpp"
#include <pqxx/pqxx>

SessoesConfigRepository::SessoesConfigRepository(Database& database) : db(database) {}

std::string SessoesConfigRepository::criarSessao(
    const std::string& titulo,
    const std::optional<std::string>& usuario_id
) {
    pqxx::work txn(db.getConnection());
    pqxx::row row;

    if (usuario_id.has_value() && !usuario_id->empty()) {
        row = txn.exec(
            "INSERT INTO sessoes (titulo, usuario_id) "
            "VALUES ($1, $2::uuid) "
            "RETURNING id::text",
            pqxx::params{titulo, *usuario_id}
        ).one_row();
    } else {
        row = txn.exec(
            "INSERT INTO sessoes (titulo) "
            "VALUES ($1) "
            "RETURNING id::text",
            pqxx::params{titulo}
        ).one_row();
    }

    txn.commit();
    return row[0].as<std::string>();
}