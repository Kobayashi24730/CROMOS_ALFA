#include <iostream>
#include <cstdlib>

#include "database.hpp"
#include "eventos.hpp"
#include "mensagens.hpp"
#include "memoria.hpp"
#include "env_loader.hpp"

namespace {
    bool deveCriarTabelasLocais() {
        const char* flag = std::getenv("EXECUTE_DDL_LOCAL");
        if (!flag) return false;
        std::string val(flag);
        return val == "1" || val == "true" || val == "TRUE" || val == "yes";
    }
}

int main() {
    try {
        cromo_term::env::localizarECarregarDotEnv();
        const char* connectionString = std::getenv("DATABASE_URL");
        if (!connectionString || *connectionString == '\0') {
            throw std::runtime_error("Variavel DATABASE_URL nao configurada.");
        }

        Database db(connectionString);
        std::cout << "banco de dados conectado!\n";
        
        if (deveCriarTabelasLocais()) {
            criarTabelas(db);
        }
        std::string sessao = db.criarSessao();
        MensagensRepository mensagenRepo(db);
        MemoriaRepository memoriaRepo(db);
        EventoRepository eventoRepo(db);

        mensagenRepo.salvar(
            sessao,
            "user",
            "Ola, como voce esta?",
            "texto"
        );
        auto mensagens = mensagenRepo.listar(sessao);
        for (const auto& mensagen : mensagens) {
            std::cout << mensagen.role << ": " << mensagen.conteudo << "\n";
        };
        
        memoriaRepo.salvar(
            "preferencia",
            "linguagem",
            "O usuario prefere C++",
            5
        );
        auto memorias = memoriaRepo.listarAtivas();
        for (const auto& memoria : memorias) {
            std::cout << "Memoria: " << memoria.chave << " = " << memoria.conteudo << "\n";
        };

        eventoRepo.registrar(
            "Ola, como voce esta?",
            "Estou bem!",
            "responder_mensagem",
            true
        );
        std::cout << "Operacoes concluidas!\n";
    } catch (const std::exception& e) {
        std::cerr << "Erro: " << e.what() << "\n";
        return 1;
    }
    return 0;
}