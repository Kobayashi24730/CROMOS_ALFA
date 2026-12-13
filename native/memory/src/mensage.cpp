#include "mensagens.hpp"

MensagensRepository::MensagensRepository(Database& database) : db(database) {}

void MensagensRepository::salvar(
    const std::string& sessao_id,
    const std::string& role,
    const std::string& conteudo,
    const std::string& origem
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO mensagens "
        "(sessao_id, role, conteudo, origem) "
        "VALUES ($1, $2, $3, $4)",
        pqxx::params{
            sessao_id,
            role,
            conteudo,
            origem
        }
    );
    txn.commit();   
}

std::vector<Mensagem> MensagensRepository::listar(const std::string& sessao_id) {
    pqxx::work txn(db.getConnection());
    pqxx::result result = txn.exec(
        "SELECT id, sessao_id, role, conteudo, origem "
        "FROM mensagens "
        "WHERE sessao_id = $1 "
        "ORDER BY criado_em ASC",
        pqxx::params{sessao_id}
    );

    std::vector<Mensagem> mensagens;
    for (const auto& row : result) {
        mensagens.push_back({
            row["id"].as<long long>(),
            row["sessao_id"].as<std::string>(),
            row["role"].as<std::string>(),
            row["conteudo"].as<std::string>(),
            row["origem"].as<std::string>()
        });
    }
    txn.commit();

    return mensagens;

}