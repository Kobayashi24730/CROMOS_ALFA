#pragma once

#include "database.hpp"
#include <string>
#include <vector>

class EventoRepository {
    private:
        Database& db;
    public:
        explicit EventoRepository(Database& database);

        long long registrar(
            const std::string& entrada,
            const std::string& resposta,
            const std::string& acao,
            bool sucesso
        );

        void adicionarFeedback(
            long long id,
            const std::string& feedback
        );
};