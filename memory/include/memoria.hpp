#pragma once

#include "database.hpp"
#include <vector>
#include <string>

struct Memoria {
    long long id;
    std::string tipo;
    std::string chave;
    std::string conteudo;
    int importancia;
    bool ativo;
};

class MemoriaRepository {
    private:
        Database& db;
    public:
        explicit MemoriaRepository(Database& database);

        void salvar(
            const std::string& tipo,
            const std::string& chave,
            const std::string& conteudo,
            int importancia
        );

        std::vector<Memoria> listarAtivas();

        void desativar(long long id);
};