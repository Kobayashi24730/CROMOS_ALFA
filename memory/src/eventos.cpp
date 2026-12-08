#include "include/eventos.hpp"
#include <memory>

EventoRepository::EventoRepository(Database& database) : db(database) {}

void EventoRepository::registrar(
    const std::string& entrada,
    const std::string& resposta,
    const std::string& acao,
    bool sucesso
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO eventos_execucao "
        "(entrada_usuario, resposta_ia, acao_disparada, sucesso) "
        "VALUES ($1, $2, $3, $4)",
        pqxx::params{ 
            entrada,
            resposta,
            acao,
            sucesso
        }
    );

    txn.commit();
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