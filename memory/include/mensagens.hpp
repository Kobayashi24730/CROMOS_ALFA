#pragma once

#include "database.hpp"
#include <string>
#include <vector>

struct Mensagem {
    long long id;
    std::string sessao_id;
    std::string role;
    std::string conteudo;
    std::string origem;
};


class MensagensRepository {
    private:
        Database& db;
    public:
        explicit MensagensRepository(Database& database);

        void salvar(
            const std::string& sessao_id,
            const std::string& role,
            const std::string& conteudo,
            const std::string& origem
        );

        std::vector<Mensagem> listar(
            const std::string& sessao_id
        );
};

