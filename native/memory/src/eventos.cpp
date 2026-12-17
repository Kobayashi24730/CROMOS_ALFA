#include "eventos.hpp"
#include <memory>

EventoRepository::EventoRepository(Database& database) : db(database) {}

long long EventoRepository::registrar(
    const std::string& entrada,
    const std::string& resposta,
    const std::string& acao,
    bool sucesso
) {
    pqxx::work txn(db.getConnection());
    pqxx::row row = txn.exec(
        "INSERT INTO eventos_execucao "
        "(entrada_usuario, resposta_ia, acao_disparada, sucesso) "
        "VALUES ($1, $2, $3, $4)"
        "RETURNING id",
        pqxx::params{ 
            entrada,
            resposta,
            acao,
            sucesso
        }
    ).one_row();

    long long evento_id = row[0].as<long long>();
    txn.commit();
    return evento_id;
};

void EventoRepository::adicionarFeedback(
    long long id,
    const std::string& feedback
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "UPDATE eventos_execucao "
        "SET feedback_usuario = $1 "
        "WHERE id = $2",
        pqxx::params{
            feedback,
            id
        }
    );

    txn.commit();
};