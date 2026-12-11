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

struct PalavraAprendida {
    long long id;
    std::string termo;
    std::string significado;
    int vezes_vista;
};

// Aprender ou reforçar uma palavra nova:
// INSERT INTO palavras_aprendidas (usuario_id, termo, significado, vezes_vista, ativo, atualizado_em)
// VALUES ($1::uuid, lower($2), $3, 1, TRUE, NOW())
// ON CONFLICT (usuario_id, termo) DO UPDATE SET
//   significado = CASE WHEN EXCLUDED.significado <> '' THEN EXCLUDED.significado ELSE palavras_aprendidas.significado END,
//   vezes_vista = palavras_aprendidas.vezes_vista + 1,
//   ativo = TRUE,
//   atualizado_em = NOW()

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